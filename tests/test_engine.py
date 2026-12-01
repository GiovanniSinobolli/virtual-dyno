from pathlib import Path

import pytest

from engine.model import EngineModel, peaks
from engine.profile import load_profile

PROFILES = Path(__file__).resolve().parent.parent / "profiles"


def build(name):
    # Fresh profile every time, so map edits in one test never leak into another.
    return EngineModel(load_profile(PROFILES / f"{name}.yaml"))


@pytest.fixture(params=["b16", "ls3"])
def model(request):
    return build(request.param)


# ---- checks that every engine profile must pass -------------------------


def test_peak_figures_near_targets(model):
    t = model.profile.targets
    tq, pw = peaks(model.wot_sweep(rpm_start=2000, step=50))

    assert tq.torque_nm == pytest.approx(t["peak_torque_nm"], rel=0.08)
    assert abs(tq.rpm - t["peak_torque_rpm"]) <= 600
    assert pw.power_kw == pytest.approx(t["peak_power_kw"], rel=0.08)
    assert abs(pw.rpm - t["peak_power_rpm"]) <= 600


def test_more_throttle_means_more_torque(model):
    values = [model.state(4000, t / 10).torque_nm for t in range(0, 11)]
    # Closed throttle above idle cuts fuel, so start from the first fueled point.
    assert values[1:] == sorted(values[1:])
    assert values[0] < values[1]


def test_lifting_off_cuts_fuel_and_brakes_the_engine(model):
    state = model.state(4000, 0.0)
    assert state.fuel_cut
    assert state.torque_nm < 0


def test_idle_is_roughly_self_sustaining(model):
    state = model.state(model.profile.idle_rpm, 0.0)
    assert not state.fuel_cut
    # Idle torque should be a small fraction of peak torque, not a big surplus or deficit.
    assert abs(state.torque_nm) < 0.12 * model.profile.targets["peak_torque_nm"]


def test_rev_limiter_cuts_fuel(model):
    state = model.state(model.profile.rev_limit_rpm + 100, 1.0)
    assert state.fuel_cut
    assert state.fuel_g_s == 0
    assert state.torque_nm < 0


def test_power_matches_torque_and_rpm(model):
    s = model.state(5000, 1.0)
    # HP = lb-ft * rpm / 5252 (small tolerance for unit constants)
    assert s.power_hp == pytest.approx(s.torque_lbft * s.rpm / 5252, rel=0.01)


def test_fuel_map_edit_changes_the_dyno(model):
    before = model.state(6000, 1.0).torque_nm

    # Run far too lean in the 6000 rpm row.
    table = model.profile.fuel_map
    row = table.rpm_axis.index(6000)
    for col in range(len(table.load_axis)):
        table.set_cell(row, col, 16.5)

    after = model.state(6000, 1.0)
    assert after.torque_nm < before
    assert after.knock  # lean at high load trips the knock flag


def test_ignition_edit_past_mbt_costs_torque_and_knocks(model):
    before = model.state(6000, 1.0)

    table = model.profile.ignition_map
    row = table.rpm_axis.index(6000)
    for col in range(len(table.load_axis)):
        table.set_cell(row, col, 40)

    after = model.state(6000, 1.0)
    assert after.torque_nm < before.torque_nm
    assert after.knock


# ---- what makes the two engines different -------------------------------


def test_b16_vtec_gives_a_torque_step():
    model = build("b16")
    crossover = model.profile.cams[1].from_rpm
    below = model.state(crossover - 50, 1.0)
    above = model.state(crossover + 50, 1.0)

    assert below.cam == "low"
    assert above.cam == "vtec"
    assert above.torque_nm > below.torque_nm * 1.03


def test_ls3_has_no_cam_switch():
    model = build("ls3")
    assert len(model.profile.cams) == 1
    assert {s.cam for s in model.wot_sweep(step=100)} == {"main"}


def test_v8_has_far_more_low_rpm_torque_but_the_b16_revs_higher():
    b16, ls3 = build("b16"), build("ls3")

    assert ls3.state(3000, 1.0).torque_nm > 3 * b16.state(3000, 1.0).torque_nm
    assert b16.profile.redline_rpm > ls3.profile.redline_rpm
