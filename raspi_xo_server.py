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
    GESTURE <name>            -> wave nod shake bow shrug excited fistbump straight (straight needs POSE SAVE straight first)
    POSE SAVE <name>          -> remember where the arm is now (used by GESTURE straight)
    SQ <0-8>                  -> move over arm square 0-8 (0 = cell 11 ... 8 = cell 33)
    PLAY <0-8>                -> pick a piece, carry it to the square, release, wait at MID
    SEQ <pose> <pose> ...     -> chain of poses: xo_home xo_pick xo_square_4 ...
    AI <9 chars>              -> OK <cell 0-8> : the model's O move for a board (X, O or '.' / space)
    PLAYAI <9 chars>          -> compute the O move, then PLAY it (board cell -> arm square mapping applied)
    MODE                      -> OK <current mode>
    MODE MANUAL               -> stop whatever runs (a Learn is saved); laptop commands move the arm
    MODE MIRROR               -> the Follower copies the Leader live (UDP 5005), one mode at a time
    MODE LEARN <name>         -> mirror and record; MODE MANUAL saves motions/<name>.json
    MODE REPEAT <name>        -> replay motions/<name>.json, then back to manual
    MODE LIVE                 -> the laptop streams targets (hand / arm tracking); only this laptop-side
                                 TARGET command moves the arm, clamped and speed-limited here
    TARGET b s e wp wr g      -> (LIVE only) degrees from the XO home pose for base, shoulder, elbow, wrist
                                 pitch, wrist roll (limited to +-35/30/30/30/60) and gripper 0 (open) .. 1 (closed)
    MOTIONS                   -> OK <names of the motions in motions/>
    ACC                       -> OK <json>: the second ESP (accessory): mode, connected ESPs (needs --accessory-port)
    ACC 1 | ACC 2             -> send that mode to the second ESP
    STOP                      -> abort the movement and stop every mode
    QUIT                      -> close this connection

