"""Tic-tac-toe where the ARM plays: the webcam reads the board, the AI picks a move,
the arm picks an O piece up and puts it in the cell. You are X and go first.

    python xo_robot.py --port COM13            real arm
    python xo_robot.py                         no hardware: just watch the numbers

TEACH THE ARM ONCE (about 5 minutes; it is saved in xo_arm_calibration.json):
  1. Press c and click the board's 4 corners (top-left, top-right, bottom-right,
     bottom-left AS THE CAMERA SEES THEM). The cells are numbered 1-9 on screen.
  2. Move the arm with the keys (hold a key to keep moving, 3 degrees a step):
        a/d base    w/s shoulder    e/x elbow    t/b wrist    y/n roll    [ ] gripper
     Hold SHIFT (capital letter) for bigger 10 degree steps. Press 0 to stand the arm up first.
     (f makes the arm follow your hand instead, for big moves; SPACE ends that.)
     At each place press:
        1-9  gripper is at the cell, low enough to let a piece go
        p    gripper is on an O piece. Teach up to 5, one press per piece, in the
             order you want them used. Reload from the same spots.
        u    gripper is lifted straight up a few cm above the spot you taught LAST.
             This one lift is used for every spot, so travel stays clear of the board.
  3. Press SPACE to stop following. Then play: draw your X (or place one) and wait.

Other keys: g play MIRROR's move again   r new game   h fold the arm   q quit
O pieces are picked in the order you taught them; MIRROR says when it runs out.
"""
import argparse
import json
import re
import sys
import time
from collections import deque
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "jetson"))
import xo_ai  # noqa: E402
import xo_camera as xc  # noqa: E402
from mirror_laptop import (CAN_CLOSED, CAN_OPEN, HOME, MODEL_PATH, MODEL_URL, Robot,  # noqa: E402
                           Speaker, clamp, hand_to_pose, make_packet)

TEACH_FILE = HERE / "xo_arm_calibration.json"
OPEN, CLOSED = CAN_OPEN, CAN_CLOSED        # gripper: open wide / holding a piece. TUNE on the arm.


# key -> (joint, degrees per press): base, shoulder, elbow, wrist, roll, gripper
JOG = {ord("a"): (0, -3), ord("d"): (0, 3), ord("w"): (1, 3), ord("s"): (1, -3),
       ord("e"): (2, 3), ord("x"): (2, -3), ord("t"): (3, 3), ord("b"): (3, -3),
       ord("y"): (4, 3), ord("n"): (4, -3), ord("["): (5, -5), ord("]"): (5, 5)}


# SHIFT + the same key (capital letter) moves 10 degrees instead of 3.
JOG.update({ord(chr(k).upper()): (j, 10 if d > 0 else -10) for k, (j, d) in list(JOG.items())
            if chr(k).isalpha()})
UP_POSE = [90, 90, 90, 90, 90]          # key 0: the arm standing up, a good place to start teaching


def load_teach():
    if TEACH_FILE.exists():
        try:
            data = json.loads(TEACH_FILE.read_text())
            data.setdefault("pickups", [])
            return data
        except Exception:
            pass
    return {"cells": {}, "pickups": [], "lift": None}


def ready_to_play(teach):
    return len(teach["cells"]) == 9 and len(teach["pickups"]) >= 1 and bool(teach["lift"])


def missing(teach):
    out = [str(i + 1) for i in range(9) if str(i) not in teach["cells"]]
    if not teach["pickups"]:
        out.append("p")
    if not teach["lift"]:
        out.append("u")
    return out


def place_script(teach, cell, piece):
    """Keyframes: fetch piece number `piece`, carry it over the cell, let go, back off, fold away."""
    lift = teach["lift"]
    pickup = teach["pickups"][min(piece, len(teach["pickups"]) - 1)]
    target = teach["cells"][str(cell)]

    def above(p, grip):
        return [p[0], clamp(p[1] + lift[0]), clamp(p[2] + lift[1]), clamp(p[3] + lift[2]), p[4], grip]

    def at(p, grip):
        return list(p[:5]) + [grip]

    return [(1.6, above(pickup, OPEN)), (1.0, at(pickup, OPEN)), (0.8, at(pickup, CLOSED)),
            (0.9, above(pickup, CLOSED)), (1.8, above(target, CLOSED)), (1.0, at(target, CLOSED)),
            (0.7, at(target, OPEN)), (0.9, above(target, OPEN)), (1.6, list(HOME))]


