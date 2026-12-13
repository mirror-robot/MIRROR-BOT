"""Pick up a red object (the red can): the overhead webcam finds it, a table calibration turns
the pixel into centimetres on the table (that is the DEPTH), inverse kinematics turns the
centimetres into joint angles, and the follower ESP32 moves there.

    python pick_can.py --port COM13 --camera 1 --dry     plan only, the arm never moves
    python pick_can.py --port COM13 --camera 1           real moves (asks before each pick)

Keys (click the window first):
    p   plan a pick of the red object, then  y = run it   n = cancel
    t   TIP TEST: move the gripper to hover above the object, nothing is grabbed.
        Check that the gripper really is above the object. If not, the calibration is off.
    h   home (the L shape)      c   calibrate the table      q   quit

Table frame, in centimetres, measured on the table:
    origin = straight below the base's turning axis,  +y = straight ahead of the arm,
    +x = to the arm's right when it looks along +y.
Angles are the LOGICAL angles: 90 on every joint is the L shape; the ESP32 adds your offsets.
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).parent
CAL_FILE = HERE / "pick_calibration.json"

# --- arm (cm) ---
L1 = 13.5                    # shoulder -> elbow
L2 = 8.5                     # elbow -> wrist
WRIST_TO_TIP_CM = 12.0       # wrist -> gripper tip
BASE_HEIGHT_CM = 9.75        # shoulder height above the table

CAM_HEIGHT_CM = 53.5         # camera above the table (rough measure, used to correct tall objects)
GRIP_OPEN, GRIP_CLOSE = 120.0, 45.0
SERVO_OFFSETS = (60.0, -45.0, -70.0, -30.0)   # firmware OFFSET_BASE/SHOULDER/ELBOW/WRIST_P
HOME_POSE = (90.0, 90.0, 90.0, 90.0, GRIP_OPEN)
DROP_POSE = (45.0, 85.0, 95.0, 90.0, GRIP_OPEN)

# Table calibration: 4 pixels and the same 4 places in cm (order: top-left, top-right,
# bottom-left, bottom-right of the picture). Redo with key c if the camera or arm moved.
PIXEL_PTS = [[270, 193], [446, 193], [268, 304], [450, 315]]
WORLD_PTS = [[-10.0, 12.0], [10.0, 12.0], [-10.0, 25.0], [10.0, 25.0]]


class Table:
    """Pixel <-> table position (cm), with the camera's height correction for tall objects."""

    def __init__(self):
        pixels, world, plane = PIXEL_PTS, WORLD_PTS, 0.0
        if CAL_FILE.exists():
            data = json.loads(CAL_FILE.read_text())
            pixels, world, plane = data["pixels"], data["world"], data.get("plane_z", 0.0)
        self.set_points(pixels, world, plane)

    def set_points(self, pixels, world, plane_z=0.0):
        """Fit pixel -> cm from 4 or more pairs. plane_z = height above the table the points
        were measured at (0 for marks on the table, the hover height for self-calibration)."""
        self.pixels, self.world, self.plane_z = pixels, world, plane_z
        if len(pixels) == 4:
            self.h = cv2.getPerspectiveTransform(np.float32(pixels), np.float32(world))
        else:
            self.h, _ = cv2.findHomography(np.float32(pixels), np.float32(world), 0)
        self.inv = np.linalg.inv(self.h)

    def save(self):
        CAL_FILE.write_text(json.dumps({"pixels": self.pixels, "world": self.world,
                                        "plane_z": self.plane_z}))

    def to_world(self, u, v):
        x, y = cv2.perspectiveTransform(np.float32([[[u, v]]]), self.h)[0][0]
        return float(x), float(y)

    def to_pixel(self, x, y):
        u, v = cv2.perspectiveTransform(np.float32([[[x, y]]]), self.inv)[0][0]
        return float(u), float(v)

    def ground_position(self, u, v, top_cm, centre=(320, 240)):
        """Where an object whose TOP is top_cm above the table really stands. The calibration is
        for the table surface; the top of a tall object looks pushed away from the point under
        the camera, so pull it back toward that point by (H - h) / H."""
        nx, ny = self.to_world(*centre)
        x, y = self.to_world(u, v)
        k = (CAM_HEIGHT_CM - top_cm) / (CAM_HEIGHT_CM - self.plane_z)
        return nx + (x - nx) * k, ny + (y - ny) * k