Moves are smooth: the Pi sends a packet every 20 ms from the current pose to the target.
"""
import argparse
import json
import math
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
DANCE_SPEED_DPS = 170.0              # the dance is quick
GESTURE_SPEED_DPS = 150.0
GESTURE_SCALE = 2.2                  # how big the gestures are (1.0 = the first, tiny version); lower it if a joint hits its end
STRAIGHT_NAME = "pose_straight"
JOINT_INDEX = {"base": 0, "shoulder": 1, "elbow": 2, "wrist": 3, "roll": 4, "grip": 5}
STEP_S = 0.02                       # one packet every 20 ms while moving
GRIP_CLOSED_US = 1359               # gripper pulse when holding a piece (X-O calibration)
HOME_NAME, PICK_NAME, MID_NAME = "xo_home", "xo_pick", "xo_mid"
# LIVE mode (hand / arm tracking from the laptop): TARGET gives offsets from the XO home pose.
LIVE_LIMIT_DEG = (45.0, 40.0, 40.0, 40.0, 70.0)      # base, shoulder, elbow, wrist pitch, wrist roll: max offset
# Mirror/learn only: joints whose Leader direction is reversed (base, shoulder, ELBOW=forearm, wrist pitch, roll, grip).
# Done here, not in the Follower, so XO, manual poses, live follow and saved motions keep working unchanged.
MIRROR_FLIP = (False, False, True, False, False, False)
LIVE_GRIP_OPEN_US = 983                               # gripper fraction 0 = this (open wide) ...
LIVE_STALE_S = 0.5                                    # no TARGET for this long: stop sending, the Follower holds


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
        try:        # the Follower only accepts packets FROM <prefix>.11, so send from that address, not the DHCP one
            self.sock.bind((L.PI_ADDRESS, 0))
        except OSError:
            pass    # not on this computer (laptop dry runs, tests): use whatever address the system picks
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

    def goto(self, target, label, speed=None):
        """Glide from the current pose to `target`; returns False if STOP aborted it."""
        start = list(self.deltas)
        speed = speed or self.speed
        biggest = max(abs(t - s) for t, s in zip(target, start)) / 100.0       # degrees
        steps = max(1, int(max(0.15 if speed > self.speed else 0.3, biggest / speed) / STEP_S))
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
                for label, deltas, pause, *speed in plan:                     # optional 4th item: degrees per second
                    if not self.goto(deltas, label, speed[0] if speed else None):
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
                plan.append(("dance", list(L.pulse_targets_to_deltas(pulses)), 0.0, DANCE_SPEED_DPS))
        plan.append((HOME_NAME, self.target(HOME_NAME), 0.0, DANCE_SPEED_DPS))
        return plan

    # -- gestures: small moves around the XO home pose; all are symmetric swings that end back at home
    def gesture_plan(self, name):
        if name == "straight":
            path = L.motion_path(STRAIGHT_NAME, self.motions_dir)
            if not path.exists():
                raise ValueError("no 'straight' pose saved yet: move the arm straight (MODE MIRROR with the Leader), "
                                 "then send POSE SAVE straight")
            samples = L.load_motion(path)
            return [("straight", list(samples[0]["deltas"]), 0.0)]
        home = self.pulses(HOME_NAME)

        def pose(**offset):
            pulses = list(home)
            for joint, value in offset.items():
                pulses[JOINT_INDEX[joint]] += value if joint == "grip" else round(value * GESTURE_SCALE)
            pulses = [max(600, min(2400, v)) for v in pulses]
            return list(L.pulse_targets_to_deltas(pulses))

        def swings(joint, amount, times, pause=0.05, extra=None):
            plan = []
            for _ in range(times):
                for side in (1, -1):
                    plan.append((name, pose(**{joint: side * amount}, **(extra or {})), pause, GESTURE_SPEED_DPS))
            return plan

        back = (HOME_NAME, self.target(HOME_NAME), 0.0, GESTURE_SPEED_DPS)
        if name == "wave":                                    # hello: twist the wrist like waving, gripper open
            return swings("roll", 450, 3, extra={"grip": -300}) + [back]
        if name == "nod":                                     # yes
            return swings("wrist", 220, 3, pause=0.1) + [back]
        if name == "shake":                                   # no
            return swings("base", 260, 3, pause=0.05) + [back]
        if name == "bow":                                     # slow bow, hold, return
            return [("bow", pose(elbow=220, wrist=300), 1.0, 40.0), (HOME_NAME, self.target(HOME_NAME), 0.0, 40.0)]
        if name == "shrug":                                   # dunno
            return [("shrug", pose(shoulder=170, roll=200), 0.5, GESTURE_SPEED_DPS), back]
        if name == "excited":                                 # base and wrist wiggle, gripper flaps
            return swings("base", 200, 4, pause=0.0, extra={"grip": -300}) + [back]
        if name == "fistbump":                                # close the gripper into a fist, push out, hold, back
            fist = GRIP_CLOSED_US - home[5]
            return [("fistbump", pose(shoulder=170, grip=fist), 0.3, GESTURE_SPEED_DPS),
                    ("fistbump", pose(shoulder=170, elbow=-230, grip=fist), 0.6, 260.0),       # the bump itself
                    ("fistbump", pose(shoulder=170, grip=fist), 0.2, 120.0),
                    (HOME_NAME, self.target(HOME_NAME), 0.0, GESTURE_SPEED_DPS)]
        raise ValueError("gestures: wave nod shake bow shrug excited fistbump straight")

    def save_pose(self, name):
        """Remember where the arm is now as motions/pose_<name>.json (a one-sample motion)."""
        L.save_motion(L.motion_path("pose_" + name, self.motions_dir), [{"t_ms": 0, "deltas": list(self.deltas)}])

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


# ----------------------------------------------------------------------------- modes
MOVING = {"HOME", "PICK", "MID", "SQ", "PLAY", "SEQ", "DANCE", "PLAYAI", "GESTURE"}
SILENCE_S = 2.0                      # like the Follower: after this long a restarted sender is accepted


class Modes:
    """One mode at a time. 'manual': commands from the laptop move the arm. 'mirror', 'learn' and
    'repeat' run in a thread here and use the arm's single packet counter, so the Follower never
    sees two senders. Starting a mode stops the previous one first."""

    def __init__(self, arm, leader_port=5005, leader_ip=L.LEADER_ENDPOINT[0]):
        self.arm, self.leader_port, self.leader_ip = arm, leader_port, leader_ip
        self.mode, self.name, self.info = "manual", "", {}
        self.guard = threading.Lock()
        self.stop_flag = threading.Event()
        self.thread = None
        self.leader_packets, self.leader_last = 0, 0.0
        self.live_target, self.live_time = None, 0.0
        self.live_lock = threading.Lock()

    def motion_names(self):
        return sorted(p.stem for p in self.arm.motions_dir.glob("*.json"))

    def status(self):
        age = round(time.monotonic() - self.leader_last, 1) if self.leader_last else None
        return {"mode": self.mode, "name": self.name, "info": dict(self.info),
                "leader_packets": self.leader_packets, "leader_age_s": age}

    def _stop_current(self):
        self.stop_flag.set()
        self.arm.abort.set()
        with self.arm.lock:               # waits for a running move to end
            pass
        if self.thread:
            self.thread.join(timeout=10)
        self.thread = None
        self.mode, self.name = "manual", ""
        self.arm.abort.clear()

    def set(self, mode, name=""):
        """Switch mode. Returns a short message, raises ValueError/OSError with the reason."""
        with self.guard:
            self._stop_current()
            saved = self.info.get("saved")
            self.info = {"saved": saved} if saved else {}
            if mode == "manual":
                return "manual" + (f" (saved {saved} samples)" if saved else "")
            self.info = {}
            if mode in ("learn", "repeat"):
                L.motion_path(name, self.arm.motions_dir)               # validates the name
                if name.startswith("xo_") and mode == "learn":
                    raise ValueError("names starting with xo_ are the X-O calibration, pick another name")
            self.stop_flag = threading.Event()
            if mode == "repeat":
                samples = L.load_motion(L.motion_path(name, self.arm.motions_dir))
                target = lambda: self._repeat(samples)                  # noqa: E731
            elif mode == "live":
                self.live_target, self.live_time = None, 0.0
                target = self._live                                     # noqa: E731
            elif mode in ("mirror", "learn"):
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    sock.bind(("0.0.0.0", self.leader_port))
                except OSError:
                    sock.close()
                    raise OSError(f"UDP {self.leader_port} is busy: is leader_udp_test.py still running on the Pi?")
                sock.settimeout(0.2)
                record = [] if mode == "learn" else None
                target = lambda: self._mirror(sock, record, name)       # noqa: E731
            else:
                raise ValueError("mode must be MANUAL, MIRROR, LEARN <name>, REPEAT <name> or LIVE")
            self.mode, self.name = mode, name
            self.thread = threading.Thread(target=target, daemon=True)
            self.thread.start()
            return mode + (f" {name}" if name else "")

    # -- LIVE: targets streamed by the laptop's tracker
    def live_command(self, args):
        """TARGET b s e wp wr g -> remember the clamped target (deltas). Raises ValueError on bad input."""
        if self.mode != "live":
            raise ValueError(f"mode is {self.mode}: send MODE LIVE first")
        if len(args) != 6:
            raise ValueError("TARGET needs 6 numbers: base shoulder elbow wrist_pitch wrist_roll gripper(0-1)")
        values = [float(a) for a in args]
        if not all(math.isfinite(v) for v in values):
            raise ValueError("TARGET values must be finite numbers")
        home = self.arm.target(HOME_NAME)
        target = list(home)
        for j in range(5):
            limit = LIVE_LIMIT_DEG[j]
            target[j] = home[j] + round(max(-limit, min(limit, values[j])) * 100)
        fraction = max(0.0, min(1.0, values[5]))
        pulses = self.arm.pulses(HOME_NAME)
        pulses[5] = round(LIVE_GRIP_OPEN_US + fraction * (GRIP_CLOSED_US - LIVE_GRIP_OPEN_US))
        target[5] = L.pulse_targets_to_deltas(pulses)[5]
        with self.live_lock:
            self.live_target, self.live_time = target, time.monotonic()
        return target

    def _live(self):
        tick = STEP_S
        while not self.stop_flag.wait(tick):
            with self.live_lock:
                target, stamp = self.live_target, self.live_time
            if target is None or time.monotonic() - stamp > LIVE_STALE_S:
                continue                                                  # nothing fresh: send nothing, the arm holds
            step = max(1, round(self.arm.speed * 100 * tick))               # centidegrees per tick, per joint
            now = [c + max(-step, min(step, t - c)) for c, t in zip(self.arm.deltas, target)]
            self.arm.deltas = now
            self.arm.pose = "live"
            self.arm._send(now)

    def _mirror(self, sock, record, name):
        last, last_t, started = None, 0.0, None
        try:
            while not self.stop_flag.is_set():
                try:
                    data, addr = sock.recvfrom(256)
                except socket.timeout:
                    continue
                if self.leader_ip and addr[0] != self.leader_ip:
                    continue
                packet = L.decode_motion_packet(data)
                if packet is None:
                    continue
                deltas = [-d if f else d for d, f in zip(packet.deltas, MIRROR_FLIP)]
                now = time.monotonic()
                fresh = last is None or now - last_t > SILENCE_S
                if not fresh and not 0 < ((packet.sequence - last) & 0xFFFF) < 0x8000:
                    continue                                              # a late or repeated packet
                last, last_t = packet.sequence, now
                self.leader_packets += 1
                self.leader_last = now
                if fresh:                                                 # glide to the Leader, no jump
                    if not self.arm.goto(list(deltas), "leader"):
                        break
                    sock.settimeout(0)
                    try:
                        while True:
                            sock.recvfrom(256)                            # drop what piled up meanwhile
                    except (BlockingIOError, socket.timeout):
                        pass
                    sock.settimeout(0.2)
                else:
                    self.arm.deltas = list(deltas)
                    self.arm.pose = "leader"
                    self.arm._send(deltas)
                if record is not None:
                    started = started or now
                    record.append({"t_ms": round((now - started) * 1000), "deltas": list(deltas)})
                    self.info["samples"] = len(record)
        finally:
            sock.close()
            if record:
                L.save_motion(L.motion_path(name, self.arm.motions_dir), record)
                self.info["saved"] = len(record)

    def _repeat(self, samples):
        try:
            with self.arm.lock:
                self.arm.abort.clear()
                if not self.arm.goto(list(samples[0]["deltas"]), "start of " + self.name):
                    return
                began = time.monotonic()
                for index, sample in enumerate(samples):
                    wait = began + int(sample["t_ms"]) / 1000 - time.monotonic()
                    if wait > 0 and self.stop_flag.wait(wait):
                        return
                    if self.stop_flag.is_set() or self.arm.abort.is_set():
                        return
                    self.arm.deltas = list(sample["deltas"])
                    self.arm._send(sample["deltas"])
                    self.info["sample"] = f"{index + 1}/{len(samples)}"
                self.arm.pose = self.name
        finally:
            if not self.stop_flag.is_set():
                self.mode, self.name = "manual", ""                       # finished by itself


# ----------------------------------------------------------------------------- the server
def handle_line(arm, line, modes=None, hooks=None):
    """One command line -> one reply line."""
    parts = line.strip().split()
    if not parts:
        return "ERR empty command"
    cmd, args = parts[0].upper(), parts[1:]
    try:
        if cmd == "PING":
            return "OK PONG"
        if modes and cmd in MOVING and modes.mode != "manual":
            return f"ERR mode is {modes.mode}: send MODE MANUAL first"
        if cmd == "STATUS":
            data = arm.status()
            if modes:
                data.update(modes.status())
                data["motions"] = modes.motion_names()
            return "OK " + json.dumps(data)
        if hooks and cmd in hooks:                       # extra commands, e.g. ACC for the second ESP
            return hooks[cmd](args)
        if cmd == "TARGET":
            if not modes:
                return "ERR modes are not enabled"
            modes.live_command(args)
            return "OK"
        if cmd == "MOTIONS":
            return "OK " + " ".join(modes.motion_names() if modes else [])
        if cmd == "MODE":
            if not modes:
                return "ERR modes are not enabled"
            if not args:
                return "OK " + modes.mode
            return "OK " + modes.set(args[0].lower(), args[1] if len(args) > 1 else "")
        if cmd == "STOP":
            arm.abort.set()
            if modes:
                modes.set("manual")
            return "OK STOPPED"
        if cmd in ("HOME", "PICK", "MID"):
            name = {"HOME": HOME_NAME, "PICK": PICK_NAME, "MID": MID_NAME}[cmd]
            ok = arm.run([(name, arm.target(name), 0.0)])
            return f"OK {name}" if ok else "ERR stopped"
        if cmd == "DANCE":
            return "OK DANCE done" if arm.run(arm.dance_plan()) else "ERR stopped"
        if cmd == "GESTURE":
            if not args:
                return "ERR GESTURE needs a name: wave nod shake bow shrug excited fistbump straight"
            try:
                plan = arm.gesture_plan(args[0].lower())
            except ValueError as error:
                return f"ERR {error}"
            return f"OK {args[0].lower()} done" if arm.run(plan) else "ERR stopped"
        if cmd == "POSE":
            if len(args) == 2 and args[0].upper() == "SAVE":
                try:
                    arm.save_pose(args[1].lower())
                except ValueError as error:
                    return f"ERR {error}"
                return f"OK pose {args[1].lower()} saved"
            return "ERR usage: POSE SAVE <name>"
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
        return f"ERR {error}"


def accessory_hook(accessory):
    """The ACC command for handle_line: `ACC` = status, `ACC 1|2` = send that mode,
    `ACC SET <motor0|-> <motor1|->` = move the two servos to angles 0-180 ("-" keeps one where it is)."""
    def hook(args):
        if not args:
            return "OK " + json.dumps(accessory.status())
        if args[0].upper() == "SET":
            if len(args) != 3:
                return "ERR usage: ACC SET <motor0 0-180 or -> <motor1 0-180 or ->"
            try:
                sent = accessory.set_angles(*(None if a == "-" else a for a in args[1:3]))
            except ValueError as error:
                return f"ERR {error}"
            return f"OK ACC SET {args[1]} {args[2]} sent to {sent} ESP(s)" + ("" if sent else " (none connected yet; it will get it on connect)")
        sent = accessory.set_mode(args[0])
        return f"OK ACC {int(args[0])} sent to {sent} ESP(s)" + ("" if sent else " (none connected yet; it will get it on connect)")
    return hook


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        who = self.client_address[0]
        print(f"[{who}] connected", flush=True)
        for raw in self.rfile:
            line = raw.decode("utf-8", "replace").strip()
            if line.upper() == "QUIT":
                break
            reply = handle_line(self.server.arm, line, getattr(self.server, "modes", None),
                                 getattr(self.server, "hooks", None))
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
    ap.add_argument("--accessory-port", type=int, default=0,
                    help="TCP port for the second ESP (accessory); 0 = off. 5005 is what its sketch uses")
    ap.add_argument("--leader-port", type=int, default=L.PI_LISTEN_ENDPOINT[1], help="UDP port the Leader sends to")
    args = ap.parse_args()
    host, _, port = args.follower.partition(":")
    arm = Arm((host, int(port or 5007)), dry=args.dry, speed_dps=args.speed)
    missing = arm.missing_files()
    if missing:
        print("WARNING: missing motion files:", ", ".join(missing))
    with Server((args.host, args.port), Handler) as server:
        server.arm = arm
        server.modes = Modes(arm, leader_port=args.leader_port)
        if args.accessory_port:
            import raspi_accessory
            accessory = raspi_accessory.AccessoryServer(port=args.accessory_port).start()
            server.hooks = {"ACC": accessory_hook(accessory)}
            print(f"Accessory ESP server on TCP {args.accessory_port}", flush=True)
        print(f"X-O server on {args.host}:{args.port}  ->  Follower {host}:{port or 5007}"
              + ("  (DRY: nothing is sent)" if args.dry else ""), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("bye")


if __name__ == "__main__":
    main()
