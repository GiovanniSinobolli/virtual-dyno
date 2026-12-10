"""A virtual car: engine model + simple drivetrain, exposed over OBD-II.

VirtualCar    runs the physics in a background thread (throttle in, state out).
build_scenario  turns the car's live state into ELM327-emulator PID answers.
start_emulator  runs the emulator in-process on a TCP port.
"""

import math
import threading
import time

from elm import Elm
from elm.obd_message import ELM_FOOTER, PA

from engine.model import EngineModel
from engine.profile import load_profile

LAUNCH_FRACTION = 0.35  # clutch-slip launch rpm, as a fraction of redline


class VirtualCar:
    def __init__(self, profile_path, tick=0.02):
        self.profile = load_profile(profile_path)
        self.model = EngineModel(self.profile)
        self.tick = tick
        self.throttle_cmd = 0.0
        self.rpm = self.profile.idle_rpm
        self.speed = 0.0  # m/s
        self.gear = 1
        self.coolant = 60.0
        self._last_shift = 0.0
        self.mode = "drive"  # or "dyno"
        peak = float(self.profile.targets.get("peak_torque_nm", 100))
        sweep_rad_s = (self.profile.redline_rpm - 2000) * 2 * math.pi / 60
        self.dyno_inertia = peak * 9.0 / sweep_rad_s  # a pull lasts about 9 seconds
        self._snap = {}
        self._step(0.0)

    # ---- control and readout -------------------------------------------
    def set_throttle(self, value):
        self.throttle_cmd = min(1.0, max(0.0, float(value)))

    def snapshot(self):
        return self._snap  # replaced atomically every tick

    # ---- physics --------------------------------------------------------
    def dyno_start(self, start_rpm=2000):
        """Strap the car to the dyno: full throttle, the engine spins a heavy drum up the revs."""
        if self.mode != "dyno":
            self.mode = "dyno"
            self.rpm = float(start_rpm)
            self.speed = 0.0
            self.throttle_cmd = 1.0

    def _step(self, dt):
        state = self._dyno_step(dt) if self.mode == "dyno" else self._drive_step(dt)
        self._publish(state, dt)

    def _dyno_step(self, dt):
        p = self.profile
        state = self.model.state(self.rpm, 1.0)
        self.rpm += state.torque_nm / self.dyno_inertia * dt * 60.0 / (2.0 * math.pi)
        gear = min(4, len(p.gear_ratios))
        self.gear = gear
        ratio = p.gear_ratios[gear - 1] * p.final_drive
        self.speed = self.rpm / ratio * 2.0 * math.pi / 60.0 * p.tire_radius_m  # display only
        if self.rpm >= p.redline_rpm:  # pull finished: back to the road
            self.mode, self.gear, self.speed = "drive", 1, 0.0
            self.throttle_cmd = 0.0
        return state

    def _drive_step(self, dt):
        p = self.profile
        state = self.model.state(self.rpm, self.throttle_cmd)
        ratio = p.gear_ratios[self.gear - 1] * p.final_drive

        force = state.torque_nm * ratio * 0.9 / p.tire_radius_m
        v = self.speed
        drag = 0.5 * 1.2 * p.cda_m2 * v * v + (0.012 * p.mass_kg * 9.81 if v > 0.1 else 0.0)
        v = max(0.0, v + (force - drag) / (p.mass_kg * 1.1) * dt)
        if self.throttle_cmd < 0.05 and v < 1.5:  # idle: the driver is on the brake
            v = max(0.0, v - 3.0 * dt)
        self.speed = v

        # Engine speed follows the wheels, with clutch slip below the launch rpm.
        wheel_rpm = v / p.tire_radius_m * ratio * 60.0 / (2.0 * math.pi)
        launch = LAUNCH_FRACTION * p.redline_rpm
        slip_rpm = p.idle_rpm + self.throttle_cmd * (launch - p.idle_rpm)
        target = max(wheel_rpm, slip_rpm, p.idle_rpm)
        self.rpm += (target - self.rpm) * min(1.0, dt * 10.0)

        now = time.monotonic()
        if now - self._last_shift > 0.6:
            if self.rpm > p.shift_rpm and self.gear < len(p.gear_ratios):
                self.gear += 1
                self._last_shift = now
            elif self.rpm < 0.4 * p.redline_rpm and self.gear > 1 and wheel_rpm > p.idle_rpm:
                self.gear -= 1
                self._last_shift = now

        return state

    def _publish(self, state, dt):
        p = self.profile
        target_temp = 88.0 + 14.0 * min(1.0, state.load)
        self.coolant += (target_temp - self.coolant) * dt / 90.0

        snap = state.to_dict()
        snap.update(
            speed_kmh=self.speed * 3.6,
            gear=self.gear,
            coolant_c=self.coolant,
            intake_c=30.0,
            mode=self.mode,
            ref_torque_nm=float(p.targets.get("peak_torque_nm", 100)),
        )
        self._snap = snap

    def start(self):
        self.stop()
        stopper = threading.Event()
        self._stopper = stopper
        threading.Thread(target=self._loop, args=(stopper,), daemon=True).start()

    def stop(self):
        stopper = getattr(self, "_stopper", None)
        if stopper:
            stopper.set()

    def _loop(self, stopper):
        last = time.monotonic()
        while not stopper.wait(self.tick):
            now = time.monotonic()
            self._step(now - last)
            last = now


