"""Backend: OBD-II poller + a tiny web server (standard library only).

Telemetry comes over OBD-II exactly as it would from a real adapter.
Throttle is the one thing that is not OBD: it is the driver's foot, so it
goes straight to the virtual car.

  GET  /  /tune  /common.js     the dashboard pages
  GET  /cars, POST /car         list engines, switch the active one
  GET  /info, /stream           car limits, live telemetry (Server-Sent Events)
  POST /throttle                {"value": 0..1}
  POST /dyno/start|clear, GET /dyno   run a pull (recorded over OBD-II), list runs
  GET  /map?name=fuel|ignition, POST /map/cell, /map/reset   the tune
  GET  /curve                   exact stock-vs-tuned power curves from the model
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import obd
from obd import OBDCommand

PAGES = Path(__file__).resolve().parent.parent / "dashboard"
FILES = {"/": ("index.html", "text/html; charset=utf-8"), "/tune": ("tune.html", "text/html; charset=utf-8"),
         "/common.js": ("common.js", "text/javascript; charset=utf-8")}
KW_TO_HP = 1.34102
NM_TO_LBFT = 0.737562

# python-OBD has no named commands for the torque PIDs, so define them.
ACTUAL_TORQUE = OBDCommand("ACTUAL_TORQUE", "Actual engine torque %", b"0162", 3,
                           lambda m: m[0].data[-1] - 125)
REF_TORQUE = OBDCommand("REF_TORQUE", "Engine reference torque", b"0163", 4,
                        lambda m: m[0].data[-2] * 256 + m[0].data[-1])

PIDS = {
    "rpm": obd.commands.RPM,
    "speed": obd.commands.SPEED,
    "coolant": obd.commands.COOLANT_TEMP,
    "load": obd.commands.ENGINE_LOAD,
    "map": obd.commands.INTAKE_PRESSURE,
    "timing": obd.commands.TIMING_ADVANCE,
    "maf": obd.commands.MAF,
    "throttle": obd.commands.THROTTLE_POS,
    "lambda": obd.commands.COMMANDED_EQUIV_RATIO,
}


def _num(response):
    if response.is_null():
        return None
    value = response.value
    return float(getattr(value, "magnitude", value))


class Poller(threading.Thread):
    def __init__(self, port, stoich_afr=14.7):
        super().__init__(daemon=True)
        self.port, self.stoich = port, stoich_afr
        self.latest = {}
        self.connected = False

    def run(self):
        conn = obd.OBD(f"socket://127.0.0.1:{self.port}", baudrate=38400, fast=False)
        self.connected = conn.is_connected()
        while self.connected:
            data = {k: _num(conn.query(cmd)) for k, cmd in PIDS.items()}
            pct = _num(conn.query(ACTUAL_TORQUE, force=True))
            ref = _num(conn.query(REF_TORQUE, force=True))
            if pct is not None and ref is not None and data["rpm"] is not None:
                tq = pct / 100.0 * ref
                kw = tq * data["rpm"] * 2 * 3.14159265 / 60000.0
                data.update(torque_nm=tq, torque_lbft=tq * NM_TO_LBFT, power_hp=kw * KW_TO_HP)
            if data["lambda"] is not None:
                data["afr"] = data["lambda"] * self.stoich
            data["t"] = time.time()
            self.latest = data
            time.sleep(0.05)


class Dyno:
    """Records a pull from the OBD-II telemetry while the car pulls the drum."""

    def __init__(self, garage, poller):
        self.garage, self.poller = garage, poller
        self.runs, self.running = [], False

    def start(self):
        if self.running:
            return False
        self.running = True
        threading.Thread(target=self._run, daemon=True).start()
        return True

    def _run(self):
        car, cid = self.garage.car, self.garage.active_id
        tuned = self.garage.is_tuned()
        n = sum(1 for r in self.runs if r["car"] == cid) + 1
        points, last_t = [], None
        car.dyno_start()
        started = time.time()
        while car.mode == "dyno" and time.time() - started < 40:
            d = self.poller.latest
            if d.get("t") != last_t and d.get("power_hp") is not None:
                last_t = d["t"]
                points.append({k: d[k] for k in ("rpm", "torque_lbft", "power_hp", "afr") if k in d})
            time.sleep(0.03)
        if points:
            hp, tq = max(points, key=lambda x: x["power_hp"]), max(points, key=lambda x: x["torque_lbft"])
            self.runs.append({"car": cid, "label": f"{self.garage.names[cid]} #{n} {'tuned' if tuned else 'stock'}",
                              "tuned": tuned, "points": points, "peak_hp": hp["power_hp"], "peak_hp_rpm": hp["rpm"],
                              "peak_tq": tq["torque_lbft"], "peak_tq_rpm": tq["rpm"]})
        self.running = False


def make_handler(garage, poller, dyno):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, body, ctype="application/json", code=200):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path, _, query = self.path.partition("?")
            if path in FILES:
                name, ctype = FILES[path]
                self._send((PAGES / name).read_bytes(), ctype)
            elif path == "/cars":
                self._send(garage.listing())
            elif path == "/info":
                p = garage.car.profile
                self._send({"name": p.name, "idle": p.idle_rpm, "redline": p.redline_rpm})
            elif path == "/dyno":
                runs = [r for r in dyno.runs if r["car"] == garage.active_id]
                self._send({"running": dyno.running, "runs": runs})
            elif path == "/map":
                name = query.partition("name=")[2] or "fuel"
                self._send(garage.map_data(name))
            elif path == "/curve":
                self._send(garage.curve())
            elif path == "/stream":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                try:
                    while True:
                        self.wfile.write(f"data: {json.dumps(poller.latest)}\n\n".encode())
                        self.wfile.flush()
                        time.sleep(0.1)
                except OSError:
                    pass
            else:
                self._send(b"not found", "text/plain", 404)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            path = self.path
            if path == "/throttle":
                garage.car.set_throttle(body["value"])
            elif path == "/car" and not dyno.running:
                garage.select(body["id"])
            elif path == "/dyno/start":
                dyno.start()
            elif path == "/dyno/clear":
                dyno.runs.clear()
            elif path == "/map/cell":
                garage.set_cell(body["name"], body["row"], body["col"], body["value"])
            elif path == "/map/reset":
                garage.reset()
            else:
                return self._send(b"not found", "text/plain", 404)
            self._send({"ok": True})

    return Handler


def serve(garage, poller, port=8000, host="127.0.0.1"):
    dyno = Dyno(garage, poller)
    server = ThreadingHTTPServer((host, port), make_handler(garage, poller, dyno))
    server.daemon_threads = True
    server.serve_forever()