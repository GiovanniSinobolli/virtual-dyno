# VirtualDyno

A virtual car served over OBD-II (ELM327 emulator) with a live web dashboard.

## Run

    pip install -r requirements.txt
    python run.py profiles/b16.yaml      # or profiles/ls3.yaml
    # open http://127.0.0.1:8000

Two cars at once: use different ports, e.g.
`python run.py profiles/ls3.yaml --port 35001 --web 8001`

## Layout

- `engine/`           engine model (RPM + throttle + maps -> torque, power, air, fuel)
- `profiles/`         one YAML per engine (VE curve, fuel/ignition maps, drivetrain)
- `emulator_plugin/`  virtual car physics + the OBD-II scenario for the emulator
- `backend/`          OBD-II poller and web server
- `dashboard/`        the live dashboard (single HTML file)
- `tests/`            `python -m pytest -q`
