"""to start both virtual cars

    python run.py profiles/b16.yaml
    python run.py profiles/ls3.yaml --port 35001 --web 8001

"""

import argparse
import time

from backend.server import Poller, serve
from emulator_plugin.virtual_car import VirtualCar, start_emulator


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("profile", nargs="?", default="profiles/b16.yaml")
    ap.add_argument("--port", type=int, default=35000, help="OBD-II (ELM327 emulator) TCP port")
    ap.add_argument("--web", type=int, default=8000, help="dashboard web port")
    args = ap.parse_args()

    car = VirtualCar(args.profile)
    car.start()
    emulator = start_emulator(car, args.port)

    poller = Poller(args.port, car.profile.stoich_afr)
    poller.start()
    while not poller.latest and poller.is_alive():
        time.sleep(0.1)
    if not poller.connected:
        raise SystemExit("Could not connect to the emulator over OBD-II.")

    print(f"{car.profile.name}: OBD-II on tcp port {args.port}")
    print(f"Dashboard: http://127.0.0.1:{args.web}   (Ctrl+C to stop)")
    try:
        serve(car, poller, args.web)
    except KeyboardInterrupt:
        pass
    finally:
        car.stop()
        emulator.terminate()


if __name__ == "__main__":
    main()
