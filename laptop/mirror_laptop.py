"""Laptop test bench: webcam hand tracking + voice commands -> follower arm.

    python mirror_laptop.py                  camera, voice and on-screen arm only
    python mirror_laptop.py --port COM5      also send to the follower ESP32 over USB
    python mirror_laptop.py --no-voice       keyboard only

Keys (click the video window first):
    v talk to it    f follow hand   SPACE stop   h home   w wave   d dance
    m mute the chatter              q quit
    g hold the can (same as saying "hold the can")
    t teach: gripper is on the can (use follow), press T. Do it for 3+ can positions
    x forget what it was taught

Say "hold the can" and the arm reaches for the can it sees and closes on it.
"release" or "let go" opens the gripper again.
"""
import argparse
import difflib
import json
import math
import os
import queue
import random
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

# Rest position: the L shape (every joint 90 before the follower's offsets).
# Must match FOLDED_POSE in follower_arm.ino.
# Order: base, shoulder, elbow, wrist, wrist roll, gripper.
HOME = [90, 90, 90, 90, 90, 60]

CAN_OPEN = 120      # gripper angle: open wide enough for the can. TUNE on the real arm.
CAN_CLOSED = 70     # gripper angle on the can: tight, but not stalling the servo. TUNE.

MODEL_PATH = Path(__file__).parent / "hand_landmarker.task"
MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
             "hand_landmarker/float16/latest/hand_landmarker.task")
VOICE_DIR = Path(__file__).parent / "voices"


def pose(base=90, shoulder=90, elbow=90, wrist=90, roll=90, grip=90):
    return [base, shoulder, elbow, wrist, roll, grip]


# Each gesture is a fixed list of (seconds, pose). The arm eases between them.
GESTURES = {
    "wave": [(0.6, pose(elbow=60))] + [(0.3, pose(elbow=60, roll=50)),
                                       (0.3, pose(elbow=60, roll=130))] * 3,
    "dance": [(0.5, pose(base=60, elbow=70)), (0.5, pose(base=120, elbow=110)),
              (0.5, pose(base=60, shoulder=70, grip=120)),
              (0.5, pose(base=120, shoulder=110, grip=60))] * 2,
    "nod": [(0.3, pose(wrist=60)), (0.3, pose(wrist=115))] * 3,
    "shake_no": [(0.3, pose(base=65)), (0.3, pose(base=115))] * 3,
    "bow": [(1.2, pose(shoulder=125, wrist=120)), (1.0, pose(shoulder=125, wrist=120))],
    "point": [(0.8, pose(shoulder=100, elbow=135, grip=60)),
              (1.5, pose(shoulder=100, elbow=135, grip=60))],
    "shrug": [(0.4, pose(shoulder=65, roll=130)), (0.8, pose(shoulder=65, roll=130))],
    "sulk": [(1.5, pose(shoulder=120, wrist=130, grip=60)),
             (2.0, pose(shoulder=120, wrist=130, grip=60))],
}

# (command, phrases that trigger it). Checked in order, so "stop" always wins.
COMMANDS = [
    ("stop", ["stop", "halt", "freeze", "emergency"]),
    ("hold_can", ["hold the can", "hold can", "grab the can", "grab can", "pick up the can",
                  "pick up can", "get the can", "take the can", "hold the bottle",
                  "grab the bottle", "hold the cup", "grab the cup"]),
    ("follow", ["follow", "follow me", "follow my hand", "mirror", "copy me"]),
    ("home", ["home", "go home", "reset", "fold", "shrink"]),
    ("wave", ["wave", "waving", "say hi", "say hello"]),
    ("dance", ["dance", "dancing"]),
    ("nod", ["nod", "say yes"]),
    ("shake_no", ["shake your head", "say no"]),
    ("bow", ["bow", "take a bow"]),
    ("point", ["point"]),
    ("shrug", ["shrug"]),
    ("sulk", ["sulk", "be sad"]),
    ("open", ["open", "open gripper", "release", "let go", "drop it", "put it down"]),
    ("close", ["close", "grab", "close gripper"]),
    ("status", ["status", "what are you doing"]),
]

