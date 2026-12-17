"""Type angles by hand to find poses of the follower arm (the fold, a grasp, ...).

Run:   python fold_tuner.py --port COM13       (or double-click fold_tuner.bat)
       python fold_tuner.py --dry              (no arm, just try the commands)

Close the Arduino serial monitor first, it holds the port.
The port is opened without resetting the ESP32, so the arm does not jump on start, and the
tool asks the arm where it is and carries on from that pose.

Joints, in servo-channel order (PCA9685 ch0..ch5):
  B  base   S  shoulder   E  elbow   WB  wrist bend   WT  wrist twist   G  gripper
Angles are the LOGICAL angles the firmware uses (the offsets are added by the firmware).
A joint's range is -offset .. servoMax-offset (servoMax is 180, the elbow is 250).

Commands (type, press Enter):
  60 225 320 90 90 60     set all six joints (B S E WB WT G)
  s 225                   set one joint: b, s, e, wb, wt or g   (w means wb)
  e -3   /   s +5         nudge one joint
  max e 250               let a servo turn up to 250 degrees (default 180) until the board reboots
  fold                    go to the pose saved last (starts as 60 225 320 90 90 60)
  l                       L shape (all 90, gripper 60)
  pose                    ask the arm where it is
  show                    print the current pose and the servo angles
  save                    remember the current pose, print the lines to paste into the code
  q                       quit
A jump of more than 40 degrees on one joint asks for confirmation first.
"""
import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAVE_FILE = HERE / "fold_pose.json"
NAMES = ["B", "S", "E", "WB", "WT", "G"]
DEFAULT_FOLD = [60, 225, 320, 90, 90, 60]
L_SHAPE = [90, 90, 90, 90, 90, 60]
BIG_JUMP = 40
# Firmware offsets (servo = angle + offset). Keep equal to OFFSET_* in follower_arm.ino.
OFFSETS = [60, -45, -70, -30, 0, 0]          # B S E WB WT G
SERVO_MAX = [180, 180, 250, 180, 180, 180]   # keep equal to JOINT_SERVO_MAX; raise live with "max"


def ranges():
    return [(-o, m - o) for o, m in zip(OFFSETS, SERVO_MAX)]


def fmt(values):
    return " ".join(f"{v:g}" for v in values)


class Link:
    def __init__(self, port):
        self.ser = None
        if port:
            import serial
            self.ser = serial.Serial()
            self.ser.port, self.ser.baudrate, self.ser.timeout = port, 115200, 0.2
            self.ser.dtr = False     # do not reset the board when opening the port
            self.ser.rts = False
            self.ser.open()
            time.sleep(0.3)

    def send(self, pose):
        text = "B:{} S:{} E:{} WB:{} WT:{} G:{}".format(*[f"{a:g}" for a in pose])
        print("  send:", text)
        if self.ser is None:
            return
        self.ser.reset_input_buffer()
        self.ser.write((text + "\n").encode())
        end = time.time() + 8
        while time.time() < end:
            line = self.ser.readline().decode("ascii", "replace").replace("\x00", "").strip()
            if line == "OK":
                print("  arm: OK (reached)")
                return
            if line == "ERR":
                print("  arm: ERR (rejected: out of range, or the board has old firmware)")
                return
        print("  arm: no reply (it may still be moving)")

    def ask(self, text, wait=1.5):
        """Send a typed command and return the first reply line that is not the idle counter."""
        if self.ser is None:
            return ""
        self.ser.reset_input_buffer()
        self.ser.write((text + "\n").encode())
        end = time.time() + wait
        while time.time() < end:
            line = self.ser.readline().decode("ascii", "replace").replace("\x00", "").strip()
            if line and not line.startswith("frames ok"):
                return line
        return ""

    def close(self):
        if self.ser:
            self.ser.close()


def load_saved():
    try:
        saved = [float(v) for v in json.loads(SAVE_FILE.read_text())["fold"]]
        if len(saved) == 6:
            return saved
    except Exception:
        pass
    return list(DEFAULT_FOLD)


def joint_index(word):
    word = word.lower()
    if word == "w":
        word = "wb"
    for i, name in enumerate(NAMES):
        if word == name.lower():
            return i
    raise ValueError(f"unknown joint '{word}': use b s e wb wt g")


