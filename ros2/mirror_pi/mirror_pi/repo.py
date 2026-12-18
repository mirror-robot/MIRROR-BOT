"""Find the MIRROR-BOT repo folder (raspi_xo_server.py, leader_udp_test.py, raspi_accessory.py, motions/)
so the nodes reuse the plain-Python code instead of copying it.

Build with `colcon build --symlink-install` and it is found automatically; otherwise
`export MIRROR_REPO=/home/<you>/MIRROR-BOT` before running.
"""
import os
import sys
from pathlib import Path


def repo_root():
    candidates = [Path(os.environ["MIRROR_REPO"])] if os.environ.get("MIRROR_REPO") else []
    candidates += list(Path(__file__).resolve().parents)
    for folder in candidates:
        if (folder / "raspi_xo_server.py").exists():
            return folder
    raise SystemExit("mirror_pi: cannot find raspi_xo_server.py. Build with `colcon build --symlink-install` "
                     "or set MIRROR_REPO to the MIRROR-BOT folder.")


def add_to_path():
    root = repo_root()
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    return root
