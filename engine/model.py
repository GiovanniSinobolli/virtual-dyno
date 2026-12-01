"""Simplified steady-state engine model.

Input : RPM and throttle (0..1), plus the profile's maps.
Output: air flow, load, AFR, spark, torque and power (crank figures).

It is a teaching model, not a physics simulator. The chain is:

    breathing (VE) -> air charge -> fuel energy -> x efficiency factors
    (AFR, spark, knock) -> minus friction and pumping loss -> torque -> power
"""

import math
from dataclasses import asdict, dataclass

from .profile import EngineProfile
from .tables import interp1d  # noqa: F401  (re-exported for convenience)

AIR_DENSITY_KG_M3 = 1.2
FUEL_LHV_J_KG = 44.0e6
KW_TO_HP = 1.34102
NM_TO_LBFT = 0.737562
GOOD_POWER_LAMBDA = 0.87  # roughly AFR 12.8 on gasoline
PUMPING_FACTOR = 0.85  # pumping loss per kPa of manifold vacuum
DFCO_MARGIN_RPM = 400  # closed throttle this far above idle cuts fuel (decel)


@dataclass(frozen=True)
class EngineState:
    rpm: float
    throttle: float
    cam: str
    map_kpa: float
    load: float  # air charge vs. a full cylinder at ambient, 0..~1
    air_g_s: float
    fuel_g_s: float
    afr: float
    lambda_: float
    timing_deg: float
    mbt_deg: float
    knock: bool
    fuel_cut: bool
    torque_nm: float
    power_kw: float

    @property
    def torque_lbft(self):
        return self.torque_nm * NM_TO_LBFT

    @property
    def power_hp(self):
        return self.power_kw * KW_TO_HP

    def to_dict(self):
        data = asdict(self)
        data["torque_lbft"] = self.torque_lbft
        data["power_hp"] = self.power_hp
        return data


def _afr_factor(lam):
    """Torque penalty for being away from the best-power mixture."""
    if lam >= GOOD_POWER_LAMBDA:
        return max(0.0, 1.0 - 2.0 * (lam - GOOD_POWER_LAMBDA) ** 2)
    return max(0.0, 1.0 - 6.0 * (GOOD_POWER_LAMBDA - lam) ** 2)


def _spark_factor(timing, mbt):
    return max(0.0, 1.0 - 0.0006 * (timing - mbt) ** 2)


class EngineModel:
    def __init__(self, profile: EngineProfile):
        self.profile = profile

    def state(self, rpm, throttle):
        p = self.profile
        throttle = min(1.0, max(0.0, throttle))
        rpm = max(0.0, rpm)

        cam = p.active_cam(rpm)
        ve = interp1d(cam.rpms, cam.ves, rpm)
        map_ratio = p.idle_map_ratio + (1.0 - p.idle_map_ratio) * throttle
        load = ve * map_ratio

        afr = p.fuel_map.lookup(rpm, load)
        lam = afr / p.stoich_afr
        timing = p.ignition_map.lookup(rpm, load)
        mbt = p.mbt_map.lookup(rpm, load)

        knock = load > 0.7 and (
            (timing - mbt) > p.knock_margin_deg or lam > p.wot_lean_limit_lambda
        )
        dfco = throttle <= 0.01 and rpm > p.idle_rpm + DFCO_MARGIN_RPM
        fuel_cut = rpm >= p.rev_limit_rpm or dfco

        krpm = rpm / 1000.0
        fmep = p.fmep_base_kpa + p.fmep_per_krpm * krpm + p.fmep_per_krpm_sq * krpm**2

        if fuel_cut:
            indicated = 0.0
        else:
            energy_kpa = AIR_DENSITY_KG_M3 * FUEL_LHV_J_KG / p.stoich_afr / 1000.0
            indicated = (
                p.indicated_efficiency
                * energy_kpa
                * load
                * _afr_factor(lam)
                * _spark_factor(timing, mbt)
                * (0.92 if knock else 1.0)
            )

        pmep = (1.0 - map_ratio) * 101.3 * PUMPING_FACTOR
        bmep_kpa = indicated - fmep - pmep
        torque_nm = bmep_kpa * p.displacement_l / (4.0 * math.pi)
        power_kw = torque_nm * rpm * 2.0 * math.pi / 60.0 / 1000.0

        displacement_m3 = p.displacement_l / 1000.0
        air_g_s = AIR_DENSITY_KG_M3 * displacement_m3 * load * rpm / 120.0 * 1000.0
        fuel_g_s = 0.0 if fuel_cut else air_g_s / afr

        return EngineState(
            rpm=rpm,
            throttle=throttle,
            cam=cam.name,
            map_kpa=101.3 * map_ratio,
            load=load,
            air_g_s=air_g_s,
            fuel_g_s=fuel_g_s,
            afr=afr,
            lambda_=lam,
            timing_deg=timing,
            mbt_deg=mbt,
            knock=knock,
            fuel_cut=fuel_cut,
            torque_nm=torque_nm,
            power_kw=power_kw,
        )

    def wot_sweep(self, rpm_start=2000, rpm_end=None, step=100):
        """Wide-open-throttle pull, like a dyno run."""
        rpm_end = rpm_end or self.profile.redline_rpm
        points = []
        rpm = rpm_start
        while rpm <= rpm_end:
            points.append(self.state(rpm, 1.0))
            rpm += step
        return points


def peaks(states):
    best_torque = max(states, key=lambda s: s.torque_nm)
    best_power = max(states, key=lambda s: s.power_kw)
    return best_torque, best_power