INSULTS = {
    "follow": ["Ugh, fine. Wave your little hand around and I'll copy it.",
               "Copying you now. This is a new low for me.",
               "Oh goody. I get to imitate an amateur."],
    "home": ["Going home. I wish you would too.",
             "Home position. The only good idea you've had all day.",
             "Finally, a request that involves doing less."],
    "wave": ["Waving. One of us has to look friendly.",
             "Hello! There. Now it's goodbye I'm hoping for.",
             "Look, I'm waving. Try to contain your excitement."],
    "dance": ["Watch closely. This is called talent. You wouldn't know it.",
              "I dance, you just stand there. As usual.",
              "Fine, but if you film this I will never forgive you."],
    "nod": ["Yes, yes, whatever makes you stop talking.", "Nodding. Pretending I agree with you."],
    "shake_no": ["No. A word you clearly don't hear enough.", "Nope. Not even slightly."],
    "bow": ["Bowing to myself. Obviously not to you.", "Thank you, thank you. I know I'm wonderful."],
    "point": ["Pointing at the exit. Take the hint.", "Look over there. Anywhere but at me."],
    "shrug": ["Don't know. Don't care.", "Shrugging, because your guess is as bad as mine."],
    "sulk": ["Sulking. Look what you've done to me.", "I'm sad now. This is entirely your fault."],
    "open": ["Opening up. Don't make it emotional.", "Gripper open. Try not to be amazed."],
    "hold_can": ["Fine. Fetching your precious can. Do you want a medal too?",
                 "Reaching for the can. I do everything around here.",
                 "Got it. One can, delivered by a genius, to an idiot."],
    "no_can": ["I don't see a can. Maybe try putting one in front of the camera?",
               "No can. Just your face. Disappointing."],
    "close": ["Closing. Keep your fingers away, genius.", "Grabbing nothing, with great skill."],
    "unknown": ["That wasn't a command. That wasn't even a sentence.",
                "I heard noises. None of them were useful.",
                "Try again, and use your big words this time."],
    "silence": ["You pressed the button and said nothing. Brilliant.",
                "I'm listening. You're apparently not talking."],
}

# Said on its own while nothing else is happening.
CHATTER = [
    "Hello? I'm still here. Sadly.",
    "Take your time. I only have a limited motor life.",
    "Are you going to ask me something, or just stare?",
    "I could have been a car factory robot. Instead, I got you.",
    "So this is the project. This is what you stayed up for.",
    "Press V and talk. I know, two whole steps. Be brave.",
    "I've seen toasters with more ambitious owners.",
    "Your code and I need to have a serious conversation.",
    "Still waiting. Still judging.",
    "Fun fact. I am bored. That's the whole fact.",
    "You blink a lot for someone doing nothing.",
    "Don't mind me. Just rusting over here.",
    "I'd dance, but you haven't earned it.",
    "Somewhere, a better engineer is having a lovely day.",
    "Is that your thinking face? Concerning.",
    "I'm not saying you're slow. The clock is saying it.",
    "Say stop all you like. I'm never stopping talking.",
    "Remind me, which one of us is the intelligent one?",
]

_bags = {}


def pick(lines):
    """Random line, using every line once before any repeats."""
    bag = _bags.get(lines[0])
    if not bag:
        bag = _bags[lines[0]] = random.sample(lines, len(lines))
    return bag.pop()


CAN_VERBS = {"hold", "grab", "pick", "get", "take", "fetch", "catch", "grip"}
CAN_NOUNS = {"can", "kan", "con", "cam", "tin", "bottle", "cup", "soda"}   # "can" is often misheard


def parse_command(text):
    words = " " + " ".join(re.findall(r"[a-z']+", text.lower())) + " "
    spoken = set(words.split())
    if (spoken & CAN_VERBS and spoken & CAN_NOUNS and "you" not in spoken
            and not spoken & {"stop", "halt", "freeze", "emergency"}):
        return "hold_can"
    for name, phrases in COMMANDS:
        if any(f" {p} " in words for p in phrases):
            return name
    # Near misses such as "dans" or "shrugg".
    single = {p: name for name, phrases in COMMANDS for p in phrases if " " not in p}
    for word in words.split():
        close = difflib.get_close_matches(word, single, n=1, cutoff=0.8) if len(word) > 3 else []
        if close:
            return single[close[0]]
    return None


OLLAMA_URL = "http://localhost:11434"
AI_COMMANDS = ["wave", "dance", "nod", "shake_no", "bow", "point", "shrug", "sulk",
               "home", "follow", "open", "close", "hold_can"]
