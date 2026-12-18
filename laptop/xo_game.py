"""Tic-tac-toe, the ARM plays X and goes first. The arm picks up a white X piece from its taught
pick-up spot and puts it in the square (the sketch's  p <square> <piece>  command). The camera
watches for YOUR move (a black O ring), the AI answers, the arm plays again.

    python xo_game.py --port COM13      real arm (firmware/Follower_arm/arduino/xo_squares)
    python xo_game.py --port COM13 --no-grip   only hover over the square, no piece
    python xo_game.py --dry             no arm: a simulated one, to see the whole game on screen

First teach the arm (see the sketch's help): gripper open/closed, where the piece is, the 9 squares.

Squares are named row+column from 1, as in the arm's sketch:   11 12 13 / 21 22 23 / 31 32 33
Setup: the board in view of the camera (--camera 0 is the external webcam), then click the
board's 4 corners in the window (top-left, top-right, bottom-right, bottom-left). They are saved.

Keys:  SPACE start (put a hand on the power switch first)   n new game   h arm home
       c click the corners again   q quit
You play the black O pieces. When the game is over, take your O pieces off for a new game.
"""
import argparse
import json
import sys
import threading
import time
from collections import deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "jetson"))
import xo_ai  # noqa: E402
import xo_camera as xc  # noqa: E402

ARM, HUMAN = "O", "X"      # the arm plays O (black piece) and replies; you play X (white) and go first


class Game:
    """The arm is X and moves first. No X is physically on the board (the arm only hovers over
    the square), so the arm's X's are remembered here and the camera is used only to see the
    human's O's."""

    def __init__(self):
        self.new()

    def new(self):
        self.arm, self.human = set(), set()
        self.over, self.result, self.problem = False, "", ""

    def board(self):
        return "".join(ARM if i in self.arm else HUMAN if i in self.human else " " for i in range(9))

    def _check(self):
        board, win = self.board(), xo_ai.winner(self.board())
        if win:
            self.over = True
            self.result = ("Three in a row. Obviously I win." if win == ARM
                           else "You won. I assume your pen cheated.")
        elif " " not in board:
            self.over, self.result = True, "A draw. The best you could manage."

    def arm_move(self):
        """The cell the arm should go to now, or None when the game is over."""
        cell = xo_ai.best_move(self.board(), ARM)
        if cell is None:
            self._check()
            return None
        self.arm.add(cell)
        self._check()
        return cell

    def see(self, reading):
        """A steady camera reading (9 chars, only the O's count). On the human's turn returns
        ("human", cell) for a new O, ("new", None) when the board was cleared after a game, or
        (None, None). self.problem says what is wrong when the reading makes no sense."""
        seen = {i for i, v in enumerate(reading) if v == HUMAN}
        if self.over:
            if self.human and not seen:
                self.new()
                return "new", None
            return None, None
        missing = self.human - seen
        if missing:
            self.problem = f"An {HUMAN} is missing from " + " ".join(xo_ai.coord(i) for i in sorted(missing)) \
                           + ". Put it back, or press N."
            return None, None
        fresh = seen - self.arm - self.human
        if len(fresh) > 1:
            self.problem = f"More than one new {HUMAN}: " + " ".join(xo_ai.coord(i) for i in sorted(fresh)) + "."
            return None, None
        self.problem = ""
        if not fresh:
            return None, None
        cell = fresh.pop()
        self.human.add(cell)
        self._check()
        return "human", cell


MAP_FILE = HERE / "xo_square_map.json"


