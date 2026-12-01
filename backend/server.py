"""Backend: OBD-II poller + a tiny web server (standard library only).

Telemetry comes over OBD-II exactly as it would from a real adapter.
Throttle is the one thing that is not OBD: it is the driver's foot, so it
goes straight to the virtual car.

  GET  /         the dashboard
  GET  /info     car name and limits
  GET  /stream   live telemetry (Server-Sent Events, ~10 Hz)
  POST /throttle {"value": 0..1}
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import obd
from obd import OBDCommand

DASHBOARD = Path(__file__).resolve().parent.parent / "dashboard" / "index.html"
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


def make_handler(car, poller):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, body, ctype, code=200):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/":
                self._send(DASHBOARD.read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/info":
                p = car.profile
                info = {"name": p.name, "idle": p.idle_rpm, "redline": p.redline_rpm,
                        "peak_torque_nm": p.targets.get("peak_torque_nm"),
                        "peak_power_kw": p.targets.get("peak_power_kw")}
                self._send(json.dumps(info).encode(), "application/json")
            elif self.path == "/stream":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                try:
                    while True:
                        self.wfile.write(f"data: {json.dumps(poller.latest)}\n\n".encode())
                        self.wfile.flush()
                        time.sleep(0.1)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
            else:
                self._send(b"not found", "text/plain", 404)

        def do_POST(self):
            if self.path == "/throttle":
                length = int(self.headers.get("Content-Length", 0))
                car.set_throttle(json.loads(self.rfile.read(length))["value"])
                self._send(b"{}", "application/json")
            else:
                self._send(b"not found", "text/plain", 404)

    return Handler


def serve(car, poller, port=8000):
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(car, poller))
    server.daemon_threads = True
    server.serve_forever()
