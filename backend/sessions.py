"""One private session per visitor: its own cars, tunes, dyno runs and OBD-II emulator.

A visitor gets a session (and a cookie) the first time their page asks for /cars.
Sessions are capped, and idle ones are cleaned up so a public link cannot eat the server.
"""

import secrets
import threading
import time

from emulator_plugin.garage import Garage
from emulator_plugin.virtual_car import start_emulator

from .checks import link_matches, port_in_use
from .server import Dyno, Poller


class Busy(Exception):
    """Every session slot is taken."""


class Session:
    def __init__(self, sid, port, profile_dir, engine=None):
        self.sid, self.port = sid, port
        self.closed = False
        self.touched = time.time()
        self.garage = Garage(profile_dir)
        self.garage.select(engine if engine in self.garage.paths else next(iter(self.garage.paths)))
        self.emulator = start_emulator(self.garage.get_car, port)
        self.poller = Poller(port)
        self.poller.start()
        self.dyno = Dyno(self.garage, self.poller)
        try:
            self._verify()
        except Exception:
            self.close()
            raise

    def _verify(self):
        """The RPM read over OBD-II must match the car, or something else is answering."""
        for _ in range(25):
            time.sleep(0.2)
            if self.poller.connected and link_matches(self.garage.car.snapshot()["rpm"], self.poller.latest.get("rpm")):
                return
        raise RuntimeError(f"OBD-II data on port {self.port} does not match the virtual car")

    def touch(self):
        self.touched = time.time()

    def close(self):
        self.closed = True
        self.poller.stop()
        for car in self.garage.cars.values():
            car.stop()
        self.emulator.terminate()


class SessionManager:
    def __init__(self, profile_dir="profiles", base_port=35100, max_sessions=4, ttl=900, engine=None):
        self.profile_dir, self.base_port, self.max, self.ttl, self.engine = profile_dir, base_port, max_sessions, ttl, engine
        self.sessions = {}
        self.lock = threading.Lock()
        threading.Thread(target=self._reap, daemon=True).start()

    def get(self, sid):
        return self.sessions.get(sid)

    def create(self):
        with self.lock:
            if len(self.sessions) >= self.max:
                raise Busy()
            used = {s.port for s in self.sessions.values()}
            free = [p for p in range(self.base_port, self.base_port + self.max) if p not in used and not port_in_use(p)]
            if not free:
                raise Busy()
            session = Session(secrets.token_urlsafe(24), free[0], self.profile_dir, self.engine)
            self.sessions[session.sid] = session
            return session

    def drop(self, sid):
        with self.lock:
            session = self.sessions.pop(sid, None)
        if session:
            session.close()

    def sweep(self):
        now = time.time()
        for sid in [i for i, s in list(self.sessions.items()) if now - s.touched > self.ttl]:
            self.drop(sid)

    def _reap(self):
        while True:
            time.sleep(20)
            self.sweep()

    def close_all(self):
        for sid in list(self.sessions):
            self.drop(sid)
