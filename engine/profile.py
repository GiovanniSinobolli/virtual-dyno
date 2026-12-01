"""Engine profiles: everything that makes one engine different from another.

A profile is plain data (YAML). The model code never mentions a specific car,
so adding a new engine means adding one YAML file.
"""

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .tables import Table2D


@dataclass
class Cam:
    """One camshaft profile. VTEC = two cams, the high one starts at from_rpm."""

    name: str
    from_rpm: float
    rpms: list
    ves: list


@dataclass
class EngineProfile:
    name: str
    displacement_l: float
    cylinders: int
    idle_rpm: float
    redline_rpm: float
    rev_limit_rpm: float
    stoich_afr: float
    indicated_efficiency: float
    fmep_base_kpa: float
    fmep_per_krpm: float
    fmep_per_krpm_sq: float
    idle_map_ratio: float
    cams: list
    fuel_map: Table2D  # target AFR
    ignition_map: Table2D  # spark advance, degrees BTDC
    mbt_map: Table2D  # best-torque spark advance, degrees BTDC
    knock_margin_deg: float
    wot_lean_limit_lambda: float
    gear_ratios: list
    final_drive: float
    tire_radius_m: float
    mass_kg: float
    cda_m2: float
    shift_rpm: float
    targets: dict = field(default_factory=dict)  # published figures, used by tests

    def active_cam(self, rpm):
        chosen = self.cams[0]
        for cam in self.cams:
            if rpm >= cam.from_rpm and cam.from_rpm >= chosen.from_rpm:
                chosen = cam
        return chosen


def _table(data):
    return Table2D(data["rpm_axis"], data["load_axis"], data["values"])


def load_profile(path):
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    cams = [
        Cam(
            name=c["name"],
            from_rpm=float(c["from_rpm"]),
            rpms=[float(p[0]) for p in c["ve_curve"]],
            ves=[float(p[1]) for p in c["ve_curve"]],
        )
        for c in raw["cams"]
    ]
    cams.sort(key=lambda c: c.from_rpm)
    return EngineProfile(
        name=raw["name"],
        displacement_l=float(raw["displacement_l"]),
        cylinders=int(raw["cylinders"]),
        idle_rpm=float(raw["idle_rpm"]),
        redline_rpm=float(raw["redline_rpm"]),
        rev_limit_rpm=float(raw["rev_limit_rpm"]),
        stoich_afr=float(raw["stoich_afr"]),
        indicated_efficiency=float(raw["indicated_efficiency"]),
        fmep_base_kpa=float(raw["friction"]["base_kpa"]),
        fmep_per_krpm=float(raw["friction"]["per_krpm"]),
        fmep_per_krpm_sq=float(raw["friction"]["per_krpm_sq"]),
        idle_map_ratio=float(raw["idle_map_ratio"]),
        cams=cams,
        fuel_map=_table(raw["fuel_map"]),
        ignition_map=_table(raw["ignition_map"]),
        mbt_map=_table(raw["mbt_map"]),
        knock_margin_deg=float(raw["protection"]["knock_margin_deg"]),
        wot_lean_limit_lambda=float(raw["protection"]["wot_lean_limit_lambda"]),
        gear_ratios=[float(g) for g in raw["drivetrain"]["gear_ratios"]],
        final_drive=float(raw["drivetrain"]["final_drive"]),
        tire_radius_m=float(raw["drivetrain"]["tire_radius_m"]),
        mass_kg=float(raw["drivetrain"]["mass_kg"]),
        cda_m2=float(raw["drivetrain"]["cda_m2"]),
        shift_rpm=float(raw["drivetrain"]["shift_rpm"]),
        targets=raw.get("targets", {}),
    )
