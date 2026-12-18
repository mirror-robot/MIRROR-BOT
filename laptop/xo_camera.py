"""Tic-tac-toe on a REAL board: the webcam reads your X and O, MIRROR answers.

Board: a 3x3 table drawn on white paper WITH an outer border, X and O in dark pen.
You are X and go first. MIRROR is O. Until the arm can draw, MIRROR tells you
where its O goes and you draw it for it.

    python xo_camera.py                 first run: press c and click the 4 corners
    python xo_camera.py --mistakes 0.3  it blunders sometimes, so you can win

Keys: c calibrate (click corners: top-left, top-right, bottom-right, bottom-left)
      r forget the game   q quit
"""
import argparse
import json
import random
import sys
import time
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "jetson"))
import xo_ai  # noqa: E402

CALIBRATION = Path(__file__).parent / "board_calibration.json"
SIDE = 300                      # the flattened board is SIDE x SIDE pixels
CELL = SIDE // 3
STABLE_FRAMES = 5             # a reading must repeat this many frames to count
NAMES = ["top left", "top middle", "top right", "middle left", "centre", "middle right",
         "bottom left", "bottom middle", "bottom right"]
HUMAN, BOT = "X", "O"


def flatten(cv2, np, frame, corners):
    """Top-down view of the board and the matrix used to make it."""
    target = np.float32([[0, 0], [SIDE, 0], [SIDE, SIDE], [0, SIDE]])
    matrix = cv2.getPerspectiveTransform(np.float32(corners), target)
    return cv2.warpPerspective(frame, matrix, (SIDE, SIDE)), matrix


