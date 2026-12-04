"""The garage: every engine profile in profiles/, one active at a time.

Switching engines swaps which car the emulator answers for, so the OBD-II link
stays up. Each car is kept once created, so a tune survives switching away and back.
"""

from pathlib import Path

from engine.model import EngineModel
from engine.profile import load_profile

from .virtual_car import VirtualCar

MAPS = {"fuel": "fuel_map", "ignition": "ignition_map"}
LIMITS = {"fuel": (9.0, 20.0), "ignition": (0.0, 60.0)}


class Garage:
    def __init__(self, profile_dir="profiles"):
        self.paths = {p.stem: p for p in sorted(Path(profile_dir).glob("*.yaml"))}
        self.names = {cid: load_profile(path).name for cid, path in self.paths.items()}
        self.cars, self.stock = {}, {}
        self.car, self.active_id = None, None

    def get_car(self):
        return self.car

    def listing(self):
        return {"cars": [{"id": c, "name": n} for c, n in self.names.items()], "active": self.active_id}

    def select(self, cid):
        if cid not in self.paths:
            raise KeyError(cid)
        if self.car:
            self.car.set_throttle(0.0)
            self.car.stop()
        if cid not in self.cars:
            self.cars[cid] = VirtualCar(self.paths[cid])
            self.stock[cid] = EngineModel(load_profile(self.paths[cid]))
        self.car, self.active_id = self.cars[cid], cid
        self.car.start()

    # ---- tuning ---------------------------------------------------------
    def _tables(self, name):
        attr = MAPS[name]
        return getattr(self.car.profile, attr), getattr(self.stock[self.active_id].profile, attr)

    def map_data(self, name):
        live, stock = self._tables(name)
        return {"rpm_axis": live.rpm_axis, "load_axis": live.load_axis,
                "values": live.values, "stock": stock.values}

    def set_cell(self, name, row, col, value):
        low, high = LIMITS[name]
        self._tables(name)[0].set_cell(int(row), int(col), min(high, max(low, float(value))))

    def reset(self):
        for name, attr in MAPS.items():
            setattr(self.car.profile, attr, self._tables(name)[1].copy())

    def is_tuned(self):
        return any(live.values != stock.values for live, stock in (self._tables(n) for n in MAPS))

    def curve(self):
        """Exact wide-open-throttle curves from the model: stock tune vs the current tune."""
        def points(model):
            return [{"rpm": s.rpm, "torque_lbft": s.torque_lbft, "power_hp": s.power_hp,
                     "afr": s.afr, "knock": s.knock}
                    for s in model.wot_sweep(2000, model.profile.redline_rpm, 100)]
        return {"stock": points(self.stock[self.active_id]), "tuned": points(self.car.model)}