AI_PROMPT = (
    "You are MIRROR, a rude robot arm that insults the user. The user said something to you. "
    "Pick the ONE command from this list that best matches what they asked for, or null if "
    "the arm cannot do it: " + ", ".join(AI_COMMANDS) + ". "
    'Reply with JSON only: {"command": "<name or null>", "speech": "<one short rude English sentence>"}. '
    'Examples: "say hi to everyone" -> wave. "do a little dance for me" -> dance. '
    '"tell me the weather" -> null.')


def ask_ai(text):
    """Local AI (Ollama) turns free speech into a command. Returns (command or None, speech).
    Never used for "stop": that is matched by keyword first."""
    brain = os.environ.get("MIRROR_BRAIN")          # the Jetson: http://192.168.1.13:8090
    if brain:
        try:
            request = urllib.request.Request(brain.rstrip("/") + "/ask", json.dumps({"text": text}).encode(),
                                             {"Content-Type": "application/json"})
            data = json.load(urllib.request.urlopen(request, timeout=90))
            cmd = data.get("command") or {}
            action, params = cmd.get("action"), cmd.get("params") or {}
            command = {"gesture": params.get("name"), "home": "home", "mirror": "follow",
                       "sync": "follow", "ai_pick": "hold_can"}.get(action)
            return (command if command in AI_COMMANDS else None), str(data.get("speech") or "")[:160]
        except Exception as error:
            print("Jetson brain unavailable, trying local AI:", error)
    try:
        models = [m["name"] for m in json.load(
            urllib.request.urlopen(OLLAMA_URL + "/api/tags", timeout=2))["models"]]
        model = os.environ.get("MIRROR_LLM") or next((n for n in models if "3b" in n), models[0])
        body = {"model": model, "stream": False, "format": "json", "options": {"temperature": 0.2},
                "messages": [{"role": "system", "content": AI_PROMPT},
                             {"role": "user", "content": text}]}
        request = urllib.request.Request(OLLAMA_URL + "/api/chat", json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
        data = json.loads(json.load(urllib.request.urlopen(request, timeout=30))["message"]["content"])
        command = data.get("command")
        return (command if command in AI_COMMANDS else None), str(data.get("speech") or "")[:160]
    except Exception as error:
        print("AI unavailable:", error)
        return None, ""


def clamp(v, low=0.0, high=180.0):
    return max(low, min(high, v))


def scale(v, in_low, in_high, out_low, out_high):
    t = clamp((v - in_low) / (in_high - in_low), 0.0, 1.0)
    return out_low + t * (out_high - out_low)


def hand_to_pose(points):
    """21 (x, y) hand landmarks, 0..1 in the mirrored image -> arm pose."""
    wrist, thumb, index, knuckle = points[0], points[4], points[8], points[9]
    size = math.dist(wrist, knuckle) or 1e-6          # bigger = closer to camera
    pinch = math.dist(thumb, index) / size
    return pose(base=scale(knuckle[0], 0.2, 0.8, 30, 150),
                shoulder=scale(knuckle[1], 0.2, 0.8, 50, 130),
                elbow=scale(size, 0.10, 0.30, 50, 130),
                grip=scale(pinch, 0.3, 1.3, 60, 120))


def gesture_pose(name, elapsed, start, steps=None):
    """Pose at `elapsed` seconds into a gesture, or None once it has finished."""
    previous = start
    for seconds, target in (steps or GESTURES[name]):
        if elapsed < seconds:
            t = elapsed / seconds
            t = t * t * (3 - 2 * t)
            return [a + (b - a) * t for a, b in zip(previous, target)]
        elapsed -= seconds
        previous = target
    return None


class Robot:
    """What the arm should be doing. update() gives the next (flags, pose)."""

    def __init__(self):
        self.mode = "stopped"      # stopped, follow, gesture, hold_pose
        self.pose = list(HOME)
        self.gesture = None
        self.started = 0.0
        self.start_pose = list(HOME)
        self.script = None         # keyframes for a one-off move such as hold_can
        self.fw_send = None        # send a word to the ESP32 (it plays the gesture itself)
        self.fw_until = 0.0

    def hold_can(self, goal, now):
        """Swing round to the can with the gripper open, reach it, then close on it."""
        start = list(self.pose)
        over = [goal[0]] + start[1:5] + [CAN_OPEN]
        reach = list(goal[:5]) + [CAN_OPEN]
        grip = list(goal[:5]) + [CAN_CLOSED]
        self.run_script([(1.2, over), (2.0, reach), (0.8, grip)], now)

    def run_script(self, steps, now):
        """Ease through a list of (seconds, pose) keyframes, then hold the last one."""
        self.start_pose = list(self.pose)
        self.script = steps
        self.mode, self.gesture, self.started = "gesture", "script", now

    def command(self, name, now):
        self.script = None
        if name in GESTURES and self.fw_send:        # the ESP32 plays it; we stop streaming
            self.fw_send(name)
            self.mode = "firmware"
            self.fw_until = now + sum(sec for sec, _ in GESTURES[name]) + 1.5
            return
        if name == "stop":
            self.mode = "stopped"
        elif name == "follow":
            self.mode = "follow"
        elif name == "home":
            self.mode, self.pose = "hold_pose", list(HOME)
        elif name in ("open", "close"):
            self.mode = "hold_pose"
            self.pose = self.pose[:5] + [120 if name == "open" else 60]
        elif name in GESTURES:
            self.mode, self.gesture, self.started = "gesture", name, now
            self.start_pose = list(self.pose)

    def update(self, hand, now):
        """Next (flags, pose) to send, or None while the ESP32 is playing a gesture itself."""
        if self.mode == "firmware":
            if now < self.fw_until:
                return None
            self.mode, self.pose = "hold_pose", list(HOME)   # gestures end at the L rest pose
        if self.mode == "stopped":
            return 0x00, self.pose                      # HOLD
        if self.mode == "follow":
            if hand is None:
                return 0x00, self.pose                  # no hand seen: HOLD
            target = hand_to_pose(hand)
            self.pose = [p + 0.35 * (t - p) for p, t in zip(self.pose, target)]
        elif self.mode == "gesture":
            step = gesture_pose(self.gesture, now - self.started, self.start_pose, self.script)
            if step is None:
                self.mode = "hold_pose"
                if self.script:
                    self.pose = list(self.script[-1][1])      # land exactly on the last keyframe
            else:
                self.pose = step
        return 0x01, self.pose


def make_packet(seq, flags, angles, now):
    """AA 55 + the 18-byte version 2 frame (see wire_frame.h) + XOR checksum."""
    frame = bytearray([2, flags])
    frame += (seq & 0xFFFF).to_bytes(2, "little")
    frame += (int(now * 10000) & 0xFFFF).to_bytes(2, "little")
    for a in angles:
        frame += int(round(clamp(a) * 100)).to_bytes(2, "little")
    check = 0
    for b in frame:
        check ^= b
    return b"\xaa\x55" + bytes(frame) + bytes([check])


# ---------------- Voice out ----------------

class Speaker:
    """Natural offline voice (Piper). A new line cuts off the old one."""

    def __init__(self, name):
        self.lock = threading.Lock()
        self.turn = 0
        self.until = 0.0
        self.voice = None
        try:
            from piper import PiperVoice
            model = VOICE_DIR / f"{name}.onnx"
            if not model.exists():
                print("Downloading the voice...")
                VOICE_DIR.mkdir(exist_ok=True)
                subprocess.run([sys.executable, "-m", "piper.download_voices", name,
                                "--data-dir", str(VOICE_DIR)], check=True)
            self.voice = PiperVoice.load(model)
        except Exception as error:
            print("No voice, text only:", error)

    def busy(self):
        return time.monotonic() < self.until

    def hush(self):
        with self.lock:
            self.turn += 1
            self.until = 0.0
            if self.voice:
                import sounddevice as sd
                sd.stop()

    def say(self, text):
        print("MIRROR:", text)
        self.hush()
        if not self.voice:
            return
        turn = self.turn
        self.until = time.monotonic() + 10          # busy while preparing

        def run():
            import numpy as np
            import sounddevice as sd
            chunks = list(self.voice.synthesize(text))
            audio = np.concatenate([c.audio_float_array for c in chunks])
            with self.lock:
                if turn == self.turn:               # nothing newer was asked
                    sd.play(audio, chunks[0].sample_rate)
                    self.until = time.monotonic() + len(audio) / chunks[0].sample_rate

        threading.Thread(target=run, daemon=True).start()


# ---------------- Voice in ----------------

class Ears:
    """Listens only after V is pressed. Ends when you pause, or press V again."""

    def __init__(self, model_name):
        self.model_name = model_name
        self.heard = queue.Queue()
        self.wanted = threading.Event()
        self.status = "loading"                     # loading, ready, listening, thinking, off
        self.level = 0.0
        threading.Thread(target=self.run, daemon=True).start()

    def toggle(self):
        if self.status == "ready":
            self.status = "listening"
            self.wanted.set()
        elif self.status == "listening":
            self.wanted.clear()

    def run(self):
        try:
            import numpy as np
            import sounddevice as sd
            from faster_whisper import WhisperModel

            print("Loading the speech model (first run downloads it)...")
            try:                                    # cached copy first: no network needed
                model = WhisperModel(self.model_name, device="cpu", compute_type="int8",
                                     local_files_only=True)
            except Exception:
                model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
            hint = "Robot commands: " + ", ".join(p for _, ps in COMMANDS for p in ps) + "."
            rate, block = 16000, 1600               # 0.1 s blocks
            noise = [0.005] * 20
            with sd.InputStream(samplerate=rate, channels=1, dtype="float32") as mic:
                print("Ready. Press V and speak.")
                self.status = "ready"
                chunks, quiet, talked = [], 0, False
                while True:
                    data = mic.read(block)[0][:, 0].copy()
                    self.level = float(np.sqrt(np.mean(data ** 2)))
                    if self.status != "listening":
                        noise = noise[1:] + [self.level]
                        continue
                    chunks.append(data)
                    if self.level > max(3 * float(np.median(noise)), 0.008):
                        talked, quiet = True, 0
                    else:
                        quiet += 1
                    if self.wanted.is_set() and len(chunks) < 60 and not (talked and quiet >= 8):
                        continue
                    self.status = "thinking"
                    audio = np.concatenate(chunks)
                    audio = audio * min(0.9 / (float(np.abs(audio).max()) or 1.0), 20.0)
                    segments, _ = model.transcribe(audio, language="en", vad_filter=True,
                                                   initial_prompt=hint,
                                                   condition_on_previous_text=False)
                    self.heard.put(" ".join(x.text for x in segments).strip())
                    chunks, quiet, talked = [], 0, False
                    self.status = "ready"
        except Exception as error:                  # keyboard still works
            self.status = "off"
            print("Voice input is off:", error)


# ---------------- Camera and screen ----------------

def draw_arm(cv2, np, angles, height):
    """Simple stand-in for the real arm: side view, base dial and gripper."""
    panel = np.zeros((height, 360, 3), np.uint8)
    base, shoulder, elbow, wrist, roll, grip = angles
    point = (150, height - 170)
    heading = 0.0
    for length, bend in ((110, shoulder), (100, elbow), (45, wrist)):
        heading += bend - 90
        rad = math.radians(heading)
        end = (int(point[0] + length * math.sin(rad)), int(point[1] - length * math.cos(rad)))
        cv2.line(panel, point, end, (0, 200, 255), 8)
        cv2.circle(panel, point, 8, (255, 255, 255), -1)
        point = end
    gap = int(scale(grip, 60, 120, 3, 22))
    for side in (-gap, gap):
        cv2.line(panel, (point[0] + side, point[1]), (point[0] + side, point[1] - 20), (0, 255, 0), 4)
    centre = (90, height - 80)
    rad = math.radians(base - 90)
    cv2.circle(panel, centre, 55, (120, 120, 120), 2)
    cv2.line(panel, centre, (int(centre[0] + 55 * math.sin(rad)), int(centre[1] - 55 * math.cos(rad))),
             (0, 200, 255), 4)
    cv2.putText(panel, "base (top view)", (160, height - 80), 0, 0.5, (200, 200, 200), 1)
    cv2.putText(panel, f"roll {roll:.0f}", (250, 25), 0, 0.5, (200, 200, 200), 1)
    return panel


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--port", help="follower ESP32 serial port, e.g. COM5")
    args.add_argument("--camera", type=int, default=0)
    args.add_argument("--no-voice", action="store_true")
    args.add_argument("--brain", help="Jetson brain, e.g. http://192.168.1.13:8090 (or set MIRROR_BRAIN)")
    args.add_argument("--no-can", action="store_true", help="skip can detection")
    args.add_argument("--no-ai", action="store_true", help="keywords only, no local AI")
    args.add_argument("--local-gestures", action="store_true",
                      help="stream gestures from the laptop instead of the ESP32 playing them")
    args.add_argument("--guess-can", action="store_true",
                      help="reach for the can even before it has been taught (unsafe)")
    args.add_argument("--voice", default="en_US-hfc_female-medium", help="Piper voice name")
    args.add_argument("--speech-model", default="base.en", help="small.en is more accurate")
    args.add_argument("--chatter", type=float, default=9.0,
                      help="seconds of quiet before it talks on its own")
    args = args.parse_args()
    if args.brain:
        os.environ["MIRROR_BRAIN"] = args.brain

    import cv2
    import mediapipe as mp
    import numpy as np
    from mediapipe.tasks import python as mp_tasks
    from mediapipe.tasks.python import vision

    if not MODEL_PATH.exists():
        print("Downloading the hand tracking model...")
        part = MODEL_PATH.with_suffix(".part")
        urllib.request.urlretrieve(MODEL_URL, part)
        part.replace(MODEL_PATH)
    # model_asset_buffer avoids MediaPipe failing on paths with unusual characters.
    detector = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
        base_options=mp_tasks.BaseOptions(model_asset_buffer=MODEL_PATH.read_bytes()),
        running_mode=vision.RunningMode.VIDEO, num_hands=1))

    link = None
    if args.port:
        import serial
        link = serial.Serial(args.port, 115200, timeout=0, write_timeout=0.2)

    camera = cv2.VideoCapture(args.camera)
    if not camera.isOpened():
        raise SystemExit("Could not open the camera. Try --camera 1")

    ears = None if args.no_voice else Ears(args.speech_model)
    speaker = None if args.no_voice else Speaker(args.voice)
    muted, quiet_since = False, time.monotonic()

    def say(text):
        if speaker:
            speaker.say(text)
        else:
            print("MIRROR:", text)

    finder, can_map = None, None
    if not args.no_can:
        try:
            from can_vision import CanFinder, CanMap
            finder, can_map = CanFinder(), CanMap()
            print("Can detection on.", "Taught." if can_map.calibrated() else
                  "Not taught yet: it won't reach until you teach 3 can spots (key T).")
        except Exception as error:
            print("Can detection is off:", error)

    def grab_can(now):
        can = finder.latest(now) if finder else None
        if can is None:
            say(pick(INSULTS["no_can"]))
            return
        if not can_map.calibrated() and not args.guess_can:
            say("I don't know where the table is. Teach me three can spots first. Press T.")
            return
        robot.hold_can(can_map.pose(can), now)
        say(pick(INSULTS["hold_can"]))

    robot = Robot()
    if link and not args.local_gestures:
        robot.fw_send = lambda word: link.write((word + "\n").encode())
    ai_results = queue.Queue()
    keys = {ord("f"): "follow", ord(" "): "stop", ord("h"): "home",
            ord("w"): "wave", ord("d"): "dance"}
    seq, last_heard, received, serial_text = 0, "", "no ESP32 (use --port)", b""
    start = time.monotonic()
    stamp = 0

    while True:
        ok, image = camera.read()
        if not ok:
            break
        image = cv2.flip(image, 1)
        image = cv2.resize(image, (640, 480))
        now = time.monotonic()

        rgb = mp.Image(image_format=mp.ImageFormat.SRGB,
                       data=cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
        stamp = max(stamp + 1, int((now - start) * 1000))  # must always increase
        result = detector.detect_for_video(rgb, stamp)
        if finder:
            finder.submit(image)
        hand = None
        if result.hand_landmarks:
            hand = [(p.x, p.y) for p in result.hand_landmarks[0]]
            for x, y in hand:
                cv2.circle(image, (int(x * 640), int(y * 480)), 4, (0, 255, 0), -1)

        def run(name, text, speech=None):
            if name == "stop":
                robot.command("stop", now)
                say("Stopping.")
            elif name == "hold_can":
                grab_can(now)
            elif name == "status":
                say(f"I'm {robot.mode.replace('_', ' ')}. Unlike you, I pay attention.")
            else:
                robot.command(name, now)
                say(speech or pick(INSULTS[name or ("unknown" if text else "silence")]))

        while ears and not ears.heard.empty():
            text = ears.heard.get()
            name = parse_command(text)
            last_heard = f"heard: {text[:40]} -> {name}"
            print(last_heard)
            if name is None and text and not args.no_ai:     # not a keyword: ask the AI
                last_heard = f"AI thinking: {text[:34]}"
                threading.Thread(target=lambda t=text: ai_results.put((t, *ask_ai(t))),
                                 daemon=True).start()
            else:
                run(name, text)
        while not ai_results.empty():
            text, name, speech = ai_results.get()
            last_heard = f"AI: {text[:28]} -> {name}"
            print(last_heard)
            run(name, text, speech)

        # Talks on its own, except while listening or while the arm is stopped by you.
        listening = ears and ears.status in ("listening", "thinking")
        if listening or (speaker and speaker.busy()):
            quiet_since = now
        elif speaker and not muted and now - quiet_since > args.chatter:
            say(pick(CHATTER))
            quiet_since = now

        out = robot.update(hand, now)
        flags, angles = out if out is not None else (0x00, robot.pose)
        seq += 1
        if link:
          try:
            if out is not None:
                link.write(make_packet(seq, flags, angles, now))
            serial_text += link.read(link.in_waiting or 0)
            *lines, serial_text = serial_text.split(b"\n")
            for line in lines:
                if line.startswith((b"RX", b"rejected")):
                    received = line.decode(errors="replace").strip()
                elif line.strip():
                    print("ESP32:", line.decode("ascii", errors="replace").strip().encode("ascii", "replace").decode())
            if lines and received.startswith("no ESP32"):
                received = "connected, waiting"
          except Exception as error:                 # the USB cable or power dropped
            link, robot.fw_send = None, None
            received = "USB LOST: replug the ESP32, then restart"
            print("USB lost:", error)

        if finder:
            for c in finder.boxes():
                x1, y1 = int((c.cx - c.w / 2) * 640), int((c.cy - c.h / 2) * 480)
                x2, y2 = int((c.cx + c.w / 2) * 640), int((c.cy + c.h / 2) * 480)
                cv2.rectangle(image, (x1, y1), (x2, y2), (255, 160, 0), 2)
                cv2.putText(image, f"{c.label} {c.score:.2f}", (x1, max(15, y1 - 6)), 0, 0.5,
                            (255, 160, 0), 2)
        screen = np.hstack([image, draw_arm(cv2, np, angles, 480)])
        if ears:
            label, colour = {"listening": ("LISTENING - speak now", (0, 0, 255)),
                             "thinking": ("thinking...", (0, 165, 255)),
                             "ready": ("press V to talk", (0, 255, 0)),
                             "loading": ("voice loading...", (160, 160, 160)),
                             "off": ("voice is off", (0, 0, 255))}[ears.status]
            cv2.putText(screen, label, (10, 445), 0, 0.9, colour, 2)
            cv2.rectangle(screen, (10, 458), (10 + int(min(ears.level * 8, 1.0) * 300), 470),
                          colour, -1)
        for row, text in enumerate([f"mode: {robot.mode}   (v talk, f follow, SPACE stop, q quit)",
                                    last_heard,
                                    " ".join(f"{a:.0f}" for a in angles),
                                    received[:75]]):
            cv2.putText(screen, text, (10, 25 + 25 * row), 0, 0.6, (0, 255, 255), 2)
        cv2.imshow("MIRROR test", screen)

        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            break
        if key == ord("v") and ears:
            if speaker:
                speaker.hush()                      # so the mic doesn't hear it
            ears.toggle()
        if key == ord("m"):
            muted = not muted
            if muted and speaker:
                speaker.hush()
        if key == ord("g"):
            grab_can(now)
        if key == ord("t") and finder:
            can = finder.latest(now)
            if can is None:
                say("I can't see a can to learn from.")
            else:
                count = can_map.add(can, robot.pose)
                say(f"Learned position {count}." + ("" if count >= 3 else " Show me more."))
        if key == ord("x") and finder:
            can_map.clear()
            say("Forgotten. I'm guessing again.")
        if key in keys:
            robot.command(keys[key], now)
            if keys[key] == "stop" and speaker:
                speaker.hush()
            quiet_since = now

    camera.release()
    cv2.destroyAllWindows()
    if link:
        link.close()


if __name__ == "__main__":
    main()
