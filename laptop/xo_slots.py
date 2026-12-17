"""Teach the arm the 9 tic-tac-toe squares by typing angles (hard-coded slots), then "go there".

Run:   python xo_slots.py --port COM13       (or double-click xo_slots.bat)
       python xo_slots.py --dry              (no arm, just try the commands)

Saves to xo_arm_calibration.json, the same file xo_robot.py plays from, so the game uses it as is.
Close the Arduino serial monitor first. The arm must have the 6-joint firmware (B S E WB WT G).

Board squares are numbered like the camera screen shows them:   1 2 3 / 4 5 6 / 7 8 9

Move the arm exactly like fold_tuner.py:
  60 225 320 90 90 60     set all six joints (B S E WB WT G)
  s 100   /   e -3        set or nudge one joint (b s e wb wt g)
  fold, l, pose, show     fold pose, L shape, ask the arm where it is, print the pose
Teach:
  slot 5       the gripper is over square 5, low enough to let a piece go: remember this pose
  go 5         move the arm to square 5 again (check it, then fix it and press slot 5 again)
  piece        the gripper is on an O piece: remember it (teach up to 5, in the order they are used)
  lift         the gripper is straight up above the spot you taught LAST: remember that lift
               (used above every square and piece, so the arm travels clear of the board)
  list         what is taught and what is missing
  clear 5      forget square 5   (clear pieces  /  clear lift)
  q            quit
Square poses are saved as 0..180 degree angles (the first five joints), as xo_robot.py expects.
"""
import argparse
import json
import sys

import fold_tuner as ft

TEACH_FILE = ft.HERE / "xo_arm_calibration.json"


def load():
    try:
        data = json.loads(TEACH_FILE.read_text())
    except Exception:
        data = {}
    data.setdefault("cells", {})
    data.setdefault("pickups", [])
    data.setdefault("lift", None)
    return data


def save(data):
    TEACH_FILE.write_text(json.dumps(data))


def show_list(data):
    cells = ", ".join(str(int(k) + 1) for k in sorted(data["cells"], key=int)) or "none"
    miss = [str(i + 1) for i in range(9) if str(i) not in data["cells"]]
    print(f"  squares taught: {cells}" + (f"   (missing: {' '.join(miss)})" if miss else "   (all 9)"))
    print(f"  pieces taught : {len(data['pickups'])}   lift: {'yes' if data['lift'] else 'NOT YET'}")
    ready = len(data["cells"]) == 9 and data["pickups"] and data["lift"]
    print("  ready to play!" if ready else "  not ready yet")


def square(word):
    n = int(word)
    if not 1 <= n <= 9:
        raise ValueError("square must be 1..9")
    return n - 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", help="serial port, e.g. COM13")
    ap.add_argument("--dry", action="store_true", help="do not talk to the arm")
    args = ap.parse_args()
    if not args.dry and not args.port:
        ap.error("give --port COM13 (or --dry to only try it)")

    link = ft.Link(None if args.dry else args.port)
    pose = list(ft.L_SHAPE)
    reply = link.ask("pose")
    if reply.startswith("POSE"):
        try:
            values = [float(v) for v in reply.split()[1:]]
            if len(values) == 6:
                pose = values
                print("arm is at:", " ".join(f"{n}={v:g}" for n, v in zip(ft.NAMES, pose)), "(carrying on from here)")
        except ValueError:
            pass
    elif link.ser is not None:
        print("the arm did not answer 'pose' (old firmware?), assuming the L shape")
    saved_fold = ft.load_saved()
    data = load()
    last = None                       # the pose taught last, for the lift
    print(__doc__)
    show_list(data)

    def move(new):
        nonlocal pose
        bad = [f"{n} must be {lo:g}..{hi:g}" for n, v, (lo, hi) in zip(ft.NAMES, new, ft.ranges()) if not lo <= v <= hi]
        if bad:
            print("  out of range:", ", ".join(bad))
            return
        if max(abs(a - b) for a, b in zip(new, pose)) > ft.BIG_JUMP:
            if input("  big jump (more than 40 degrees on a joint), hand on the power switch? y/n ").strip().lower() != "y":
                print("  cancelled")
                return
        link.send(new)
        pose = new

    def five(p):
        if any(not 0 <= v <= 180 for v in p[:5]):
            print("  note: a joint is outside 0..180, xo_robot.py cannot send that. Pose not saved.")
            return None
        return [round(float(v), 1) for v in p[:5]]

    try:
        while True:
            try:
                text = input("xo> ").strip()
            except EOFError:
                break
            if not text:
                continue
            word, *rest = text.lower().split()
            try:
                if word in ("q", "quit", "exit"):
                    break
                elif word == "list":
                    show_list(data)
                elif word == "pose":
                    print(" ", link.ask("pose") or "no answer")
                elif word == "show":
                    print("  current:", " ".join(f"{n}={v:g}" for n, v in zip(ft.NAMES, pose)))
                elif word == "slot":
                    p = five(pose)
                    if p:
                        data["cells"][str(square(rest[0]))] = p
                        last = p
                        save(data)
                        print(f"  square {rest[0]} saved: {p}")
                        show_list(data)
                elif word == "go":
                    cell = data["cells"].get(str(square(rest[0])))
                    if not cell:
                        print("  that square is not taught yet")
                    else:
                        move(list(cell) + [pose[5]])
                elif word == "piece":
                    p = five(pose)
                    if p and len(data["pickups"]) < 5:
                        data["pickups"].append(p)
                        last = p
                        save(data)
                        print(f"  piece {len(data['pickups'])} saved: {p}")
                    elif p:
                        print("  5 pieces already taught (clear pieces to start over)")
                elif word == "lift":
                    if last is None:
                        print("  teach a square or piece first, then lift the gripper straight up and type lift")
                    else:
                        data["lift"] = [round(pose[1] - last[1], 1), round(pose[2] - last[2], 1), round(pose[3] - last[3], 1)]
                        save(data)
                        print(f"  lift saved: {data['lift']}")
                        show_list(data)
                elif word == "clear":
                    what = rest[0] if rest else ""
                    if what == "pieces":
                        data["pickups"] = []
                    elif what == "lift":
                        data["lift"] = None
                    else:
                        data["cells"].pop(str(square(what)), None)
                    save(data)
                    show_list(data)
                elif word == "l":
                    move(list(ft.L_SHAPE))
                elif word == "fold":
                    move(list(saved_fold))
                elif word == "max":
                    idx = ft.joint_index(rest[0])
                    val = float(rest[1])
                    if not 90 <= val <= 300:
                        raise ValueError("servo max must be 90..300")
                    print(" ", link.ask(f"max {idx} {val:g}") or "(no answer)")
                    ft.SERVO_MAX[idx] = val
                else:
                    move(ft.parse(text, pose))
                    print("  servo angles: " + " ".join(f"{n}={v + o:g}" for n, v, o in zip(ft.NAMES, pose, ft.OFFSETS)))
            except (ValueError, IndexError) as err:
                print("  ?", err)
    finally:
        link.close()


if __name__ == "__main__":
    sys.exit(main())
