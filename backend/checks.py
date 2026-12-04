"""Start-up sanity checks, so a wrong setup fails loudly instead of showing wrong data."""

import socket


def port_in_use(port, host="127.0.0.1"):
    """True if something is already listening on the port."""
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def link_matches(car_rpm, obd_rpm, tol_abs=150, tol_rel=0.10):
    """The RPM read over OBD-II must agree with the virtual car's own RPM."""
    if obd_rpm is None:
        return False
    return abs(car_rpm - obd_rpm) <= max(tol_abs, tol_rel * car_rpm)