def read_cells(cv2, np, flat):
    """9-character board ('X', 'O', ' ') from a flattened board picture."""
    gray = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY) if flat.ndim == 3 else flat
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    ink = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                cv2.THRESH_BINARY_INV, 41, 14)
    board = ""
    margin = int(CELL * 0.1)                    # ignore the grid lines around each cell
    for row in range(3):
        for col in range(3):
            y, x = row * CELL, col * CELL
            cell = ink[y + margin:y + CELL - margin, x + margin:x + CELL - margin] > 0
            if cell.mean() < 0.04:
                board += " "
                continue
            # An O encloses a hole; two crossing lines (X) never do.
            shape = cv2.morphologyEx(cell.astype(np.uint8) * 255, cv2.MORPH_CLOSE,
                                     np.ones((5, 5), np.uint8), iterations=2)
            found, tree = cv2.findContours(shape, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
            holes = [cv2.contourArea(c) for c, t in zip(found, tree[0][:] if tree is not None else [])
                     if t[3] != -1]
            board += "O" if holes and max(holes) > 0.03 * cell.size else "X"
    return board


def round_blob(cv2, np, dark):
    """True when the dark pixels of a square form one round blob: the black O ring (measured
    circularity 0.81-0.84, fill 0.76). A hand, an arm or a shadow is ragged (0.18-0.38, 0.39-0.59)."""
    import math
    found, _ = cv2.findContours(dark.astype(np.uint8) * 255, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not found:
        return False
    blob = max(found, key=cv2.contourArea)
    area, length = cv2.contourArea(blob), cv2.arcLength(blob, True)
    if area < 0.05 * dark.size or length == 0:
        return False
    x, y, w, h = cv2.boundingRect(blob)
    return (4 * math.pi * area / (length * length) >= 0.55 and area / (w * h) >= 0.62
            and min(w, h) / max(w, h) >= 0.7)


def read_cells_pieces(cv2, np, flat):
    """9-character board for physical pieces on a coloured board: BLACK rings are O,
    WHITE crosses are X, the bare board (red) is empty."""
    hsv = cv2.cvtColor(flat, cv2.COLOR_BGR2HSV)
    sat, val = hsv[..., 1], hsv[..., 2]
    dark = val < 70
    white = (sat < 70) & (val > 150)
    margin = int(CELL * 0.12)
    board = ""
    for row in range(3):
        for col in range(3):
            window = (slice(row * CELL + margin, (row + 1) * CELL - margin),
                      slice(col * CELL + margin, (col + 1) * CELL - margin))
            if dark[window].mean() > 0.10 and round_blob(cv2, np, dark[window]):
                board += "O"
            elif white[window].mean() > 0.15:      # glare on the far squares reaches 0.08; a real X is ~0.30
                board += "X"
            else:
                board += " "
    return board


def covered_cells(cv2, np, flat, min_red=0.35):
    """Squares where the red mat is mostly hidden: a hand, an arm or a shadow is over them, not a
    piece (an empty square shows ~90% red, a piece leaves most of it visible). Their dark
    pixels must NOT be read as O pieces."""
    hsv = cv2.cvtColor(flat, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    red = ((h <= 8) | (h >= 160)) & (s >= 60) & (v >= 70)   # glare washes the far squares to S~95
    margin = int(CELL * 0.12)
    out = []
    for i in range(9):
        row, col = divmod(i, 3)
        window = (slice(row * CELL + margin, (row + 1) * CELL - margin),
                  slice(col * CELL + margin, (col + 1) * CELL - margin))
        if red[window].mean() < min_red:
            out.append(i)
    return out


def legal(board):
    x, o = board.count(HUMAN), board.count(BOT)
    return x == o or x == o + 1


class Player:
    """Follows the game from what the camera sees. Returns what MIRROR should say."""

    def __init__(self, mistakes):
        self.mistakes = mistakes
        self.board = " " * 9
        self.suggest = None         # cell MIRROR wants its O in
        self.over = False
        self.told_at = 0.0
        self.problem = ""
        self.last_line, self.last_time = None, 0.0

    def see(self, reading, now):
        """Called with a reading that has been stable. Returns a sentence or None."""
        line = self.update(reading, now)
        if line and line == self.last_line and now - self.last_time < 20:
            return None                         # same words again: a flicker, stay quiet
        if line:
            self.last_line, self.last_time = line, now
        return line

    def update(self, reading, now):
        if reading == self.board:
            return None
        if not legal(reading):
            self.problem = "That board isn't possible. Fix the pieces?"
            return None
        self.problem = ""
        old, self.board = self.board, reading
        for i in range(9):                       # what the camera saw change: print it as RC
            if old[i] == " " and reading[i] != " ":
                print(f"SEEN {reading[i]} at {xo_ai.coord(i)}")
        if " " not in reading.replace("X", "").replace("O", "") and reading == " " * 9:
            self.over, self.suggest = False, None
            return "New game. Your funeral. You go first."
        said = None
        if self.suggest is not None and reading[self.suggest] != BOT and reading.count(BOT) > old.count(BOT):
            said = f"I said {NAMES[self.suggest]}. Can you not follow simple orders?"
        winner = xo_ai.winner(reading)
        self.suggest = None
        if winner:
            self.over = True
            return ("You won. I assume your pen cheated." if winner == HUMAN
                    else "Three in a row. Obviously I win.")
        if " " not in reading:
            self.over = True
            return "A draw. The best you could manage."
        self.over = False
        if reading.count(HUMAN) == reading.count(BOT) + 1:       # MIRROR's turn
            empty = [i for i, v in enumerate(reading) if v == " "]
            self.suggest = (random.choice(empty) if random.random() < self.mistakes
                            else xo_ai.best_move(reading, BOT))
            self.told_at = now
            print(f"MOVE {xo_ai.coord(self.suggest)}")
            return (said + " " if said else "") + f"Draw my O in the {NAMES[self.suggest]}."
        return said

    def nag(self, now):
        if self.suggest is not None and now - self.told_at > 15:
            self.told_at = now
            return f"I'm still waiting for my O in the {NAMES[self.suggest]}."
        return None


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--camera", type=int, default=0)
    args.add_argument("--mistakes", type=float, default=0.0)
    args.add_argument("--voice", default="en_US-hfc_female-medium")
    args.add_argument("--no-voice", action="store_true")
    args = args.parse_args()

    import cv2
    import numpy as np
    from mirror_laptop import Speaker

    speaker = None if args.no_voice else Speaker(args.voice)

    def say(text):
        if speaker:
            speaker.say(text)
        else:
            print("MIRROR:", text)

    camera = cv2.VideoCapture(args.camera)
    if not camera.isOpened():
        raise SystemExit("Could not open the camera. Try --camera 1")

    corners = json.loads(CALIBRATION.read_text()) if CALIBRATION.exists() else None
    picking = []
    window = "MIRROR XO camera"

    def on_mouse(event, x, y, *_):
        nonlocal corners
        if event == cv2.EVENT_LBUTTONDOWN and len(picking) < 4 and calibrating[0]:
            picking.append([x, y])
            if len(picking) == 4:
                corners = [list(p) for p in picking]
                CALIBRATION.write_text(json.dumps(corners))
                calibrating[0] = False
                say("Got the board. Now try not to embarrass yourself.")

    calibrating = [corners is None]
    cv2.namedWindow(window)
    cv2.setMouseCallback(window, on_mouse)
    player, history = Player(args.mistakes), deque(maxlen=STABLE_FRAMES)
    reading = " " * 9

    while True:
        ok, frame = camera.read()
        if not ok:
            break
        now = time.monotonic()
        shown = frame.copy()

        if calibrating[0]:
            for p in picking:
                cv2.circle(shown, tuple(p), 6, (0, 0, 255), -1)
            labels = ["top-left", "top-right", "bottom-right", "bottom-left"]
            msg = f"click the board's {labels[len(picking)]} corner" if len(picking) < 4 else ""
            cv2.putText(shown, msg, (10, 30), 0, 0.8, (0, 255, 255), 2)
        elif corners:
            flat, matrix = flatten(cv2, np, frame, corners)
            reading = read_cells(cv2, np, flat)
            history.append(reading)
            if len(history) == STABLE_FRAMES and len(set(history)) == 1:
                line = player.see(reading, now)
                if line:
                    say(line)
            line = player.nag(now)
            if line:
                say(line)

            inverse = np.linalg.inv(matrix)
            cv2.polylines(shown, [np.int32(corners)], True, (0, 255, 0), 2)
            for i in range(9):
                spot = np.float32([[[(i % 3 + 0.5) * CELL, (i // 3 + 0.5) * CELL]]])
                px, py = cv2.perspectiveTransform(spot, inverse)[0][0]
                if reading[i] != " ":
                    cv2.putText(shown, reading[i], (int(px) - 12, int(py) + 12), 0, 1.2,
                                (0, 0, 255) if reading[i] == "X" else (255, 200, 0), 3)
                if player.suggest == i:
                    cv2.circle(shown, (int(px), int(py)), 28, (0, 255, 0), 3)
            inset = cv2.resize(flat, (200, 200))
            shown[10:210, shown.shape[1] - 210:shown.shape[1] - 10] = inset
            status = (player.problem or
                      ("Game over. Clear the board to play again." if player.over else
                       f"Draw O in the {NAMES[player.suggest]}" if player.suggest is not None else
                       "Your turn: draw an X"))
            cv2.putText(shown, status, (10, 30), 0, 0.8, (0, 255, 255), 2)
            cv2.putText(shown, "c calibrate   r reset   q quit", (10, shown.shape[0] - 12),
                        0, 0.5, (200, 200, 200), 1)

        cv2.imshow(window, shown)
        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            break
        if key == ord("c"):
            calibrating[0], corners = True, None
            picking.clear()
        if key == ord("r"):
            player, history = Player(args.mistakes), deque(maxlen=STABLE_FRAMES)

    camera.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