def find_red(frame, board_mask=None, min_area=300, max_area=9000):
    """Biggest red blob between min_area and max_area pixels (the big red board is skipped)."""
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    mask = cv2.bitwise_or(cv2.inRange(hsv, (0, 100, 70), (12, 255, 255)),
                          cv2.inRange(hsv, (168, 100, 70), (179, 255, 255)))
    kernel = np.ones((5, 5), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_DILATE, kernel)
    found, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = None
    for contour in found:
        area = cv2.contourArea(contour)
        if not min_area <= area <= max_area:
            continue
        m = cv2.moments(contour)
        if m["m00"] == 0:
            continue
        if best is None or area > best[3]:
            best = (m["m10"] / m["m00"], m["m01"] / m["m00"], cv2.boundingRect(contour), area)
    return best


def solve_ik(tip_x, tip_y, tip_z, pitch_down_deg=80.0, base_sign=1.0, base_trim=0.0):
    """Gripper tip (cm) -> ((base, shoulder, elbow, wrist), "OK") or (None, reason)."""
    base_deg = 90.0 + base_sign * math.degrees(math.atan2(tip_x, tip_y)) + base_trim
    tip_r = math.hypot(tip_x, tip_y)
    if tip_r < 1e-6:
        return None, "tip is right above the base"
    pitch = math.radians(pitch_down_deg)
    wrist_r = tip_r - WRIST_TO_TIP_CM * math.cos(pitch)
    wrist_z = tip_z + WRIST_TO_TIP_CM * math.sin(pitch)
    if wrist_r < 0.0:
        return None, f"wrist_r {wrist_r:.1f} cm < 0: too close to the base"
    dz = wrist_z - BASE_HEIGHT_CM
    dist = math.hypot(wrist_r, dz)
    max_reach, min_reach = (L1 + L2) * 0.98, abs(L1 - L2) * 1.05
    if not min_reach <= dist <= max_reach:
        return None, f"out of reach: {dist:.1f} cm, arm covers {min_reach:.1f}-{max_reach:.1f} cm"
    cos_e = max(-1.0, min(1.0, (L1 ** 2 + L2 ** 2 - dist ** 2) / (2 * L1 * L2)))
    elbow_internal = math.acos(cos_e)
    cos_a = max(-1.0, min(1.0, (L1 ** 2 + dist ** 2 - L2 ** 2) / (2 * L1 * dist)))
    shoulder = math.degrees(math.atan2(dz, wrist_r) + math.acos(cos_a))
    # Measured on the real arm (side view): forearm direction f = shoulder - elbow_cmd (deg above
    # horizontal; 90/90 = L shape), gripper direction = f + (wrist - 90); bigger wrist = gripper UP.
    elbow = 180.0 - math.degrees(elbow_internal)
    wrist = 90.0 - pitch_down_deg - shoulder + elbow
    angles = (base_deg, shoulder, elbow, wrist)
    if not all(0.0 <= a <= 180.0 for a in angles):
        return None, "angles outside 0-180: " + " ".join(f"{a:.0f}" for a in angles)
    # the servos get angle + offset (firmware JOINT_OFFSETS) and must stay inside 0-180
    if not all(0.0 <= a + o <= 180.0 for a, o in zip(angles, SERVO_OFFSETS)):
        return None, "servo limit: " + " ".join(f"{a + o:.0f}" for a, o in zip(angles, SERVO_OFFSETS))
    return angles, "OK"


def forward(shoulder, elbow):
    """Wrist (radius, height) in cm for given shoulder and elbow angles (used to self-check)."""
    s, f = math.radians(shoulder), math.radians(shoulder - elbow)
    return (L1 * math.cos(s) + L2 * math.cos(f), BASE_HEIGHT_CM + L1 * math.sin(s) + L2 * math.sin(f))


def plan_pick(x, y, object_height, base_sign=1.0, base_trim=0.0):
    """List of (name, pose) for: hover, go down, close, lift, drop, release, home. Or error text."""
    grasp_z = object_height * 0.75      # grab the upper part: the shoulder servo cannot lean lower
    hover, why_h = None, ""
    for clearance in (2.0, 1.0):      # as high above the object as the arm can reach,
        for pitch in (75.0, 65.0, 55.0):         # with the gripper as upright as it can be
            hover, why_h = solve_ik(x, y, object_height + clearance, pitch, base_sign, base_trim)
            if hover is not None:
                break
        if hover is not None:
            break
    pick, why_p = None, ""
    for pitch in (85.0, 75.0, 65.0, 55.0, 45.0):     # as upright as the wrist servo allows
        pick, why_p = solve_ik(x, y, grasp_z, pitch, base_sign, base_trim)
        if pick is not None:
            break
    if hover is None or pick is None:
        return None, f"hover: {why_h} | pick: {why_p}"
    return [("hover", (*hover, GRIP_OPEN)), ("down", (*pick, GRIP_OPEN)),
            ("grip", (*pick, GRIP_CLOSE)), ("lift", (*hover, GRIP_CLOSE)),
            ("drop spot", DROP_POSE), ("release", (*DROP_POSE[:4], GRIP_OPEN)),
            ("home", HOME_POSE)], "OK"


