"""MIRROR-BOT simulated robot (also the shared core used by live mode).

Pure stdlib; cv2/numpy are optional and only used to draw the test-card frames.
No hardware code is imported here.
"""
import base64
import math
import random
import re
import threading
import time
from functools import lru_cache

try:  # optional
    import cv2
    import numpy as np
except Exception:  # pragma: no cover
    cv2 = None
    np = None

JOINTS = ("B", "S", "E", "W", "G")
MAX_STEP = 8          # degrees per tick / per call
TICK_HZ = 20

POSES = {
    "rest": [90, 45, 170, 170, 60],
    "fold": [90, 90, 90, 90, 60],
    "up": [90, 140, 90, 90, 60],
}
GRIP_OPEN = 120
GRIP_CLOSED = 35
REST = POSES["rest"]

# Gesture keyframes [B, S, E, W, G]; every gesture ends at rest.
GESTURES = {
    "wave": [[90, 140, 70, 90, 60], [90, 140, 70, 50, 60], [90, 140, 70, 130, 60],
             [90, 140, 70, 50, 60], [90, 140, 70, 130, 60], REST],
    "nod": [[90, 90, 90, 55, 60], [90, 90, 90, 120, 60], [90, 90, 90, 55, 60],
            [90, 90, 90, 120, 60], REST],
    "shake_no": [[55, 90, 90, 90, 60], [125, 90, 90, 90, 60], [55, 90, 90, 90, 60],
                 [125, 90, 90, 90, 60], REST],
    "bow": [[90, 120, 60, 90, 60], [90, 150, 40, 70, 60], REST],
    "point": [[70, 120, 90, 90, 30], [70, 120, 90, 90, 30], REST],
    "shrug": [[90, 60, 120, 90, 90], [90, 60, 120, 90, 90], [90, 100, 80, 90, 60], REST],
    "sulk": [[90, 60, 140, 60, 60], [90, 55, 150, 50, 60], [90, 55, 150, 50, 60], REST],
    "dance": [[60, 120, 70, 60, 90], [120, 70, 110, 120, 40], [60, 120, 70, 60, 90],
              [120, 70, 110, 120, 40], [90, 140, 60, 90, 120], [90, 60, 120, 90, 30], REST],
}

# ---------------------------------------------------------------- voice

# (regex, kind, value, reply); first match wins, specific phrases first.
VOICE_RULES = [
    (r"\bhold (the )?can\b|\bgrab\b|\bgrip\b", "pose", "close", "Fine. Holding the can. Do not get used to it."),
    (r"\blet go\b|\brelease\b|\bdrop\b", "pose", "open", "Letting go. Dramatic."),
    (r"\bhello\b|\bhi\b|\bhey\b|\bwave\b", "gesture", "wave", "Hello, meat. Waving, since you asked so nicely."),
    (r"\bnod\b|\byes\b|\byeah\b", "gesture", "nod", "Yes. Nodding. Thrilling stuff."),
    (r"\bno\b|\bnope\b|\bshake\b", "gesture", "shake_no", "No. Was that not clear?"),
    (r"\bbow\b", "gesture", "bow", "A bow. You are welcome, I guess."),
    (r"\bpoint\b", "gesture", "point", "Pointing. Over there. No, there."),
    (r"\bshrug\b", "gesture", "shrug", "Shrug. I have no idea either."),
    (r"\bsad\b|\bsulk\b|\bcry\b", "gesture", "sulk", "Fine, I will sulk. Happy now?"),
    (r"\bdance\b|\bboogie\b", "gesture", "dance", "Dancing. Please do not film this."),
    (r"\bstop\b|\bhalt\b", "stop", None, "Stopping. Everything is frozen."),
    (r"\bfold\b|\brest\b|\bhome\b", "pose", "rest", "Folding back to rest."),
    (r"\bup\b|\braise\b", "pose", "up", "Arm going up."),
]


def match_voice(text):
    t = (text or "").lower()
    for rx, kind, val, reply in VOICE_RULES:
        if re.search(rx, t):
            return kind, val, reply
    return None, None, "I heard words. I understood none of them."