def script_length(script):
    return sum(seconds for seconds, _ in script)


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--port", help="follower ESP32 serial port, e.g. COM13")
    args.add_argument("--camera", type=int, default=0)
    args.add_argument("--mistakes", type=float, default=0.0, help="0..1 chance of a bad move")
    args.add_argument("--voice", default="en_US-hfc_female-medium")
    args.add_argument("--no-voice", action="store_true")
    args.add_argument("--keep-board", action="store_true",
                      help="reuse the saved board corners instead of asking again")
    args = args.parse_args()

    import cv2
    import mediapipe as mp
    import numpy as np
    from mediapipe.tasks import python as mp_tasks
    from mediapipe.tasks.python import vision

    if not MODEL_PATH.exists():
        import urllib.request
        print("Downloading the hand tracking model...")
        part = MODEL_PATH.with_suffix(".part")
        urllib.request.urlretrieve(MODEL_URL, part)
        part.replace(MODEL_PATH)
    hands = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
        base_options=mp_tasks.BaseOptions(model_asset_buffer=MODEL_PATH.read_bytes()),
        running_mode=vision.RunningMode.VIDEO, num_hands=1))

    link = None
    if args.port:
        import serial
        link = serial.Serial(args.port, 115200, timeout=0, write_timeout=0.2)

    speaker = None if args.no_voice else Speaker(args.voice)

    def say(text):
        if speaker:
            speaker.say(text)
        else:
            print("MIRROR:", text)

    camera = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW)   # DirectShow: numbering matches Windows' list
    if not camera.isOpened():
        raise SystemExit("Could not open the camera. Try --camera 1 (0 = external, 1 = laptop here)")
    for _ in range(30):                          # let auto-exposure settle (first frames are dark)
        camera.read()
        time.sleep(0.03)

    teach = load_teach()
    corners = (json.loads(xc.CALIBRATION.read_text())
               if args.keep_board and xc.CALIBRATION.exists() else None)
    calibrating, picking = [corners is None], []
    window = "MIRROR plays XO"

    def on_mouse(event, x, y, *_):
        nonlocal corners
        if event == cv2.EVENT_RBUTTONDOWN:                 # right-click: start the outline again
            corners = None
            calibrating[0] = True
            picking.clear()
        elif event == cv2.EVENT_LBUTTONDOWN and calibrating[0] and len(picking) < 4:
            picking.append([x, y])
            if len(picking) == 4:
                corners = [list(p) for p in picking]
                xc.CALIBRATION.write_text(json.dumps(corners))
                calibrating[0] = False
                say("Got the board.")

    cv2.namedWindow(window)
    cv2.setMouseCallback(window, on_mouse)

    robot = Robot()
    player, history = xc.Player(args.mistakes), deque(maxlen=xc.STABLE_FRAMES)
    reading = " " * 9
    seq, received, serial_text = 0, "no ESP32 (use --port)", b""
    start, stamp = time.monotonic(), 0
    moving_until, attempted = 0.0, None        # when the arm finishes; which move it did last
    last_taught = None
    used = 0                                    # O pieces already placed this game
    flash, flash_until = "", 0.0

    def note(text, seconds=4.0):
        nonlocal flash, flash_until
        flash, flash_until = text, time.monotonic() + seconds
        print(text)

    def play(cell, now):
        nonlocal moving_until, used
        script = place_script(teach, cell, used)
        used += 1
        if used > len(teach["pickups"]):
            say("I only know where five pieces are. Put a fresh one on my last spot.")
        robot.run_script(script, now)
        moving_until = now + script_length(script) + 0.3

    while True:
        ok, frame = camera.read()
        if not ok:
            break
        now = time.monotonic()
        shown = frame.copy()
        busy = now < moving_until

        # ---- the arm follows the hand only while teaching ----
        hand = None
        if robot.mode == "follow":
            selfie = cv2.resize(cv2.flip(frame, 1), (640, 480))
            stamp = max(stamp + 1, int((now - start) * 1000))
            found = hands.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB,
                                                    data=cv2.cvtColor(selfie, cv2.COLOR_BGR2RGB)), stamp)
            if found.hand_landmarks:
                hand = [(p.x, p.y) for p in found.hand_landmarks[0]]

        # ---- read the board and decide ----
        status = ""
        if calibrating[0]:
            for p in picking:
                cv2.circle(shown, tuple(p), 6, (0, 0, 255), -1)
            labels = ["top-left", "top-right", "bottom-right", "bottom-left"]
            status = f"click the board's {labels[min(len(picking), 3)]} corner"
        elif corners:
            flat, matrix = xc.flatten(cv2, np, frame, corners)
            covered = xc.covered_cells(cv2, np, flat)     # a hand/arm over the board: do not read
            if not busy and not covered:                  # the arm hides the board while moving
                reading = xc.read_cells_pieces(cv2, np, flat)
                history.append(reading)
            else:
                history.clear()
            if len(history) == xc.STABLE_FRAMES and len(set(history)) == 1:
                line = player.see(reading, now)
                if line:
                    say(re.sub(r"Draw my O in the [a-z ]+\.", "My move. Try to keep up.", line))
            inverse = np.linalg.inv(matrix)
            cv2.polylines(shown, [np.int32(corners)], True, (0, 255, 0), 2)
            for i in range(9):
                spot = np.float32([[[(i % 3 + 0.5) * xc.CELL, (i // 3 + 0.5) * xc.CELL]]])
                px, py = cv2.perspectiveTransform(spot, inverse)[0][0]
                taught = str(i) in teach["cells"]
                cv2.putText(shown, str(i + 1), (int(px) - 8, int(py) - 22), 0, 0.6,
                            (0, 255, 0) if taught else (0, 200, 255), 2)
                cv2.putText(shown, xc.xo_ai.coord(i), (int(px) - 10, int(py) + 32), 0, 0.5,
                            (220, 220, 220), 1)                 # the square's row+column name
                if reading[i] != " ":
                    cv2.putText(shown, reading[i], (int(px) - 12, int(py) + 12), 0, 1.2,
                                (0, 0, 255) if reading[i] == "X" else (255, 200, 0), 3)
                if player.suggest == i:
                    cv2.circle(shown, (int(px), int(py)), 28, (0, 255, 0), 3)

            # MIRROR's turn: once per position, when the board has settled and the arm is free
            if (player.suggest is not None and not busy and robot.mode != "follow"
                    and ready_to_play(teach) and attempted != (reading, player.suggest)):
                attempted = (reading, player.suggest)
                play(player.suggest, now)
                say(f"O goes in the {xc.NAMES[player.suggest]}.")
            status = ("MIRROR is moving..." if busy else
                      "Hand over the board: squares " + " ".join(xc.xo_ai.coord(i) for i in covered)
                      + ". Take it away." if covered else
                      player.problem or
                      ("Game over. Clear the board to play again." if player.over else
                       "Teach first: still need " + " ".join(missing(teach)) if not ready_to_play(teach) else
                       f"MIRROR's turn: MOVE {xc.xo_ai.coord(player.suggest)}" if player.suggest is not None
                       else "Your turn: place an X"))

        flags, angles = robot.update(hand, now)
        seq += 1
        if link:
            link.write(make_packet(seq, flags, angles, now))
            serial_text += link.read(link.in_waiting or 0)
            *lines, serial_text = serial_text.split(b"\n")
            for line in lines:
                if line.startswith((b"RX", b"rejected")):
                    received = line.decode("ascii", errors="replace").strip()
                elif line.strip():
                    print("ESP32:", line.decode("ascii", errors="replace").strip()
                          .encode("ascii", "replace").decode())
            if lines and received.startswith("no ESP32"):
                received = "connected, waiting"

        cv2.putText(shown, status, (10, 30), 0, 0.8, (0, 255, 255), 2)
        if now < flash_until:
            cv2.putText(shown, flash, (10, 62), 0, 0.7, (0, 255, 0), 2)
        cv2.putText(shown, f"{robot.mode}  " + " ".join(f"{a:.0f}" for a in angles) + "   " + received[:50],
                    (10, shown.shape[0] - 34), 0, 0.5, (200, 200, 200), 1)
        cv2.putText(shown, "0 arm up | jog a/d w/s e/x t/b y/n [ ] (SHIFT=big) | teach 1-9 p u | f follow SPACE stop | c/right-click board | q quit",
                    (10, shown.shape[0] - 12), 0, 0.5, (200, 200, 200), 1)
        cv2.imshow(window, shown)

        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            break
        elif key == ord("c"):
            calibrating[0], corners = True, None
            picking.clear()
        elif key == ord("f"):
            robot.command("follow", now)
        elif key == ord(" "):
            robot.command("stop", now)
            moving_until = 0.0
            if speaker:
                speaker.hush()
        elif key == ord("h"):
            robot.command("home", now)
        elif key == ord("r"):
            player, history, attempted, used = xc.Player(args.mistakes), deque(maxlen=xc.STABLE_FRAMES), None, 0
        elif key == ord("g") and player.suggest is not None and ready_to_play(teach) and not busy:
            play(player.suggest, now)
        elif key == ord("0") and robot.mode != "follow":
            robot.pose = UP_POSE + [robot.pose[5]]
            robot.mode = "hold_pose"
        elif key in JOG and robot.mode != "follow":
            joint, step = JOG[key]
            robot.pose = list(robot.pose)
            robot.pose[joint] = clamp(robot.pose[joint] + step)
            robot.mode = "hold_pose"
        elif ord("1") <= key <= ord("9") or key == ord("p"):
            spot = list(robot.pose)
            if spot == list(HOME):
                note("The arm hasn't moved. Press 0, then jog it to the spot first.")
                continue
            if key == ord("p"):
                teach["pickups"] = (teach["pickups"] + [spot])[:5]
                name = f"piece {len(teach['pickups'])}"
            else:
                teach["cells"][str(key - ord("1"))], name = spot, f"cell {chr(key)}"
            last_taught = spot
            TEACH_FILE.write_text(json.dumps(teach))
            todo = missing(teach)
            note(f"taught {name}. " + (f"still need: {' '.join(todo)}" if todo else "ALL DONE"))
        elif key == ord("u"):
            if last_taught is None:
                note("press u only after teaching a spot, with the gripper lifted above it")
            else:
                delta = [robot.pose[i] - last_taught[i] for i in (1, 2, 3)]
                if max(abs(d) for d in delta) < 8:
                    note("lift too small: raise the gripper more above the last spot")
                else:
                    teach["lift"] = delta
                    TEACH_FILE.write_text(json.dumps(teach))
                    note("taught the lift " + " ".join(f"{d:+.0f}" for d in delta))

    camera.release()
    cv2.destroyAllWindows()
    if link:
        link.close()


if __name__ == "__main__":
    main()