class Arm:
    def __init__(self, port):
        self.ser = None
        if port:
            import serial
            self.ser = serial.Serial()
            self.ser.port, self.ser.baudrate, self.ser.timeout = port, 115200, 0.2
            self.ser.dtr = False      # do not reset the board when opening
            self.ser.rts = False
            self.ser.open()
            time.sleep(0.3)

    def send(self, pose, timeout=9.0):
        """Send B:S:E:W:G and wait for the ESP32's OK. True if it arrived."""
        b, s, e, w, g = pose
        text = f"B:{b:.1f} S:{s:.1f} E:{e:.1f} W:{w:.1f} G:{g:.1f}"
        print("  send:", text)
        if self.ser is None:
            return True
        self.ser.reset_input_buffer()
        self.ser.write((text + "\n").encode())
        end = time.time() + timeout
        while time.time() < end:
            line = self.ser.readline().decode("ascii", "replace").replace("\x00", "").strip()
            if line == "OK":
                return True
            if line == "ERR":
                print("  ESP32 refused the pose")
                return False
        print("  no OK from the ESP32")
        return False

    def run(self, steps):
        for name, pose in steps:
            print(f"- {name}")
            if not self.send(pose):
                print("STOPPED. The arm is holding where it is.")
                return False
            time.sleep(0.3)
        return True

    def close(self):
        if self.ser:
            self.ser.write(b"stop\n")
            self.ser.close()


