"""Print a wide-open-throttle pull for a profile.

Usage (from the project root):
    python -m engine.sweep profiles/b16.yaml
"""

import sys

from .model import EngineModel, peaks
from .profile import load_profile


def main(path):
    model = EngineModel(load_profile(path))
    states = model.wot_sweep(rpm_start=2000, step=250)

    print(f"{model.profile.name}  (crank figures)")
    print(f"{'RPM':>6} {'cam':>5} {'lb-ft':>7} {'hp':>7} {'AFR':>6} {'spark':>6}  flags")
    for s in states:
        flags = " ".join(f for f, on in (("KNOCK", s.knock), ("CUT", s.fuel_cut)) if on)
        print(
            f"{s.rpm:6.0f} {s.cam:>5} {s.torque_lbft:7.1f} {s.power_hp:7.1f} "
            f"{s.afr:6.1f} {s.timing_deg:6.1f}  {flags}"
        )

    tq, pw = peaks(states)
    print(f"\nPeak torque: {tq.torque_lbft:.1f} lb-ft ({tq.torque_nm:.1f} Nm) @ {tq.rpm:.0f} rpm")
    print(f"Peak power : {pw.power_hp:.1f} hp ({pw.power_kw:.1f} kW) @ {pw.rpm:.0f} rpm")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "profiles/b16.yaml")