# ---- OBD-II encoding ------------------------------------------------------


def _b1(x):
    return "%02X" % max(0, min(255, int(round(x))))


def _b2(x):
    x = max(0, min(65535, int(round(x))))
    return "%02X %02X" % (x >> 8, x & 0xFF)


def build_scenario(car):
    """PID entries that override the emulator's defaults with live values."""
    get_car = car if callable(car) else (lambda: car)  # a car, or a function returning the active car

    def live(pid_hex, descr, encode):
        return {
            "Request": "^01" + pid_hex + ELM_FOOTER,
            "Descr": descr,
            "ResponseFooter": lambda self, cmd, pid, uc_val: PA(encode(get_car().snapshot())),
        }

    def static(request, descr, data):
        return {"Request": "^" + request + ELM_FOOTER, "Descr": descr, "Response": PA(data)}

    pct_torque = lambda s: s["torque_nm"] / s["ref_torque_nm"] * 100.0

    return {
        # Which PIDs this car supports (bit 0x01 of each mask chains to the next block).
        "ELM_PIDS_A": static("0100", "PIDS_A", "18 3F 80 01"),  # 04 05 0B-10 11
        "ELM_PIDS_B": static("0120", "PIDS_B", "00 00 00 01"),
        "ELM_PIDS_C": static("0140", "PIDS_C", "10 00 00 01"),  # 44
        "ELM_PIDS_D": static("0160", "PIDS_D", "60 00 00 00"),  # 62 63
        "ENGINE_LOAD": live("04", "Calculated Engine Load", lambda s: _b1(s["load"] * 255)),
        "COOLANT_TEMP": live("05", "Coolant Temperature", lambda s: _b1(s["coolant_c"] + 40)),
        "INTAKE_PRESSURE": live("0B", "Intake Manifold Pressure", lambda s: _b1(s["map_kpa"])),
        "RPM": live("0C", "Engine RPM", lambda s: _b2(s["rpm"] * 4)),
        "SPEED": live("0D", "Vehicle Speed", lambda s: _b1(s["speed_kmh"])),
        "TIMING_ADVANCE": live("0E", "Timing Advance", lambda s: _b1((s["timing_deg"] + 64) * 2)),
        "INTAKE_TEMP": live("0F", "Intake Air Temp", lambda s: _b1(s["intake_c"] + 40)),
        "MAF": live("10", "Mass Air Flow", lambda s: _b2(s["air_g_s"] * 100)),
        "THROTTLE_POS": live("11", "Throttle Position", lambda s: _b1(s["throttle"] * 255)),
        "COMMANDED_EQUIV_RATIO": live("44", "Commanded Equivalence Ratio", lambda s: _b2(s["lambda_"] * 32768)),
        "ACTUAL_TORQUE": live("62", "Actual Engine Torque %", lambda s: _b1(pct_torque(s) + 125)),
        "REF_TORQUE": live("63", "Engine Reference Torque", lambda s: _b2(s["ref_torque_nm"])),
    }


def start_emulator(car, port):
    emulator = Elm(batch_mode=True, net_port=port)
    scenario = f"vcar-{port}"  # the emulator's scenario dictionary is shared, so keep names unique
    emulator.ObdMessage[scenario] = build_scenario(car)
    session = emulator.__enter__()
    while session.threadState == session.THREAD.STARTING:
        time.sleep(0.1)
    if session.threadState == session.THREAD.TERMINATED:
        raise RuntimeError(f"emulator could not start on port {port}")
    session.scenario = scenario
    session.set_sorted_obd_msg()
    return session
