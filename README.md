# VirtualDyno

Virtual cars served over OBD-II (ELM327 emulator), with a live dashboard, a dyno and a tune page.
One launcher, every engine in `profiles/`, switched from the browser.

## Run

    pip install -r requirements-dev.txt
    python run.py            # then open http://127.0.0.1:8000
    python run.py ls3        # optional: new sessions start with a specific engine

Close any other emulator windows first (`python -m elm ...`): they would answer on the wrong port.

## Sessions

Every visitor gets a private session (own cars, tunes, dyno runs and OBD-II emulator), tracked by a cookie.
`MAX_SESSIONS` (default 4) caps visitors at once; `SESSION_TTL` (default 900 s) removes idle sessions.

## Docker

    docker build -t virtual-dyno .
    docker run --rm -p 8000:8000 virtual-dyno      # then open http://127.0.0.1:8000
    docker compose up --build                       # same thing, settings in docker-compose.yml

## Pages

- `/`      Dashboard and dyno: live gauges, throttle (hold Space for full), "Run pull" with overlaid runs
- `/tune`  Fuel (AFR) and ignition maps: edit cells, see the stock-vs-tuned power curves update instantly

## Add an engine

Copy `profiles/b16.yaml` to `profiles/<name>.yaml`, edit it, restart. It shows up in the dropdown.

## Layout

- `engine/`           engine model (RPM + throttle + maps -> torque, power, air, fuel)
- `profiles/`         one YAML per engine (VE curve, fuel/ignition maps, drivetrain)
- `emulator_plugin/`  virtual car physics, dyno mode, garage, and the OBD-II scenario
- `backend/`          OBD-II poller, sessions, start-up checks, web server
- `dashboard/`        index.html, tune.html, common.js
- `tests/`            `python -m pytest -q`
