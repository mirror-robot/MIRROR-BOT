#!/usr/bin/env python3
"""Rebuild motions/xo_*.json from the laptop's X-O calibration (laptop/xo_hardcoded_poses.json).

    python3 make_xo_motions.py path/to/xo_hardcoded_poses.json

Run it again after every re-calibration, then restart raspi_xo_server.py. HOME and MID (the
intermediate pose between the pick-up and a square) are the ones in xo_squares.ino.
"""
import json
import sys
from pathlib import Path

HOME = [1758, 2451, 2780, 2780, 1358, 1407]
MID = [1732, 1202, 1360, 812, 1317, 983]
JOINTS = ["Base", "Shoulder", "Elbow", "Forearm", "Wrist", "Gripper"]


def write(folder, name, pulses):
    payload = {"format": 1, "joints": JOINTS, "source_pulses_us": [int(p) for p in pulses],
               "samples": [{"t_ms": 0, "deltas": [0, 0, 0, 0, 0, 0]}]}
    (folder / f"{name}.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    poses = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    folder = Path(__file__).resolve().parent / "motions"
    write(folder, "xo_home", HOME)
    write(folder, "xo_mid", MID)
    write(folder, "xo_pick", poses["pick"])
    for index, pulses in poses["squares"].items():
        write(folder, f"xo_square_{index}", pulses)
    print("wrote xo_home, xo_mid, xo_pick, xo_square_0..8; gripper closed =", poses["grip_closed"])


if __name__ == "__main__":
    main()