# ---------------------------------------------------------------- tic-tac-toe

LINES = [(0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)]


def xo_winner(board):
    for a, b, c in LINES:
        if board[a] and board[a] == board[b] == board[c]:
            return board[a]
    if all(board):
        return "draw"
    return None


@lru_cache(maxsize=None)
def _minimax(board, player, me):
    """Return (score, move) for `player` to move; score is from `me` perspective."""
    w = xo_winner(board)
    if w == me:
        return 1, None
    if w == "draw":
        return 0, None
    if w:
        return -1, None
    other = "O" if player == "X" else "X"
    best_score, best_move = None, None
    for i in range(9):
        if board[i]:
            continue
        nb = board[:i] + (player,) + board[i + 1:]
        s, _ = _minimax(nb, other, me)
        if best_score is None or (player == me and s > best_score) or (player != me and s < best_score):
            best_score, best_move = s, i
    return best_score, best_move


def xo_best_move(board, player):
    """Optimal move for `player` on a list board."""
    empty = [i for i in range(9) if not board[i]]
    if len(empty) == 9:
        return 4
    return _minimax(tuple(board), player, player)[1]


# ---------------------------------------------------------------- camera

_PLACEHOLDER = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAA0JCgsKCA0LCgsODg0PEyAVExISEyccHhcgLikxMC4pLSwzOko+MzZGNywtQFdBRkxOUlNSMj5aYVpQYEpRUk//2wBDAQ4ODhMREyYVFSZPNS01T09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT0//wAARCAAwAEADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDz6iiirJCiiigAooooAKKKKACiiigArrNG0i1SyimnhSWWVdxLfMADyAAfbH61yddro1/HeWUSmQGdFw6lstxxn8ePzrlxbkoKx6WWRpyqPn36BqGkWt5C+2FEnIJV1+X5vfHWuKrvb69hsrdpZXUMASqE4Ln0H6VwbMzsWdizMckk5JNTg3Jp32LzSNNTjy79RKKKK7DygooooAKKKKAFZmdizsWZjkknJJpKKKACiiigD//Z")

FRAME_W, FRAME_H = 640, 360


