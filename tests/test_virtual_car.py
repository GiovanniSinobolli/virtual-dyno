from pathlib import Path

import pytest

from emulator_plugin.virtual_car import VirtualCar, build_scenario

PROFILES = Path(__file__).resolve().parent.parent / "profiles"


def run(car, seconds, dt=0.02):
    for _ in range(int(seconds / dt)):
        car._step(dt)


@pytest.fixture(params=["b16", "ls3"])
def car(request):
    return VirtualCar(PROFILES / f"{request.param}.yaml")


def test_car_sits_still_at_idle(car):
    run(car, 5)
    assert car.snapshot()["speed_kmh"] == pytest.approx(0, abs=0.5)
    assert car.rpm == pytest.approx(car.profile.idle_rpm, rel=0.05)


def test_full_throttle_accelerates_and_shifts(car):
    car.set_throttle(1.0)
    run(car, 10)
    snap = car.snapshot()
    assert snap["speed_kmh"] > 80
    assert car.gear > 1
    assert car.rpm < car.profile.rev_limit_rpm * 1.05


def test_lifting_off_slows_the_car(car):
    car.set_throttle(1.0)
    run(car, 8)
    fast = car.snapshot()["speed_kmh"]
    car.set_throttle(0.0)
    run(car, 5)
    assert car.snapshot()["speed_kmh"] < fast


def test_scenario_covers_the_pids_the_dashboard_reads(car):
    scenario = build_scenario(car)
    for key in ("RPM", "SPEED", "COOLANT_TEMP", "ENGINE_LOAD", "INTAKE_PRESSURE",
                "TIMING_ADVANCE", "MAF", "THROTTLE_POS", "COMMANDED_EQUIV_RATIO",
                "ACTUAL_TORQUE", "REF_TORQUE", "ELM_PIDS_A"):
        assert key in scenario


def test_link_check_catches_a_foreign_emulator():
    from backend.checks import link_matches

    assert link_matches(850, 852)  # same car, tiny polling lag
    assert link_matches(5000, 5300)  # within 10 percent
    assert not link_matches(850, 2400)  # a different emulator's "sequence" values
    assert not link_matches(850, None)
