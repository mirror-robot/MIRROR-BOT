"""Calibrate the camera to the arm WITHOUT measuring anything.

Stick a small bright sticker or tape (green by default, a colour that is nowhere else in the
picture) on the tip of the gripper. This script moves the tip to a grid of known places
(using the same inverse kinematics the pick-up uses), sees where the sticker lands in the
camera, and fits the pixel -> cm map from those pairs. Because the map is learned from where
the arm really goes, it also absorbs which way the base turns and any small angle error.

    python self_calibrate.py --port COM13 --camera 1 --check     find the sticker, move nothing
    python self_calibrate.py --port COM13 --camera 1             run it (hand on the power switch)

Colours: --color green | blue | pink | yellow. Press q in the window to abort.
Result: pick_calibration.json, used by pick_can.py.
"""
import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import pick_can as pc  # noqa: E402

COLORS = {          # HSV ranges (OpenCV: H 0-179)
    "green": [((40, 90, 70), (85, 255, 255))],
    "blue": [((95, 120, 70), (128, 255, 255))],
    "pink": [((140, 80, 90), (172, 255, 255))],
    "yellow": [((20, 110, 110), (35, 255, 255))],
}
HOVER_Z = 12.0                      # cm: the tip stays this high above the table during calibration
GRID_X = (-5.0, 0.0, 5.0)           # cm, picture-right is +x
GRID_Y = (11.0, 14.0, 17.0, 20.0)   # cm straight out from the base
MAX_STEP = 8.0                      # degrees per joint per move: small steps, always


def find_marker(frame, ranges, min_area=25):
    """(u, v, area) of the biggest blob of the marker colour, or None."""
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    mask = np.zeros(hsv.shape[:2], np.uint8)
    for low, high in ranges:
        mask |= cv2.inRange(hsv, np.array(low), np.array(high))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    found, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = max(found, key=cv2.contourArea, default=None)
    if best is None or cv2.contourArea(best) < min_area:
        return None
    m = cv2.moments(best)
    return m["m10"] / m["m00"], m["m01"] / m["m00"], cv2.contourArea(best)


def snake(points):
    """Order grid points so consecutive ones are close: row by row, alternating direction."""
    rows = {}
    for x, y in points:
        rows.setdefault(y, []).append(x)
    out = []
    for i, y in enumerate(sorted(rows)):
        xs = sorted(rows[y], reverse=(i % 2 == 1))
        out += [(x, y) for x in xs]
    return out


def small_steps(start, goal, limit=MAX_STEP):
    """Poses from start to goal, no joint moving more than `limit` degrees per step."""
    n = max(1, int(np.ceil(max(abs(g - s) for s, g in zip(start, goal)) / limit)))
    return [tuple(s + (g - s) * (i + 1) / n for s, g in zip(start, goal)) for i in range(n)]


def fit_report(pix, world):
    h, _ = cv2.findHomography(np.float32(pix), np.float32(world), 0)
    back = cv2.perspectiveTransform(np.float32([pix]), h)[0]
    err = np.hypot(*(back - np.float32(world)).T)
    return h, float(err.mean()), float(err.max())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True)
    ap.add_argument("--camera", type=int, default=1)
    ap.add_argument("--color", choices=sorted(COLORS),
                    help="find a sticker of this colour on the gripper tip. Without it, YOU click the tip")
    ap.add_argument("--check", action="store_true", help="only look for the sticker")
    args = ap.parse_args()
    ranges = COLORS[args.color] if args.color else None
    clicked = []

    camera = cv2.VideoCapture(args.camera)
    for _ in range(30):
        camera.read()
    window = "calibration: click the gripper tip"

    cv2.namedWindow(window)
    cv2.setMouseCallback(window, lambda e, x, y, *_: clicked.append((x, y))
                         if e == cv2.EVENT_LBUTTONDOWN else None)

    def look(label, boxes=()):
        """Where is the gripper tip? Sticker colour if given, otherwise wait for YOUR click.
        Returns ((u, v, area) or None, abort?). Press n to skip a point, q to abort."""
        for _ in range(4):
            camera.read()
        ok, frame = camera.read()
        view = frame.copy()
        for u, v in boxes:
            cv2.circle(view, (int(u), int(v)), 4, (0, 255, 255), -1)
        if ranges:
            seen = find_marker(frame, ranges)
            if seen:
                cv2.circle(view, (int(seen[0]), int(seen[1])), 10, (0, 0, 255), 2)
            cv2.putText(view, label, (10, 24), 0, 0.6, (0, 255, 255), 2)
            cv2.imshow(window, view)
            return seen, cv2.waitKey(30) & 0xFF == ord("q")
        clicked.clear()
        end = time.time() + 40
        while time.time() < end:
            shown = view.copy()
            cv2.putText(shown, label + "  CLICK THE GRIPPER TIP  (n skip, q quit)", (10, 24), 0,
                        0.6, (0, 255, 255), 2)
            cv2.imshow(window, shown)
            key = cv2.waitKey(30) & 0xFF
            if key == ord("q"):
                return None, True
            if key == ord("n"):
                return None, False
            if clicked:
                return (clicked[-1][0], clicked[-1][1], 0), False
        return None, False

    if ranges:
        seen, _ = look("looking for the sticker")
        if not seen:
            print(f"I can't see a {args.color} sticker. Put it on the gripper tip.")
            return 1
        print(f"sticker found at pixel ({seen[0]:.0f}, {seen[1]:.0f}), area {seen[2]:.0f}")
        if args.check:
            time.sleep(1.5)
            return 0

    arm = pc.Arm(args.port)
    pose = pc.HOME_POSE
    if not arm.run([("go to the L pose", pose)]):
        return 1
    pix, world, shown = [], [], []
    try:
        for x, y in snake([(x, y) for y in GRID_Y for x in GRID_X]):
            goal, why = None, ""
            for pitch in (75.0, 65.0, 55.0, 45.0):
                goal, why = pc.solve_ik(x, y, HOVER_Z, pitch)
                if goal is not None:
                    break
            if goal is None:
                print(f"skip ({x:+.0f}, {y:.0f}): {why}")
                continue
            goal = (*goal, pc.GRIP_OPEN)
            for step in small_steps(pose, goal):
                if not arm.send(step):
                    print("The arm stopped answering. Holding.")
                    return 1
                pose = step
            time.sleep(1.0)
            seen, abort = look(f"({x:+.0f}, {y:.0f}) cm", shown)
            if abort:
                print("aborted")
                break
            if seen is None:
                print(f"  ({x:+.0f}, {y:.0f}): sticker not seen, skipped")
                continue
            pix.append([seen[0], seen[1]])
            world.append([x, y])
            shown.append((seen[0], seen[1]))
            print(f"  ({x:+.0f}, {y:.0f}) cm -> pixel ({seen[0]:.0f}, {seen[1]:.0f})")
    finally:
        for step in small_steps(pose, pc.HOME_POSE):
            arm.send(step)
        arm.close()

    if len(pix) < 6:
        print(f"Only {len(pix)} good points: not enough to calibrate (need 6).")
        return 1
    _, mean_err, max_err = fit_report(pix, world)
    print(f"fit error: mean {mean_err:.2f} cm, worst {max_err:.2f} cm over {len(pix)} points")
    if mean_err > 1.0:
        print("NOT saved: error above 1 cm means the camera view and the arm's real movement do not "
              "agree (wrong clicks, or the arm's angle conventions differ from the model).")
        return 1
    table = pc.Table()
    table.set_points(pix, world, HOVER_Z)
    table.save()
    print("Saved pick_calibration.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