def calibrate(table, camera, window, marks=None):
    """Click 4 marks (top-left, top-right, bottom-left, bottom-right in the picture), type each
    mark's table position in cm. Measure with a ruler: x sideways, y straight out from the base."""
    clicks = []

    def on_mouse(event, x, y, *_):
        if event == cv2.EVENT_LBUTTONDOWN and len(clicks) < 4:
            clicks.append([x, y])

    cv2.setMouseCallback(window, on_mouse)
    names = ["top-left", "top-right", "bottom-left", "bottom-right"]
    while len(clicks) < 4:
        ok, frame = camera.read()
        if not ok:
            return
        for p in clicks:
            cv2.circle(frame, tuple(p), 6, (0, 0, 255), -1)
        cv2.putText(frame, f"click mark {len(clicks) + 1}: {names[len(clicks)]}", (10, 30), 0, 0.8,
                    (0, 255, 255), 2)
        cv2.imshow(window, frame)
        if cv2.waitKey(30) & 0xFF == ord("q"):
            return
    world = []
    if marks:                                  # given on the command line: --marks "x,y x,y x,y x,y"
        world = [[float(v) for v in m.split(",")] for m in marks.split()]
    elif sys.stdin.isatty():
        for i, name in enumerate(names):
            text = input(f"Mark {i + 1} ({name}): table position 'x y' in cm (x right, y forward): ")
            x, y = (float(v) for v in text.replace(",", " ").split())
            world.append([x, y])
    if len(world) != 4:
        print('Need the 4 measurements: restart with  --marks "x,y x,y x,y x,y"  '
              "(top-left, top-right, bottom-left, bottom-right, in cm)")
        return
    table.set_points(clicks, world, 0.0)
    table.save()
    print("Calibration saved.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", help="ESP32 serial port, e.g. COM13")
    ap.add_argument("--camera", type=int, default=1)
    ap.add_argument("--dry", action="store_true", help="never move the arm, only plan")
    ap.add_argument("--object-height", type=float, default=12.0, help="cm, the can's height")
    ap.add_argument("--base-sign", type=float, default=1.0, choices=[1.0, -1.0],
                    help="-1 if the arm swings to the wrong side")
    ap.add_argument("--base-trim", type=float, default=0.0, help="degrees added to the base angle")
    ap.add_argument("--marks", help='cm of the 4 calibration marks: "x,y x,y x,y x,y" '
                    "(top-left, top-right, bottom-left, bottom-right of the picture)")
    ap.add_argument("--board-size", type=float,
                    help="EASIEST calibration: side of the red board in cm. Then press c and click its "
                         "4 corners (top-left, top-right, bottom-left, bottom-right in the picture)")
    ap.add_argument("--board-near", type=float,
                    help="cm from the base's turning axis to the board's near edge (the top edge in the picture)")
    ap.add_argument("--board-x", type=float, default=0.0,
                    help="cm the board's centre is to the right of the arm's straight-ahead line (picture right)")
    ap.add_argument("--max-area", type=int, default=9000, help="ignore red blobs bigger than this")
    args = ap.parse_args()

    if args.board_size and args.board_near is None:
        raise SystemExit("--board-size needs --board-near: measure from the base's turning axis "
                         "to the board's near edge (the top edge in the picture), in cm")
    if args.board_size and not args.marks:
        w, d, bx = args.board_size, args.board_near, args.board_x
        args.marks = (f"{bx - w / 2},{d} {bx + w / 2},{d} "
                      f"{bx - w / 2},{d + w} {bx + w / 2},{d + w}")
        print("Board calibration: marks =", args.marks)
    table = Table()
    arm = Arm(None if args.dry else args.port)
    camera = cv2.VideoCapture(args.camera)
    if not camera.isOpened():
        raise SystemExit("Could not open the camera. Try --camera 0 or 2")
    for _ in range(30):                       # let auto-exposure settle
        camera.read()
    window = "pick can (p plan, t tip test, h home, c calibrate, q quit)"
    cv2.namedWindow(window)
    plan, target, message = None, None, ""

    try:
        while True:
            ok, frame = camera.read()
            if not ok:
                break
            view = frame.copy()
            seen = find_red(frame, max_area=args.max_area)
            target = None
            if seen:
                u, v, (bx, by, bw, bh), area = seen
                if bh > 1.2 * bw:   # upright can: its top rim is what the calibration plane matches
                    u, v = bx + bw / 2.0, by + 0.2 * bw
                x, y = table.ground_position(u, v, args.object_height)
                reach = plan_pick(x, y, args.object_height, args.base_sign, args.base_trim)[1]
                target = (x, y)
                cv2.rectangle(view, (bx, by), (bx + bw, by + bh), (0, 255, 0), 2)
                cv2.circle(view, (int(u), int(v)), 5, (255, 0, 0), -1)
                cv2.putText(view, f"({x:.1f}, {y:.1f}) cm  {reach}", (bx, max(18, by - 8)), 0, 0.5,
                            (0, 255, 0) if reach == "OK" else (0, 0, 255), 2)
            for (pu, pv), (wx, wy) in zip(table.pixels, table.world):
                cv2.drawMarker(view, (int(pu), int(pv)), (255, 255, 0), cv2.MARKER_CROSS, 14, 1)
            cv2.putText(view, message, (10, 24), 0, 0.6, (0, 255, 255), 2)
            cv2.putText(view, "DRY RUN" if args.dry else "LIVE: hand on the power switch", (10, view.shape[0] - 10),
                        0, 0.55, (0, 200, 255), 2)
            cv2.imshow(window, view)
            key = cv2.waitKey(1) & 0xFF

            if key == ord("q"):
                break
            elif key == ord("p"):
                if target is None:
                    message = "no red object found"
                else:
                    plan, why = plan_pick(*target, args.object_height, args.base_sign, args.base_trim)
                    if plan is None:
                        message, plan = f"cannot reach: {why}", None
                    else:
                        message = "plan ready: Y to run, N to cancel"
                        for name, pose in plan:
                            print(f"  {name:10} " + " ".join(f"{a:6.1f}" for a in pose))
            elif key == ord("y") and plan:
                message = "running..."
                if args.dry:
                    message = "dry run: nothing moved"
                else:
                    cv2.imshow(window, view)
                    cv2.waitKey(1)
                    message = "done" if arm.run(plan) else "stopped, see the console"
                plan = None
            elif key == ord("n"):
                plan, message = None, "cancelled"
            elif key == ord("t") and target is not None:
                steps, why = plan_pick(*target, args.object_height, args.base_sign, args.base_trim)
                if steps is None:
                    message = f"cannot reach: {why}"
                elif args.dry:
                    message = "dry run: would hover at " + " ".join(f"{a:.0f}" for a in steps[0][1][:4])
                else:
                    arm.run([("tip test hover", steps[0][1])])
                    message = "hovering: is the gripper above the object?"
            elif key == ord("h"):
                if not args.dry:
                    arm.run([("home", HOME_POSE)])
                message = "home"
            elif key == ord("c"):
                calibrate(table, camera, window, args.marks)
                message = "calibration done" if args.marks or sys.stdin.isatty() else "need --marks"
    finally:
        camera.release()
        cv2.destroyAllWindows()
        arm.close()


if __name__ == "__main__":
    main()
