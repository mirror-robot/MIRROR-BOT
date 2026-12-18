#!/usr/bin/env python3
"""TCP server for the Raspberry Pi (192.168.1.11): the laptop sends X-O commands here, the Pi moves the
Follower arm (UDP motion packets to 192.168.1.9:5007) and can run the tic-tac-toe model.

Run on the Pi, in the repo folder (next to leader_udp_test.py and motions/):

    python3 raspi_xo_server.py                  # listens on 0.0.0.0:5050
    python3 raspi_xo_server.py --dry            # no packets sent, just prints (safe test)

One text line per command, one line back ("OK ..." or "ERR ..."). A move command answers when the arm
has arrived, so the next command continues from where the arm is:

    PING                      -> OK PONG
    STATUS                    -> OK {json: pose, busy, follower ping, motion files ...}
    HOME | PICK | MID         -> move there (MID = the intermediate pose between pick-up and square)
    DANCE                     -> victory dance, ends at HOME
    SQ <0-8>                  -> move over arm square 0-8 (0 = cell 11 ... 8 = cell 33)
    PLAY <0-8>                -> pick a piece, carry it to the square, release, wait at MID
    SEQ <pose> <pose> ...     -> chain of poses: xo_home xo_pick xo_square_4 ...
    AI <9 chars>              -> OK <cell 0-8> : the model's O move for a board (X, O or '.' / space)
    PLAYAI <9 chars>          -> compute the O move, then PLAY it (board cell -> arm square mapping applied)
    STOP                      -> abort the movement in progress
    QUIT                      -> close this connection

Moves are smooth: the Pi sends a packet every 20 ms from the current pose to the target.
"""
import argparse
import json
import platform
import socket
import socketserver
import subprocess
import threading
import time
from functools import lru_cache
from pathlib import Path

import leader_udp_test as L

PORT = 5050
STEP_S = 0.02                       # one packet every 20 ms while moving
GRIP_CLOSED_US = 1359               # gripper pulse when holding a piece (X-O calibration)
HOME_NAME, PICK_NAME, MID_NAME = "xo_home", "xo_pick", "xo_mid"


# ----------------------------------------------------------------------------- the model (minimax)
LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6))
PREFER = (1, 0, 1, 0, 2, 0, 1, 0, 1)


def winner(board):
    for a, b, c in LINES:
        if board[a] != " " and board[a] == board[b] == board[c]:
            return board[a]
    return None


@lru_cache(maxsize=None)
def score(board, turn):
    if winner(board):
        return -(1 + board.count(" "))
    if " " not in board:
        return 0
    nxt = "X" if turn == "O" else "O"
    return max(-score(board[:i] + turn + board[i + 1:], nxt) for i, v in enumerate(board) if v == " ")


def best_move(board, symbol="O"):
    """Cell 0-8 for `symbol`, or None when the game is over. Minimax: never loses."""
    if winner(board) or " " not in board:
        return None
    other = "X" if symbol == "O" else "O"
    return max((i for i, v in enumerate(board) if v == " "),
               key=lambda i: (-score(board[:i] + symbol + board[i + 1:], other), PREFER[i]))


