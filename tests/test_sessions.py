import time

import pytest

from backend.sessions import Busy, SessionManager


@pytest.fixture
def manager():
    m = SessionManager("profiles", base_port=35200, max_sessions=2, ttl=1)
    yield m
    m.close_all()


def test_sessions_are_fully_independent(manager):
    a, b = manager.create(), manager.create()
    assert a.port != b.port and a.sid != b.sid

    a.garage.set_cell("fuel", 5, 4, 13.5)  # tune only A's car
    assert a.garage.is_tuned() and not b.garage.is_tuned()

    a.garage.car.set_throttle(1.0)  # drive only A's car; both are read over their own OBD-II link
    time.sleep(2.5)
    assert a.poller.latest["rpm"] > b.poller.latest["rpm"] + 1000
    assert b.poller.latest["speed"] == pytest.approx(0, abs=1)


def test_capacity_is_enforced(manager):
    manager.create(), manager.create()
    with pytest.raises(Busy):
        manager.create()


def test_idle_sessions_are_swept_and_their_port_reused(manager):
    first = manager.create()
    port = first.port
    time.sleep(1.3)  # ttl is 1 second
    manager.sweep()
    assert not manager.sessions and first.closed
    assert manager.create().port == port
