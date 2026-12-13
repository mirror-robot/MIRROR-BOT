"""Can finder for mirror_laptop.py.

CanFinder  runs a MediaPipe object detector on its own thread, so the arm commands keep
           flowing at full speed while it thinks.
CanMap     turns "where the can is in the picture" into arm joint angles. Out of the box
           it uses a rough guess; teach it with key T (see mirror_laptop.py) and it fits
           your real arm and table.

The detector knows 80 everyday objects (COCO). "can" is not one of them, so a can is
usually reported as a bottle, cup or vase. Those are the labels we accept.
"""
import json
import statistics
import threading
import time
import urllib.request
from collections import deque, namedtuple
from pathlib import Path

HERE = Path(__file__).parent
MODEL_PATH = HERE / "efficientdet_lite0.tflite"
MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/object_detector/"
             "efficientdet_lite0/float32/latest/efficientdet_lite0.tflite")
CALIBRATION = HERE / "can_calibration.json"
WANTED = ["bottle", "cup", "vase", "wine glass"]

# Box centre, width and height are all 0..1 of the picture (mirrored view, like the hand).
Can = namedtuple("Can", "label score cx cy w h")


def _scale(v, in_low, in_high, out_low, out_high):
    t = max(0.0, min(1.0, (v - in_low) / (in_high - in_low)))
    return out_low + t * (out_high - out_low)


class CanFinder:
    def __init__(self):
        import cv2
        import mediapipe as mp
        from mediapipe.tasks import python as mp_tasks
        from mediapipe.tasks.python import vision

        if not MODEL_PATH.exists():
            print("Downloading the object detection model...")
            part = MODEL_PATH.with_suffix(".part")
            urllib.request.urlretrieve(MODEL_URL, part)
            part.replace(MODEL_PATH)
        self._cv2, self._mp = cv2, mp
        self._detector = vision.ObjectDetector.create_from_options(vision.ObjectDetectorOptions(
            base_options=mp_tasks.BaseOptions(model_asset_buffer=MODEL_PATH.read_bytes()),
            running_mode=vision.RunningMode.VIDEO, score_threshold=0.2, max_results=5,
            category_allowlist=WANTED))
        self._lock = threading.Lock()
        self._frame = None
        self._stamp = 0
        self._boxes = []
        self._seen = deque(maxlen=15)            # (time, Can) of the best box each time
        threading.Thread(target=self._loop, daemon=True).start()

    def submit(self, bgr):
        """Hand over the newest camera picture (older unprocessed ones are dropped)."""
        with self._lock:
            self._frame = bgr.copy()

    def boxes(self):
        with self._lock:
            return list(self._boxes)

    def latest(self, now, window=1.2):
        """The can's position, steadied by taking the middle value of the last second."""
        with self._lock:
            recent = [c for t, c in self._seen if now - t <= window]
        if not recent:
            return None
        mid = lambda name: statistics.median(getattr(c, name) for c in recent)
        return Can(recent[-1].label, recent[-1].score,
                   mid("cx"), mid("cy"), mid("w"), mid("h"))

    def _loop(self):
        while True:
            with self._lock:
                frame, self._frame = self._frame, None
            if frame is None:
                time.sleep(0.01)
                continue
            try:
                rgb = self._mp.Image(image_format=self._mp.ImageFormat.SRGB,
                                     data=self._cv2.cvtColor(frame, self._cv2.COLOR_BGR2RGB))
                self._stamp = max(self._stamp + 1, int(time.monotonic() * 1000))
                result = self._detector.detect_for_video(rgb, self._stamp)
            except Exception as error:           # keep the app alive, just see nothing
                print("Can detector error:", error)
                time.sleep(0.5)
                continue
            height, width = frame.shape[:2]
            boxes = []
            for d in result.detections:
                b, c = d.bounding_box, d.categories[0]
                boxes.append(Can(c.category_name, c.score,
                                 (b.origin_x + b.width / 2) / width,
                                 (b.origin_y + b.height / 2) / height,
                                 b.width / width, b.height / height))
            with self._lock:
                self._boxes = boxes
                if boxes:
                    self._seen.append((time.monotonic(), max(boxes, key=lambda c: c.score)))


class CanMap:
    """Can position in the picture -> [base, shoulder, elbow, wrist, roll] to reach it."""

    def __init__(self):
        self.samples = []                        # each: {"cx", "cy", "pose": [5 angles]}
        if CALIBRATION.exists():
            try:
                self.samples = json.loads(CALIBRATION.read_text())
            except Exception:
                self.samples = []

    def calibrated(self):
        return len(self.samples) >= 3

    def pose(self, can):
        if self.calibrated():
            import numpy as np
            x = np.array([[1.0, s["cx"], s["cy"]] for s in self.samples])
            y = np.array([s["pose"][:5] for s in self.samples])
            coef = np.linalg.lstsq(x, y, rcond=None)[0]
            out = np.array([1.0, can.cx, can.cy]) @ coef
            return [float(max(0.0, min(180.0, v))) for v in out]
        # Rough guess until taught: same feel as the hand mapping.
        return [_scale(can.cx, 0.2, 0.8, 30, 150), _scale(can.cy, 0.2, 0.8, 50, 130),
                _scale(can.h, 0.10, 0.45, 50, 130), 90.0, 90.0]

    def add(self, can, pose):
        self.samples.append({"cx": can.cx, "cy": can.cy, "pose": [float(a) for a in pose[:5]]})
        CALIBRATION.write_text(json.dumps(self.samples))
        return len(self.samples)

    def clear(self):
        self.samples = []
        if CALIBRATION.exists():
            CALIBRATION.unlink()