def parse(text, pose):
    """Return a new pose list, or raise ValueError with a message."""
    parts = text.replace(",", " ").split()
    if len(parts) == 6:
        return [float(p) for p in parts]
    if len(parts) == 5:                      # old order B S E W G: WT stays where it is
        b, s, e, wb, g = [float(p) for p in parts]
        return [b, s, e, wb, pose[4], g]
    if len(parts) == 2:
        index = joint_index(parts[0])
        value = parts[1]
        new = list(pose)
        new[index] = pose[index] + float(value) if value[0] in "+-" else float(value)
        return new
    raise ValueError("type 6 numbers (B S E WB WT G), or one joint like 's 225' or 'e -3'")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", help="serial port, e.g. COM13")
    ap.add_argument("--dry", action="store_true", help="do not talk to the arm")
    args = ap.parse_args()
    if not args.dry and not args.port:
        ap.error("give --port COM13 (or --dry to only try it)")

    link = Link(None if args.dry else args.port)
    pose = list(L_SHAPE)            # used only when the arm cannot tell us where it is
    reply = link.ask("pose")
    if reply.startswith("POSE"):
        try:
            values = [float(v) for v in reply.split()[1:]]
            if len(values) == 6:
                pose = values
                print("arm is at:", " ".join(f"{n}={v:g}" for n, v in zip(NAMES, pose)), "(carrying on from here)")
        except ValueError:
            pass
    elif link.ser is not None:
        print("the arm did not answer 'pose' (old firmware?), assuming the L shape")
    saved = load_saved()
    print(__doc__)
    print(f"saved fold pose: {fmt(saved)}")
    try:
        while True:
            try:
                text = input("angles> ").strip()
            except EOFError:
                break
            if not text:
                continue
            word = text.lower()
            if word in ("q", "quit", "exit"):
                break
            if word == "pose":
                print(" ", link.ask("pose") or "no answer")
                continue
            if word == "show":
                print("  current:", " ".join(f"{n}={v:g}" for n, v in zip(NAMES, pose)))
                print("  servo  :", " ".join(f"{n}={v + o:g}" for n, v, o in zip(NAMES, pose, OFFSETS)))
                continue
            if word.startswith("max "):
                try:
                    _, jn, val = word.split()
                    idx = joint_index(jn)
                    val = float(val)
                    if not 90 <= val <= 300:
                        raise ValueError("servo max must be 90..300")
                except ValueError as err:
                    print("  ? use: max e 250   (joint b s e wb wt g, 90..300 degrees)", err)
                    continue
                reply = link.ask(f"max {idx} {val:g}")
                SERVO_MAX[idx] = val
                print(" ", reply or "(no answer, range changed in the tool only)")
                continue
            if word == "save":
                saved = list(pose)
                SAVE_FILE.write_text(json.dumps({"fold": saved}))
                values = ", ".join(f"{v:g}" for v in saved)
                print(f"  saved to {SAVE_FILE.name}. Paste these:")
                print(f"    follower_arm.ino : const float FOLDED_POSE[NUM_JOINTS] = {{{values}}};")
                print(f"                       #define REST {{{values}}}")
                continue
            try:
                if word == "l":
                    new = list(L_SHAPE)
                elif word == "fold":
                    new = list(saved)
                else:
                    new = parse(text, pose)
            except ValueError as err:
                print("  ?", err)
                continue
            bad = [f"{n} must be {lo:g}..{hi:g}" for n, v, (lo, hi) in zip(NAMES, new, ranges()) if not lo <= v <= hi]
            if bad:
                print("  out of range:", ", ".join(bad), "(raise a servo's limit with: max e 250)")
                continue
            if max(abs(a - b) for a, b in zip(new, pose)) > BIG_JUMP:
                if input("  big jump (more than 40 degrees on a joint), hand on the power switch? y/n ").strip().lower() != "y":
                    print("  cancelled")
                    continue
            link.send(new)
            pose = new
            print("  servo angles: " + " ".join(f"{n}={v + o:g}" for n, v, o in zip(NAMES, new, OFFSETS)))
    finally:
        link.close()


if __name__ == "__main__":
    sys.exit(main())
