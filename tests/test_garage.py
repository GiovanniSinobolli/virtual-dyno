import time
from pathlib import Path

import pytest

from emulator_plugin.garage import Garage

PROFILES = Path(__file__).resolve().parent.parent / "profiles"


@pytest.fixture
def garage():
    g = Garage(PROFILES)
    g.select("b16")
    yield g
    g.car.stop()


def at(curve, rpm):
    return next(p for p in curve if p["rpm"] == rpm)


def test_lists_every_profile(garage):
    assert {"b16", "ls3"} <= {c["id"] for c in garage.listing()["cars"]}


def test_switching_keeps_each_cars_tune(garage):
    garage.set_cell("fuel", 5, 4, 13.5)
    garage.select("ls3")
    assert garage.active_id == "ls3" and not garage.is_tuned()
    garage.select("b16")
    assert garage.map_data("fuel")["values"][5][4] == 13.5 and garage.is_tuned()


def test_reset_restores_stock(garage):
    garage.set_cell("ignition", 3, 2, 50)
    garage.reset()
    assert not garage.is_tuned()


def test_edits_are_clamped_to_sane_limits(garage):
    garage.set_cell("fuel", 0, 0, 99)
    garage.set_cell("ignition", 0, 0, -5)
    assert garage.map_data("fuel")["values"][0][0] == 20.0
    assert garage.map_data("ignition")["values"][0][0] == 0.0


def test_lean_edit_lowers_only_the_tuned_curve(garage):
    before = garage.curve()
    for col in range(5):
        garage.set_cell("fuel", 5, col, 16.5)  # the 6000 rpm row
    after = garage.curve()
    assert at(after["tuned"], 6000)["power_hp"] < at(before["tuned"], 6000)["power_hp"]
    assert at(after["tuned"], 6000)["knock"]
    assert at(after["stock"], 6000)["power_hp"] == at(before["stock"], 6000)["power_hp"]


def test_dyno_pull_matches_the_static_curve(garage):
    car = garage.car
    car.stop()
    time.sleep(0.1)
    car.dyno_start()
    best, steps = 0.0, 0
    while car.mode == "dyno" and steps < 5000:
        car._step(0.02)
        best = max(best, car.snapshot()["power_hp"])
        steps += 1
    assert car.mode == "drive" and car.gear == 1
    assert best == pytest.approx(max(p["power_hp"] for p in garage.curve()["tuned"]), rel=0.03)
    assert 150 < steps < 1500  # a pull lasts a few seconds up to about half a minute
