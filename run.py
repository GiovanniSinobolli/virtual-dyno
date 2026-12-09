"""
python run.py                  # starts with the first engine, switch engines in the browser
python run.py ls3              # start with a specific engine
Then open http://127.0.0.1:8000 

"""

import argparse
import os
import time

from backend.checks import link_matches, port_in_use
from backend.server import Poller, serve
from pathlib import Path

from emulator_plugin.garage import Garage
from emulator_plugin.virtual_car import start_emulator


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("engine", nargs="?", default=None, help="profile name to start with (e.g. b16)")
    ap.add_argument("--port", type=int, default=35100, help="OBD-II (ELM327 emulator) TCP port")
    # Hosting platforms (Render, Railway, ...) set PORT and need the server on 0.0.0.0.
    hosted = "PORT" in os.environ
    ap.add_argument("--web", type=int, default=int(os.environ.get("PORT", 8000)), help="dashboard web port")
    ap.add_argument("--host", default="0.0.0.0" if hosted else "127.0.0.1", help="address the dashboard listens on")
    args = ap.parse_args()

    if port_in_use(args.port):
        raise SystemExit(
            f"Port {args.port} is already in use, probably by an emulator you started earlier "
            f"(for example 'python -m elm ...'). Close it, or pick another port with --port."
        )
    if port_in_use(args.web):
        raise SystemExit(f"Web port {args.web} is already in use. Pick another with --web.")

    garage = Garage("profiles")
    garage.select(Path(args.engine).stem if args.engine else next(iter(garage.paths)))
    emulator = start_emulator(garage.get_car, args.port)

    poller = Poller(args.port)
    poller.start()
    while not poller.latest and poller.is_alive():
        time.sleep(0.1)
    if not poller.connected:
        raise SystemExit("Could not connect to the emulator over OBD-II.")

    # The RPM we read over OBD-II must match the car's own RPM. If it does not,
    # some other emulator is answering and the dashboard would show wrong data.
    for _ in range(15):
        time.sleep(0.2)
        if link_matches(garage.car.snapshot()["rpm"], poller.latest.get("rpm")):
            break
    else:
        raise SystemExit(
            f"The OBD-II data does not match the virtual car (car {garage.car.snapshot()['rpm']:.0f} rpm, "
            f"OBD {poller.latest.get('rpm')}). Another emulator is probably answering on port "
            f"{args.port}. Close other emulator windows or use a different --port."
        )

    print(f"{garage.car.profile.name} (+ {len(garage.paths) - 1} more): OBD-II on tcp port {args.port} (verified against the car)")
    print(f"Dashboard: http://{args.host}:{args.web}   (Ctrl+C to stop)")
    try:
        serve(garage, poller, args.web, args.host)
    except KeyboardInterrupt:
        pass
    finally:
        garage.car.stop()
        emulator.terminate()


if __name__ == "__main__":
    main()