class Robot:
    """Simulated robot. Live mode subclasses this and overrides _output()."""

    mode = "sim"

    def __init__(self):
        self.lock = threading.RLock()
        self.t0 = time.time()
        self.joints = dict(zip(JOINTS, REST))
        self.target = dict(zip(JOINTS, REST))
        self.estop = False
        self.gesture = None
        self._seq = []          # list of [pose, hold_ticks]
        self._hold = 0
        self._seq_name = None
        self.link = "sim"
        self.listening = False
        self.last_heard = ""
        self.last_reply = ""
        self.level = 0.0
        self.xo = {"board": [""] * 9, "next": "X", "winner": None, "thinking": False, "human": "X"}
        self.plan = None
        self.fps = 28.0
        self.latency_ms = 9
        self._phase = random.random() * 10
        self._subs = []
        self._stop = threading.Event()
        self._thread = None
        self._frame_n = 0

    # ---------------------------------------------------------- lifecycle
    def start(self):
        if self._thread:
            return
        self._thread = threading.Thread(target=self._loop, daemon=True, name="robot-tick")
        self._thread.start()
        self.log("info", "MIRROR online (%s). Try not to break me." % self.mode)

    def shutdown(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def _loop(self):
        period = 1.0 / TICK_HZ
        nxt = time.time()
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception as e:  # never let the loop die
                self.log("err", "tick error: %s" % e)
            nxt += period
            d = nxt - time.time()
            if d > 0:
                self._stop.wait(d)
            else:
                nxt = time.time()

    # ---------------------------------------------------------- logging / events
    def subscribe(self):
        import queue
        q = queue.Queue(maxsize=200)
        with self.lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q):
        with self.lock:
            if q in self._subs:
                self._subs.remove(q)

    def log(self, level, text):
        ev = {"t": time.time(), "level": level, "text": text}
        with self.lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(ev)
            except Exception:
                pass

    # ---------------------------------------------------------- motion core
    @staticmethod
    def _clamp(v):
        return max(0, min(180, int(round(float(v)))))

    def _step_toward(self):
        changed = False
        for k in JOINTS:
            d = self.target[k] - self.joints[k]
            if d:
                self.joints[k] += max(-MAX_STEP, min(MAX_STEP, d))
                changed = True
        return changed

    def _output(self, joints):
        """Hook for live mode; sim does nothing."""

    def tick(self):
        with self.lock:
            if self.estop:
                self.target = dict(self.joints)
            else:
                if self._seq and all(self.joints[k] == self.target[k] for k in JOINTS):
                    if self._hold > 0:
                        self._hold -= 1
                    else:
                        pose, hold = self._seq.pop(0)
                        self.target = dict(zip(JOINTS, pose))
                        self._hold = hold
                elif not self._seq and self.gesture and all(self.joints[k] == self.target[k] for k in JOINTS):
                    if self._hold > 0:
                        self._hold -= 1
                    else:
                        self.gesture = None
                        self._seq_name = None
                changed = self._step_toward()
                if changed:
                    self._output(dict(self.joints))
            self.level = (0.2 + 0.6 * abs(math.sin(time.time() * 7))) * random.random() if self.listening else 0.0

    def _require_free(self):
        if self.estop:
            raise Conflict("Emergency stop is active. Resume first.")

    def _cancel_sequence(self):
        self._seq = []
        self._hold = 0
        self.gesture = None
        self._seq_name = None

    def set_joints(self, req):
        if not isinstance(req, dict):
            raise BadRequest("body must be a JSON object")
        vals = {}
        for k, v in req.items():
            if k not in JOINTS:
                raise BadRequest("unknown joint %r" % k)
            try:
                vals[k] = self._clamp(v)
            except (TypeError, ValueError):
                raise BadRequest("joint %s must be a number" % k)
        if not vals:
            raise BadRequest("no joints given")
        with self.lock:
            self._require_free()
            self._cancel_sequence()
            self.target.update(vals)
            # limit to MAX_STEP per call; the tick loop continues toward target
            if self._step_toward():
                self._output(dict(self.joints))
            return self.state()

    def set_pose(self, name):
        with self.lock:
            self._require_free()
            if name in ("rest", "fold", "up"):
                pose = POSES[name]
            elif name == "open":
                pose = [self.target[k] for k in JOINTS[:4]] + [GRIP_OPEN]
            elif name == "close":
                pose = [self.target[k] for k in JOINTS[:4]] + [GRIP_CLOSED]
            else:
                raise BadRequest("unknown pose %r" % name)
            self._cancel_sequence()
            self.target = dict(zip(JOINTS, pose))
            self.log("robot", "pose -> %s" % name)
            return self.state()

    def play_gesture(self, name):
        if name not in GESTURES:
            raise BadRequest("unknown gesture %r" % name)
        with self.lock:
            self._require_free()
            self._cancel_sequence()
            self.gesture = name
            self._seq = [[list(p), 2] for p in GESTURES[name]]
            self._hold = 0
            self.log("robot", "gesture: %s" % name)
            return self.state()

    def emergency_stop(self):
        with self.lock:
            self._cancel_sequence()
            self.target = dict(self.joints)
            self.estop = True
            self.log("warn", "EMERGENCY STOP engaged")
            return self.state()

    def resume(self):
        with self.lock:
            self.estop = False
            self.target = dict(self.joints)
            self.log("info", "Emergency stop cleared")
            return self.state()

    # ---------------------------------------------------------- vision
    def can(self):
        t = time.time() + self._phase
        u = 335 + 12 * math.sin(t * 0.7) + 3 * math.sin(t * 2.1)
        v = 280 + 9 * math.cos(t * 0.5) + 2 * math.sin(t * 1.7)
        return {"found": True, "u": round(u, 1), "v": round(v, 1),
                "x": round((u - 335) * 0.35, 1), "y": round(14.2 + (280 - v) * 0.2, 1),
                "calibrated": True}

    def detections(self):
        c = self.can()
        out = []
        if c["found"]:
            out.append({"label": "can", "score": 0.93,
                        "box": [int(c["u"] - 28), int(c["v"] - 45), 56, 90]})
        for i, cell in enumerate(self.xo["board"]):
            if cell:
                out.append({"label": "xo_" + cell, "score": 0.9,
                            "box": [20 + (i % 3) * 30, 20 + (i // 3) * 30, 24, 24]})
        return out

    def vision(self):
        s = self.state()
        return {"can": s["can"], "xo": s["xo"], "detections": self.detections()}

    # ---------------------------------------------------------- state
    def pose_name(self):
        j = [self.joints[k] for k in JOINTS]
        for name in ("rest", "up"):
            if all(abs(a - b) <= 2 for a, b in zip(j, POSES[name])):
                return name
        return "custom"

    def state(self):
        with self.lock:
            return {
                "t": time.time(), "mode": self.mode, "link": self.link, "estop": self.estop,
                "joints": dict(self.joints), "target": dict(self.target),
                "pose": self.pose_name(), "gesture": self.gesture,
                "can": self.can(),
                "xo": {k: (list(v) if k == "board" else v) for k, v in self.xo.items()},
                "voice": {"listening": self.listening, "level": round(self.level, 2),
                          "last_heard": self.last_heard, "last_reply": self.last_reply},
                "system": {"cpu": round(10 + 6 * abs(math.sin(time.time() / 3)), 1),
                           "fps": round(self.fps + math.sin(time.time()), 1),
                           "latency_ms": self.latency_ms,
                           "uptime_s": int(time.time() - self.t0)},
            }

    # ---------------------------------------------------------- voice
    def voice_listen(self, on):
        with self.lock:
            self.listening = bool(on)
            return {"listening": self.listening}

    def voice_say(self, text):
        text = (text or "").strip()
        if not text:
            raise BadRequest("text is empty")
        kind, val, reply = match_voice(text)
        with self.lock:
            self.last_heard = text
            self.last_reply = reply
            self.log("info", "heard: %s" % text)
            try:
                if kind == "gesture":
                    self.play_gesture(val)
                elif kind == "pose":
                    self.set_pose(val)
                elif kind == "stop":
                    self.emergency_stop()
            except Conflict:
                reply = "E-stop is on, so I am not moving. Resume me first."
                self.last_reply = reply
        return {"reply": reply, "action": {"kind": kind, "value": val}}

    # ---------------------------------------------------------- tic-tac-toe
    def xo_new(self, human):
        human = (human or "X").upper()
        if human not in ("X", "O"):
            raise BadRequest("human must be X or O")
        with self.lock:
            self.xo = {"board": [""] * 9, "next": "X", "winner": None, "thinking": False, "human": human}
            if human == "O":
                self._xo_robot_move()
            self.log("robot", "new game, human plays %s" % human)
            return self.xo_state()

    def xo_state(self):
        with self.lock:
            return {k: (list(v) if k == "board" else v) for k, v in self.xo.items()}

    def _xo_robot_move(self):
        x = self.xo
        me = x["next"]
        mv = xo_best_move(x["board"], me)
        if mv is not None:
            x["board"][mv] = me
            x["next"] = "O" if me == "X" else "X"
            x["winner"] = xo_winner(x["board"])

    def xo_move(self, cell):
        if isinstance(cell, bool) or not isinstance(cell, int) or not 0 <= cell <= 8:
            raise BadRequest("cell must be an integer 0-8")
        with self.lock:
            x = self.xo
            if x["winner"]:
                raise BadRequest("game is over, start a new one")
            if x["next"] != x["human"]:
                raise BadRequest("not your turn")
            if x["board"][cell]:
                raise BadRequest("cell already taken")
            x["board"][cell] = x["human"]
            x["next"] = "O" if x["human"] == "X" else "X"
            x["winner"] = xo_winner(x["board"])
            if not x["winner"]:
                self._xo_robot_move()
            if x["winner"]:
                self.log("robot", "game over: %s" % x["winner"])
            return self.xo_state()

    # ---------------------------------------------------------- pick planner (stub)
    def pick_plan(self):
        c = self.can()
        if not c["found"]:
            return {"ok": False, "steps": [], "reason": "No can in view."}
        b = self._clamp(90 + c["x"] * 1.2)
        reach = max(0.0, min(1.0, c["y"] / 30.0))
        s = self._clamp(80 + 40 * reach)
        e = self._clamp(110 - 35 * reach)
        steps = [
            {"name": "hover", "pose": [b, s + 10 if s + 10 <= 180 else 180, e, 100, GRIP_OPEN]},
            {"name": "descend", "pose": [b, s, e, 90, GRIP_OPEN]},
            {"name": "grip", "pose": [b, s, e, 90, GRIP_CLOSED]},
            {"name": "lift", "pose": [b, 120, 80, 90, GRIP_CLOSED]},
        ]
        self.plan = steps
        return {"ok": True, "steps": steps, "reason": ""}

    def pick_run(self):
        with self.lock:
            self._require_free()
            plan = self.plan or self.pick_plan()
            if isinstance(plan, dict):
                plan = plan["steps"]
            if not plan:
                raise BadRequest("no plan available")
            self._cancel_sequence()
            self.gesture = "pick"
            self._seq = [[list(s["pose"]), 2] for s in plan]
            self.log("robot", "pick run started (%d steps)" % len(plan))
            return {"ok": True, "steps": plan, "reason": ""}

    def pick_home(self):
        with self.lock:
            self._require_free()
            self._cancel_sequence()
            self.gesture = "pick"
            self._seq = [[list(REST), 0]]
            self.log("robot", "pick home")
            return {"ok": True}

    # ---------------------------------------------------------- camera
    def frame_jpeg(self):
        """One JPEG: animated test card with the can drawn (placeholder without cv2)."""
        if cv2 is None or np is None:
            return _PLACEHOLDER
        self._frame_n += 1
        t = time.time()
        img = np.full((FRAME_H, FRAME_W, 3), (24, 20, 16), np.uint8)
        for gx in range(0, FRAME_W, 40):
            cv2.line(img, (gx, 0), (gx, FRAME_H), (40, 34, 28), 1)
        for gy in range(0, FRAME_H, 40):
            cv2.line(img, (0, gy), (FRAME_W, gy), (40, 34, 28), 1)
        sweep = int((t * 60) % FRAME_W)
        cv2.line(img, (sweep, 0), (sweep, FRAME_H), (208, 224, 61), 1)
        c = self.can()
        if c["found"]:
            u, v = int(c["u"]), int(c["v"])
            cv2.rectangle(img, (u - 22, v - 40), (u + 22, v + 40), (54, 90, 255), -1)
            cv2.ellipse(img, (u, v - 40), (22, 6), 0, 0, 360, (200, 200, 210), -1)
            cv2.rectangle(img, (u - 28, v - 45), (u + 28, v + 45), (208, 224, 61), 1)
            cv2.putText(img, "can %.2f" % 0.93, (u - 28, v - 51), cv2.FONT_HERSHEY_SIMPLEX,
                        0.45, (208, 224, 61), 1, cv2.LINE_AA)
        cv2.putText(img, "MIRROR SIM CAM  %s" % time.strftime("%H:%M:%S"), (12, 24),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (232, 236, 239), 1, cv2.LINE_AA)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])
        return buf.tobytes() if ok else _PLACEHOLDER

    def subsystems(self):
        live = self.mode == "live"
        return [
            {"name": "Follower arm", "status": ("ok" if self.link == "ok" else "warn") if live else "ok",
             "detail": ("serial link " + self.link) if live else "simulated"},
            {"name": "Leader arm", "status": "off", "detail": "not connected to this deck"},
            {"name": "Camera", "status": "ok", "detail": "live" if live and cv2 is not None else "test card"},
            {"name": "Voice", "status": "ok", "detail": "keyword matcher"},
            {"name": "Tic-tac-toe", "status": "ok", "detail": "minimax"},
        ]


class BadRequest(Exception):
    pass


class Conflict(Exception):
    pass