def default_map():
    """Board square -> arm square, measured on the real arm: the arm's grid is the board's mirrored
    across the diagonal, (row, col) -> (2-col, 2-row)."""
    return [(2 - i % 3) * 3 + (2 - i // 3) for i in range(9)]


def load_map():
    try:
        table = json.loads(MAP_FILE.read_text())
        if sorted(table) == list(range(9)):
            return table
    except Exception:
        pass
    return default_map()


SQUARE_MAP = load_map()                          # edit it in the game window: press M


def arm_cell(cell):
    """The arm's square number (0-8) for a board (camera) square."""
    return SQUARE_MAP[cell]


class Arm:
    """The arm's xo_squares sketch: '1'-'9' go to a square, 'h' goes home; it answers
    '>>> SQUARE nn reached.' / '>>> HOME reached.' when done. Each move runs in a thread so the
    window stays alive. After a square the arm waits a moment (letting go of the piece), then
    goes home so the camera can see the board."""

    def __init__(self, port=None, dry=False, ser=None, grip=True):
        self.dry, self.busy, self.error, self.grip = dry, False, "", grip
        self.ser = ser
        if port and not dry and ser is None:
            import serial
            self.ser = serial.Serial()
            self.ser.port, self.ser.baudrate, self.ser.timeout = port, 115200, 0.2
            self.ser.dtr = self.ser.rts = False      # opening must not reset the board
            self.ser.open()

    def _wait(self, text, timeout):
        end = time.time() + timeout
        while time.time() < end:
            line = self.ser.readline().decode("ascii", "replace").replace("\x00", "").strip()
            if line.startswith(">>>"):
                print("arm:", line, flush=True)
            if "ERROR" in line:                      # e.g. the servo board is not on the I2C bus
                self.error = line.lstrip("> ").strip()
                return False
            if text in line:
                return True
        return False

    def _send(self, command, text, timeout=40):
        if self.dry:
            time.sleep(3 if command.startswith("p") else 1.5)
            return True
        self.ser.reset_input_buffer()
        self.ser.write((command + "\n").encode())
        return self._wait(text, timeout)

    def handshake(self):
        """True when the board answers like the xo_squares sketch."""
        return True if self.dry else self._send("h", "HOME reached", 30)

    def go(self, cell, hold=1.5, piece=1):
        """Put piece number `piece` in `cell` (grip mode), or just hover over the square."""
        self.busy, self.error = True, ""
        threading.Thread(target=self._run, args=(cell, hold, piece), daemon=True).start()

    def hover(self, cell):
        """Go over the arm square for this board square and stay there (no piece, no home)."""
        self.busy, self.error = True, ""
        threading.Thread(target=self._hover, args=(cell,), daemon=True).start()

    def _hover(self, cell):
        try:
            name = xo_ai.coord(arm_cell(cell))
            if not self._send(str(arm_cell(cell) + 1), "SQUARE %s reached" % name):
                self.error = self.error or "the arm did not confirm square %s" % name
        except Exception as exc:
            self.error = str(exc)
        finally:
            self.busy = False

    def take_back(self, cells):
        """Take the arm's own pieces off these board squares and put them back at the pick-up spot."""
        self.busy, self.error = True, ""
        threading.Thread(target=self._take_back, args=(list(cells),), daemon=True).start()

    def _take_back(self, cells):
        try:
            for cell in cells:
                name = xo_ai.coord(arm_cell(cell))
                if not self._send("r %d" % (arm_cell(cell) + 1), "RETURNED %s" % name, 240):
                    self.error = self.error or "the arm did not take the piece back from %s" % name
                    print("arm could not take back the piece at", name, flush=True)
                    break
        except Exception as exc:
            self.error = str(exc)
        finally:
            self.busy = False

    def dance(self):
        self.busy, self.error = True, ""
        threading.Thread(target=self._dance, daemon=True).start()

    def _dance(self):
        try:
            if not self._send("dance", "DANCE done", 90):
                self.error = self.error or "the arm did not finish the dance"
        except Exception as exc:
            self.error = str(exc)
        finally:
            self.busy = False

    def home(self):
        self.busy = True
        threading.Thread(target=self._run, args=(None, 0, 1), daemon=True).start()

    def _run(self, cell, hold, piece):
        try:
            if cell is not None and self.grip:
                name = xo_ai.coord(arm_cell(cell))   # the arm fetches the piece, places it, goes home
                for attempt in (1, 2):
                    self.error = ""
                    if self._send("p %d %d" % (arm_cell(cell) + 1, piece), "PLACED %s" % name, 240):
                        return
                    print("arm did not confirm placing at %s (%s)%s" % (
                        name, self.error or "no answer", ", trying again" if attempt == 1 else ""), flush=True)
                    time.sleep(1.0)
                self.error = self.error or "the arm did not finish placing at %s" % name
                return
            if cell is not None:
                if not self._send(str(arm_cell(cell) + 1), "SQUARE %s reached" % xo_ai.coord(arm_cell(cell))):
                    self.error = self.error or "the arm did not confirm square %s" % xo_ai.coord(arm_cell(cell))
                time.sleep(hold)
            if not self._send("h", "HOME reached"):
                self.error = self.error or "the arm did not confirm HOME"
        except Exception as exc:                     # a pulled cable, a closed port
            self.error = str(exc)
        finally:
            self.busy = False

    def close(self):
        if self.ser:
            self.ser.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", help="the arm's serial port, e.g. COM13")
    ap.add_argument("--dry", action="store_true", help="simulated arm, no serial port")
    ap.add_argument("--camera", type=int, default=0, help="0 is the external webcam here")
    ap.add_argument("--recalibrate", action="store_true", help="click the board corners again")
    ap.add_argument("--auto", action="store_true",
                    help="play as soon as the camera sees your X (default: you press SPACE after your move)")
    ap.add_argument("--no-grip", action="store_true",
                    help="only hover over the square, do not fetch and place a piece")
    args = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)      # show the log as it happens
    if not args.port and not args.dry:
        ap.error("give --port COM13 (or --dry to play with a simulated arm)")

    import cv2
    import numpy as np

    arm = Arm(args.port, args.dry, grip=not args.no_grip)
    if not args.dry:
        print("Checking the arm answers (it goes to HOME)...")
        if not arm.handshake():
            arm.close()
            sys.exit("The board did not answer. Upload firmware/Follower_arm/arduino/xo_squares/"
                     "xo_squares.ino to the ESP32, close the serial monitor, and try again.")
        print("Arm ready.")

    camera = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW)
    if not camera.isOpened():
        sys.exit("Could not open the camera. Try --camera 1")
    for _ in range(30):                              # let auto-exposure settle
        camera.read()
        time.sleep(0.03)

    corners = None
    if xc.CALIBRATION.exists() and not args.recalibrate:
        corners = json.loads(xc.CALIBRATION.read_text())
    picking = []
    window = "MIRROR plays XO (the arm is O, you are X)"

    def on_mouse(event, x, y, *_):
        nonlocal corners
        if event == cv2.EVENT_RBUTTONDOWN:
            corners = None
            picking.clear()
        elif event == cv2.EVENT_LBUTTONDOWN and corners is None and len(picking) < 4:
            picking.append([x, y])
            if len(picking) == 4:
                corners = [list(p) for p in picking]
                xc.CALIBRATION.write_text(json.dumps(corners))
                print("Got the board.")

    cv2.namedWindow(window)
    cv2.setMouseCallback(window, on_mouse)

    game, history = Game(), deque(maxlen=xc.STABLE_FRAMES)
    started = False

    def arm_turn():
        cell = game.arm_move()
        if cell is not None:
            print(f"MOVE {xo_ai.coord(cell)}")
            arm.go(cell, piece=len(game.arm))        # the arm's 1st, 2nd... piece
        if game.over:
            print(game.result)

    hint = ""                                    # a one-line message after SPACE
    mapping, map_sel = False, None               # M: adjust which arm square each board square uses

    def swap_arm_square(step):
        """Give the selected board square the next/previous arm square (swap, so it stays 1-to-1)."""
        target = (SQUARE_MAP[map_sel] + step) % 9
        other = SQUARE_MAP.index(target)
        SQUARE_MAP[other], SQUARE_MAP[map_sel] = SQUARE_MAP[map_sel], target
        arm.hover(map_sel)

    lost = 0
    parked = False                               # the arm goes HOME once when a game ends
    while True:
        ok, frame = camera.read()
        if not ok:
            lost += 1
            if lost > 60:                            # ~2 s of nothing: say so instead of closing quietly
                print("The camera stopped giving pictures. Is another program using it? (--camera 0/1)")
                break
            time.sleep(0.03)
            continue
        lost = 0
        shown = frame.copy()
        if not game.over:
            parked = False
        elif started and not arm.busy and not parked:
            parked = True
            if game.result.startswith("Three in a row") and not args.no_grip:
                print("The arm won: dance!")
                arm.dance()
            else:
                print("Game over: the arm goes home.")
                arm.home()
        status, covered = "", []
        if corners is None:
            for p in picking:
                cv2.circle(shown, tuple(p), 6, (0, 0, 255), -1)
            status = "click the board's " + ["top-left", "top-right", "bottom-right",
                                             "bottom-left"][min(len(picking), 3)] + " corner"
        else:
            flat, matrix = xc.flatten(cv2, np, frame, corners)
            covered = xc.covered_cells(cv2, np, flat)
            if arm.busy:
                history.clear()                      # the arm hides the board
            else:
                history.append(xc.read_cells_pieces(cv2, np, flat))
            if (args.auto and started and not arm.busy and not game.over and len(history) == xc.STABLE_FRAMES
                    and len(set(history)) == 1):
                event, cell = game.see(history[-1])
                if event == "human":
                    print(f"SEEN X at {xo_ai.coord(cell)}")
                    arm_turn()
                    history.clear()
            elif args.auto and started and game.over and not arm.busy and len(history) == xc.STABLE_FRAMES \
                    and len(set(history)) == 1:
                if game.see(history[-1])[0] == "new":
                    print("New game. You go first.")
                    history.clear()

            inverse = np.linalg.inv(matrix)
            cv2.polylines(shown, [np.int32(corners)], True, (0, 255, 0), 2)
            for i in range(9):
                spot = np.float32([[[(i % 3 + 0.5) * xc.CELL, (i // 3 + 0.5) * xc.CELL]]])
                px, py = cv2.perspectiveTransform(spot, inverse)[0][0]
                cv2.putText(shown, xo_ai.coord(i), (int(px) - 12, int(py) + 34), 0, 0.55, (220, 220, 220), 1)
                mark = ARM if i in game.arm else HUMAN if i in game.human else ""
                if mark:
                    cv2.putText(shown, mark, (int(px) - 14, int(py) + 12), 0, 1.4,
                                (0, 0, 255) if mark == ARM else (255, 200, 0), 3)

            if mapping:
                status = ("MAP: press 1-9 = board square (arm goes there)  [ / ] = other arm square  S save  R reset  M done"
                          if map_sel is None else
                          "MAP: board %s -> arm %s.  [ / ] changes it, 1-9 another square, S save, M done"
                          % (xo_ai.coord(map_sel), xo_ai.coord(SQUARE_MAP[map_sel])))
            elif not started:
                status = "Press SPACE to start: you are X and go first (hand on the power switch)"
            elif arm.busy:
                status = "MIRROR is moving..."
            elif arm.error:
                status = "Arm problem: " + arm.error
            elif game.over:
                status = game.result + "  (clear the X pieces, or press N)"
            else:
                status = hint or game.problem or "Your turn: place a white X, then press SPACE"

        cv2.putText(shown, status, (10, 30), 0, 0.75, (0, 255, 255), 2)
        if mapping:
            cv2.putText(shown, "map (board->arm): " + " ".join(xo_ai.coord(i) + ">" + xo_ai.coord(SQUARE_MAP[i]) for i in range(9)),
                        (10, shown.shape[0] - 34), 0, 0.45, (0, 255, 0), 1)
        cv2.putText(shown, "SPACE = start / my turn | 1-9 mark X | m fix squares | n new game | h arm home | c corners | q quit",
                    (10, shown.shape[0] - 12), 0, 0.5, (200, 200, 200), 1)
        cv2.imshow(window, shown)

        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            break
        elif key == ord("c"):
            corners = None
            picking.clear()
        elif key == ord("m") and not arm.busy:
            mapping, map_sel = not mapping, None
            print("Square-fix mode " + ("ON" if mapping else "OFF"))
        elif mapping and key in (ord("["), ord("]")) and map_sel is not None and not arm.busy:
            swap_arm_square(-1 if key == ord("[") else 1)
        elif mapping and ord("1") <= key <= ord("9") and not arm.busy:
            map_sel = key - ord("1")
            arm.hover(map_sel)
        elif mapping and key == ord("s"):
            MAP_FILE.write_text(json.dumps(SQUARE_MAP))
            print("Saved the square map:", " ".join(xo_ai.coord(i) + ">" + xo_ai.coord(SQUARE_MAP[i]) for i in range(9)))
        elif mapping and key == ord("r") and not arm.busy:
            SQUARE_MAP[:] = default_map()
            print("Square map reset")
        elif key == ord("h") and not arm.busy:
            arm.home()
        elif key == ord(" ") and not started and corners is not None and not arm.busy:
            started = True
            hint = ""
            print("Game on. You are X and go first; the arm plays O. Place an X, then press SPACE.")
        elif key == ord(" ") and started and not game.over and not arm.busy and corners is not None:
            # your move is made: look at the board now and let the arm answer
            got, newest = camera.read()
            flat_now, _ = xc.flatten(cv2, np, newest if got else frame, corners)
            event, cell = game.see(xc.read_cells_pieces(cv2, np, flat_now))
            if event == "human":
                hint = ""
                print(f"SEEN X at {xo_ai.coord(cell)}")
                arm_turn()
            else:
                hint = game.problem or "No new X seen. Put a white X on a free square, or press 1-9 to mark it."
                print(hint)
        elif key == ord(" ") and started and game.over and not arm.busy:
            back = sorted(game.arm)
            game.new()
            history.clear()
            hint = ""
            print("New game. You go first.")
            if back and not args.no_grip:
                print("The arm is putting its pieces back...")
                arm.take_back(back)
        elif (ord("1") <= key <= ord("9") and started and not mapping and not game.over
              and not arm.busy):
            cell = key - ord("1")                    # the camera missed your X: tell it where it is
            if cell in game.arm or cell in game.human:
                hint = f"Square {xo_ai.coord(cell)} is taken."
            else:
                game.human.add(cell)
                game._check()
                hint = ""
                print(f"MARKED X at {xo_ai.coord(cell)}")
                arm_turn()
        elif key == ord("n") and started and not arm.busy:
            back = sorted(game.arm)
            game.new()
            history.clear()
            print("New game. You go first.")
            if back and not args.no_grip:
                print("The arm is putting its pieces back...")
                arm.take_back(back)

    camera.release()
    cv2.destroyAllWindows()
    arm.close()


if __name__ == "__main__":
    main()
