"""Tic-tac-toe against MIRROR. Click a cell to play. It talks back.

    python xo_play.py                 unbeatable
    python xo_play.py --mistakes 0.3  it blunders 30% of the time, so you can win
    python xo_play.py --no-voice

Keys: r restart (the starter swaps each game)   q quit
"""
import argparse
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "jetson"))
import xo_ai  # noqa: E402

LINES = {
    "start": ["Let's play. I'll try to go easy. I won't.", "A game. Against me. Brave. Wrong, but brave."],
    "move": ["That's your move? Bold.", "Interesting. And by interesting I mean bad.",
             "I've seen better moves from a vending machine.", "Sure. Go on. Dig your own hole.",
             "Ah. The classic mistake.", "Take your time. It won't help."],
    "taken": ["That square is taken. Reading is hard.", "Occupied. Try the empty ones."],
    "win": ["And that's game. Shocking, I know.", "I win. Again. Let me know when you improve.",
            "Three in a row. Try not to cry."],
    "lose": ["You won. I assume it was a glitch.", "Fine. You won. Enjoy it, it won't happen twice."],
    "draw": ["A draw. The best you could manage.", "Nobody wins. Typical of your effort."],
}

SIZE, TOP = 480, 70


class Game:
    def __init__(self, mistakes, say, human_first=True):
        self.mistakes, self.say = mistakes, say
        self.new(human_first)

    def new(self, human_first):
        self.human, self.bot = ("X", "O") if human_first else ("O", "X")
        self.board = " " * 9
        self.turn = "X"
        self.bot_at = None
        self.over = False
        self.say(random.choice(LINES["start"]))
        if not human_first:
            self.bot_at = time.monotonic() + 1.2

    def click(self, cell, now):
        if self.over or self.turn != self.human or self.bot_at is not None:
            return
        if self.board[cell] != " ":
            self.say(random.choice(LINES["taken"]))
            return
        self.play(cell, now)
        if not self.over:
            self.bot_at = now + 0.9
            if random.random() < 0.4:
                self.say(random.choice(LINES["move"]))

    def play(self, cell, now):
        self.board = xo_ai.place(self.board, cell, self.turn)
        self.turn = xo_ai.other(self.turn)
        winner = xo_ai.winner(self.board)
        if winner or " " not in self.board:
            self.over = True
            kind = "draw" if not winner else ("lose" if winner == self.human else "win")
            self.say(random.choice(LINES[kind]))

    def update(self, now):
        if self.bot_at is not None and now >= self.bot_at and not self.over:
            self.bot_at = None
            empty = [i for i, v in enumerate(self.board) if v == " "]
            if random.random() < self.mistakes:
                cell = random.choice(empty)
            else:
                cell = xo_ai.best_move(self.board, self.bot)
            self.play(cell, now)

    def status(self):
        winner = xo_ai.winner(self.board)
        if winner:
            return "You win!" if winner == self.human else "MIRROR wins."
        if self.over:
            return "Draw."
        if self.bot_at is not None or self.turn == self.bot:
            return "MIRROR is thinking..."
        return f"Your turn ({self.human})"


def draw(cv2, np, game):
    img = np.full((SIZE + TOP, SIZE, 3), 30, np.uint8)
    step = SIZE // 3
    for k in (1, 2):
        cv2.line(img, (k * step, TOP), (k * step, TOP + SIZE), (200, 200, 200), 3)
        cv2.line(img, (0, TOP + k * step), (SIZE, TOP + k * step), (200, 200, 200), 3)
    for i, v in enumerate(game.board):
        cx, cy = (i % 3) * step + step // 2, TOP + (i // 3) * step + step // 2
        if v == "X":
            cv2.line(img, (cx - 45, cy - 45), (cx + 45, cy + 45), (80, 80, 255), 10)
            cv2.line(img, (cx - 45, cy + 45), (cx + 45, cy - 45), (80, 80, 255), 10)
        elif v == "O":
            cv2.circle(img, (cx, cy), 48, (255, 220, 60), 10)
    for line in xo_ai.LINES:
        a, b, c = line
        if game.board[a] != " " and game.board[a] == game.board[b] == game.board[c]:
            def centre(i):
                return ((i % 3) * step + step // 2, TOP + (i // 3) * step + step // 2)
            cv2.line(img, centre(a), centre(c), (0, 255, 0), 8)
    cv2.putText(img, game.status(), (15, 35), 0, 0.9, (0, 255, 255), 2)
    cv2.putText(img, "r restart   q quit", (15, 60), 0, 0.5, (180, 180, 180), 1)
    return img


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--mistakes", type=float, default=0.0, help="0 = unbeatable, 0.3 = beatable")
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

    game = Game(args.mistakes, say)
    clicks = []

    def on_mouse(event, x, y, *_):
        if event == cv2.EVENT_LBUTTONDOWN and y >= TOP:
            clicks.append((x // (SIZE // 3) + 3 * ((y - TOP) // (SIZE // 3))))

    cv2.namedWindow("MIRROR tic-tac-toe")
    cv2.setMouseCallback("MIRROR tic-tac-toe", on_mouse)
    human_first = True
    while True:
        now = time.monotonic()
        while clicks:
            cell = clicks.pop(0)
            if 0 <= cell < 9:
                game.click(cell, now)
        game.update(now)
        cv2.imshow("MIRROR tic-tac-toe", draw(cv2, np, game))
        key = cv2.waitKey(30) & 0xFF
        if key == ord("q"):
            break
        if key == ord("r"):
            human_first = not human_first
            game.new(human_first)
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