def arm_square(cell):
    """Board cell 0-8 -> arm square 0-8: the arm's grid is the board mirrored across the diagonal."""
    return (2 - cell % 3) * 3 + (2 - cell // 3)


def parse_board(text):
    text = text.strip().upper().replace(".", " ").replace("_", " ").replace("-", " ")
    if len(text) != 9 or any(c not in "XO " for c in text):
        raise ValueError("board must be 9 characters of X, O and '.' (or space)")
    if abs(text.count("X") - text.count("O")) > 1:
        raise ValueError("impossible board (piece counts)")
    return text


# ----------------------------------------------------------------------------- the arm
class Arm:
    def __init__(self, follower, dry=False, speed_dps=60.0, motions_dir=None):
        self.follower, self.dry, self.speed = follower, dry, speed_dps
        self.motions_dir = Path(motions_dir or L.MOTIONS_DIR)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.seq = L.SequenceGenerator()
        self.deltas = [0] * 6                      # where the Follower is now (it boots at its home = 0)
        self.pose = "boot"
        self.busy = False
        self.lock = threading.Lock()               # one movement at a time
        self.abort = threading.Event()

    # -- poses
    def pulses(self, name):
        path = L.motion_path(name, self.motions_dir)
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        pulses = data.get("source_pulses_us")
        if not pulses:
            raise ValueError(f"{name}: no source_pulses_us in the motion file")
        return [int(p) for p in pulses]

    def target(self, name, gripper=None):
        pulses = self.pulses(name)
        if gripper is not None:
            pulses[5] = gripper
        return list(L.pulse_targets_to_deltas(pulses))

    def missing_files(self):
        names = [HOME_NAME, PICK_NAME, MID_NAME] + [f"xo_square_{i}" for i in range(9)]
        return [n for n in names if not L.motion_path(n, self.motions_dir).exists()]

    # -- movement
    def _send(self, deltas):
        if not self.dry:
            self.sock.sendto(L.build_motion_packet(self.seq.next(), deltas), self.follower)

    def goto(self, target, label):
        """Glide from the current pose to `target`; returns False if STOP aborted it."""
        start = list(self.deltas)
        biggest = max(abs(t - s) for t, s in zip(target, start)) / 100.0       # degrees
        steps = max(1, int(max(0.3, biggest / self.speed) / STEP_S))
        for k in range(1, steps + 1):
            if self.abort.is_set():
                return False
            now = [round(s + (t - s) * k / steps) for s, t in zip(start, target)]
            self._send(now)
            self.deltas = now
            time.sleep(STEP_S)
        self.pose = label
        return True

    def run(self, plan):
        """plan = [(label, deltas, pause_s), ...]. One at a time; later commands continue from here."""
        with self.lock:
            self.abort.clear()
            self.busy = True
            try:
                for label, deltas, pause in plan:
                    if not self.goto(deltas, label):
                        return False
                    time.sleep(pause)
                return True
            finally:
                self.busy = False

    def play_plan(self, square):
        sq = f"xo_square_{square}"
        return [
            (PICK_NAME, self.target(PICK_NAME), 0.4),                          # over the piece, gripper open
            ("grip", self.target(PICK_NAME, GRIP_CLOSED_US), 0.5),             # close on it
            (MID_NAME + "+grip", self.target(MID_NAME, GRIP_CLOSED_US), 0.2),  # via the intermediate pose
            (sq + "+grip", self.target(sq, GRIP_CLOSED_US), 0.4),              # over the square, holding
            (sq, self.target(sq), 0.5),                                        # release
            (MID_NAME, self.target(MID_NAME), 0.2),                            # wait at the intermediate pose
        ]

    def dance_plan(self):
        """Victory dance, like xo_squares.ino: sway the base, twist the wrist, flap the gripper."""
        home = self.pulses(HOME_NAME)
        plan = [(HOME_NAME, self.target(HOME_NAME), 0.2)]
        for _ in range(3):
            for side in (-1, 1):
                pulses = list(home)
                pulses[0] += side * 300
                pulses[4] -= side * 400
                pulses[5] = 1107 if side < 0 else GRIP_CLOSED_US
                plan.append(("dance", list(L.pulse_targets_to_deltas(pulses)), 0.1))
        plan.append((HOME_NAME, self.target(HOME_NAME), 0.0))
        return plan

    # -- checks
    def follower_ping(self):
        host = self.follower[0]
        flags = ["-n", "1", "-w", "1000"] if platform.system() == "Windows" else ["-c", "1", "-W", "1"]
        try:
            return subprocess.run(["ping", *flags, host], capture_output=True, timeout=4).returncode == 0
        except Exception:
            return False

    def status(self):
        return {"pose": self.pose, "deltas": self.deltas, "busy": self.busy, "dry": self.dry,
                "follower": f"{self.follower[0]}:{self.follower[1]}", "follower_ping": self.follower_ping(),
                "missing_motion_files": self.missing_files(), "speed_dps": self.speed}


# ----------------------------------------------------------------------------- the server
def handle_line(arm, line):
    """One command line -> one reply line."""
    parts = line.strip().split()
    if not parts:
        return "ERR empty command"
    cmd, args = parts[0].upper(), parts[1:]
    try:
        if cmd == "PING":
            return "OK PONG"
        if cmd == "STATUS":
            return "OK " + json.dumps(arm.status())
        if cmd == "STOP":
            arm.abort.set()
            return "OK STOPPED"
        if cmd in ("HOME", "PICK", "MID"):
            name = {"HOME": HOME_NAME, "PICK": PICK_NAME, "MID": MID_NAME}[cmd]
            ok = arm.run([(name, arm.target(name), 0.0)])
            return f"OK {name}" if ok else "ERR stopped"
        if cmd == "DANCE":
            return "OK DANCE done" if arm.run(arm.dance_plan()) else "ERR stopped"
        if cmd == "SQ":
            square = int(args[0])
            if not 0 <= square <= 8:
                return "ERR square must be 0-8"
            name = f"xo_square_{square}"
            return f"OK {name}" if arm.run([(name, arm.target(name), 0.0)]) else "ERR stopped"
        if cmd == "PLAY":
            square = int(args[0])
            if not 0 <= square <= 8:
                return "ERR square must be 0-8"
            return f"OK PLACED {square}" if arm.run(arm.play_plan(square)) else "ERR stopped"
        if cmd == "SEQ":
            if not args:
                return "ERR give pose names"
            plan = [(n, arm.target(n), 0.3) for n in args]
            return "OK " + " ".join(args) if arm.run(plan) else "ERR stopped"
        if cmd in ("AI", "PLAYAI"):
            board = parse_board(line.strip().split(None, 1)[1])
            cell = best_move(board, "O")
            if cell is None:
                return "OK NONE game over"
            if cmd == "AI":
                return f"OK {cell}"
            ok = arm.run(arm.play_plan(arm_square(cell)))
            return f"OK {cell} arm={arm_square(cell)}" if ok else "ERR stopped"
        return f"ERR unknown command {cmd}"
    except (ValueError, IndexError) as error:
        return f"ERR {error}"
    except OSError as error:
        return f"ERR network: {error}"


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        who = self.client_address[0]
        print(f"[{who}] connected", flush=True)
        for raw in self.rfile:
            line = raw.decode("utf-8", "replace").strip()
            if line.upper() == "QUIT":
                break
            reply = handle_line(self.server.arm, line)
            print(f"[{who}] {line!r} -> {reply[:100]}", flush=True)
            self.wfile.write((reply + "\n").encode())
        print(f"[{who}] closed", flush=True)


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--follower", default=f"{L.FOLLOWER_ENDPOINT[0]}:{L.FOLLOWER_ENDPOINT[1]}",
                    help="where the motion packets go (default %(default)s)")
    ap.add_argument("--speed", type=float, default=60.0, help="arm speed in degrees per second (default 60)")
    ap.add_argument("--dry", action="store_true", help="do not send packets, only print")
    args = ap.parse_args()
    host, _, port = args.follower.partition(":")
    arm = Arm((host, int(port or 5007)), dry=args.dry, speed_dps=args.speed)
    missing = arm.missing_files()
    if missing:
        print("WARNING: missing motion files:", ", ".join(missing))
    with Server((args.host, args.port), Handler) as server:
        server.arm = arm
        print(f"X-O server on {args.host}:{args.port}  ->  Follower {host}:{port or 5007}"
              + ("  (DRY: nothing is sent)" if args.dry else ""), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("bye")


if __name__ == "__main__":
    main()
