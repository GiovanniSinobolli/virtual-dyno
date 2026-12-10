""" python run.py                    http://127.0.0.1:8000
    python run.py --max-sessions 6  how many visitors at once (env: MAX_SESSIONS)
"""

import argparse
import os
from pathlib import Path

from backend.checks import port_in_use
from backend.server import serve
from backend.sessions import SessionManager


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("engine", nargs="?", default=None, help="profile name sessions start with (e.g. b16)")
    ap.add_argument("--port", type=int, default=35100, help="first OBD-II (ELM327 emulator) TCP port; each session uses the next free one")
    # Hosting platforms (Render, Railway, ...) set PORT and need the server on 0.0.0.0.
    hosted = "PORT" in os.environ
    ap.add_argument("--web", type=int, default=int(os.environ.get("PORT", 8000)), help="dashboard web port")
    ap.add_argument("--host", default="0.0.0.0" if hosted else "127.0.0.1", help="address the dashboard listens on")
    ap.add_argument("--max-sessions", type=int, default=int(os.environ.get("MAX_SESSIONS", 4)))
    ap.add_argument("--ttl", type=int, default=int(os.environ.get("SESSION_TTL", 900)), help="seconds idle before a session is removed")
    args = ap.parse_args()

    if port_in_use(args.web):
        raise SystemExit(f"Web port {args.web} is already in use. Pick another with --web.")

    manager = SessionManager("profiles", args.port, args.max_sessions, args.ttl, Path(args.engine).stem if args.engine else None)

    try:
        probe = manager.create()
    except Exception as exc:
        raise SystemExit(
            f"Self-test failed: {exc!r}. Is another emulator (python -m elm ...) using ports "
            f"{args.port}-{args.port + args.max_sessions - 1}? Close it or choose --port."
        )
    manager.drop(probe.sid)

    print(f"VirtualDyno: up to {args.max_sessions} private sessions, idle timeout {args.ttl}s, OBD-II ports from {args.port}")
    print(f"Dashboard: http://{args.host}:{args.web}   (Ctrl+C to stop)")
    try:
        serve(manager, args.web, args.host)
    except KeyboardInterrupt:
        pass
    finally:
        manager.close_all()


if __name__ == "__main__":
    main()
