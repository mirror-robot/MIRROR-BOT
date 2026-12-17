"""Simulation-mode tests for the Control Deck backend. Run: python ui/test_server.py"""
import http.client
import json
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402
import sim  # noqa: E402


class DeckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = server.make_server("127.0.0.1", 0, sim.Robot())
        cls.port = cls.srv.server_address[1]
        cls.th = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.th.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.close_all()

    def setUp(self):
        self.call("POST", "/api/resume", {})
        self.call("POST", "/api/arm/pose", {"name": "rest"})
        self.wait_for(lambda s: s["pose"] == "rest" and s["gesture"] is None)

    def call(self, method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        data = json.dumps(body).encode() if body is not None else None
        c.request(method, path, data, {"Content-Type": "application/json"} if data else {})
        r = c.getresponse()
        raw = r.read()
        c.close()
        ct = r.getheader("Content-Type", "")
        return r.status, (json.loads(raw) if "json" in ct else raw), ct

    def wait_for(self, pred, timeout=8):
        end = time.time() + timeout
        while time.time() < end:
            s = self.call("GET", "/api/state")[1]
            if pred(s):
                return s
            time.sleep(0.05)
        self.fail("timeout waiting for condition; last state %s" % s)

    # ---------------------------------------------------------------- tests
    def test_state_shape(self):
        code, s, _ = self.call("GET", "/api/state")
        self.assertEqual(code, 200)
        for k in ("t", "mode", "link", "estop", "joints", "target", "pose", "gesture", "can", "xo", "voice", "system"):
            self.assertIn(k, s)
        self.assertEqual(s["mode"], "sim")
        self.assertEqual(sorted(s["joints"]), ["B", "E", "G", "S", "W"])

    def test_static_and_traversal(self):
        code, _, _ = self.call("GET", "/")
        self.assertIn(code, (200, 404))  # 404 if the frontend is not built yet
        for p in ("/../server.py", "/..%2fserver.py", "/%2e%2e/server.py", "/..\\server.py"):
            code, _, _ = self.call("GET", p)
            self.assertIn(code, (403, 404), p)

    def test_joints_clamp_and_limit(self):
        code, s, _ = self.call("POST", "/api/arm/joints", {"B": 400, "S": -50})
        self.assertEqual(code, 200)
        self.assertEqual(s["target"]["B"], 180)
        self.assertEqual(s["target"]["S"], 0)
        self.assertLessEqual(abs(s["joints"]["B"] - 90), 8)
        self.assertLessEqual(abs(s["joints"]["S"] - 90), 8)
        s = self.wait_for(lambda s: s["joints"]["B"] == 180 and s["joints"]["S"] == 0)
        self.assertEqual(s["pose"], "custom")
        self.assertEqual(self.call("POST", "/api/arm/joints", {"X": 1})[0], 400)
        self.assertEqual(self.call("POST", "/api/arm/joints", {"B": "abc"})[0], 400)

    def test_poses(self):
        self.assertEqual(self.call("POST", "/api/arm/pose", {"name": "up"})[0], 200)
        self.wait_for(lambda s: s["pose"] == "up")
        self.assertEqual(self.call("POST", "/api/arm/pose", {"name": "open"})[0], 200)
        self.wait_for(lambda s: s["joints"]["G"] == sim.GRIP_OPEN)
        self.assertEqual(self.call("POST", "/api/arm/pose", {"name": "close"})[0], 200)
        self.wait_for(lambda s: s["joints"]["G"] == sim.GRIP_CLOSED)
        self.assertEqual(self.call("POST", "/api/arm/pose", {"name": "nope"})[0], 400)

    def test_gestures_end_at_rest(self):
        for name in sim.GESTURES:
            code, s, _ = self.call("POST", "/api/arm/gesture", {"name": name})
            self.assertEqual(code, 200, name)
            self.assertEqual(s["gesture"], name)
            self.wait_for(lambda s: s["gesture"] is None, timeout=25)
            s = self.wait_for(lambda s: s["pose"] == "rest")
        self.assertEqual(self.call("POST", "/api/arm/gesture", {"name": "moonwalk"})[0], 400)

    def test_estop_resume(self):
        self.call("POST", "/api/arm/gesture", {"name": "dance"})
        time.sleep(0.3)
        code, s, _ = self.call("POST", "/api/stop", {})
        self.assertEqual(code, 200)
        self.assertTrue(s["estop"])
        self.assertEqual(s["target"], s["joints"])
        self.assertIsNone(s["gesture"])
        frozen = self.call("GET", "/api/state")[1]["joints"]
        time.sleep(0.3)
        self.assertEqual(self.call("GET", "/api/state")[1]["joints"], frozen)
        self.assertEqual(self.call("POST", "/api/arm/joints", {"B": 10})[0], 409)
        self.assertEqual(self.call("POST", "/api/arm/gesture", {"name": "wave"})[0], 409)
        code, s, _ = self.call("POST", "/api/resume", {})
        self.assertFalse(s["estop"])
        self.assertEqual(self.call("POST", "/api/arm/joints", {"B": 100})[0], 200)

    def test_voice(self):
        cases = {"hello there": "wave", "please nod": "nod", "no way": "shake_no", "take a bow": "bow",
                 "point at it": "point", "shrug": "shrug", "i am sad": "sulk", "let us dance": "dance"}
        for text, g in cases.items():
            code, r, _ = self.call("POST", "/api/voice/say", {"text": text})
            self.assertEqual(code, 200)
            self.assertTrue(r["reply"])
            self.assertEqual(self.call("GET", "/api/state")[1]["gesture"], g, text)
            self.call("POST", "/api/stop", {})
            self.call("POST", "/api/resume", {})
        code, r, _ = self.call("POST", "/api/voice/say", {"text": "hold the can"})
        self.wait_for(lambda s: s["joints"]["G"] == sim.GRIP_CLOSED)
        self.call("POST", "/api/voice/say", {"text": "let go"})
        s = self.wait_for(lambda s: s["joints"]["G"] == sim.GRIP_OPEN)
        self.assertEqual(s["voice"]["last_heard"], "let go")
        self.assertEqual(self.call("POST", "/api/voice/say", {"text": ""})[0], 400)
        code, r, _ = self.call("POST", "/api/voice/say", {"text": "blorp"})
        self.assertEqual(code, 200)
        self.assertEqual(self.call("POST", "/api/voice/listen", {"on": True})[1]["listening"], True)
        self.assertTrue(self.call("GET", "/api/state")[1]["voice"]["listening"])
        self.assertEqual(self.call("POST", "/api/voice/listen", {"on": False})[1]["listening"], False)

    def test_vision(self):
        code, v, _ = self.call("GET", "/api/vision")
        self.assertEqual(code, 200)
        self.assertIn("can", v)
        self.assertIn("xo", v)
        self.assertTrue(v["detections"][0]["label"])
        self.assertEqual(len(v["detections"][0]["box"]), 4)

    def test_snapshot_and_mjpeg(self):
        code, raw, ct = self.call("GET", "/api/snapshot.jpg")
        self.assertEqual(code, 200)
        self.assertEqual(ct, "image/jpeg")
        self.assertEqual(raw[:2], b"\xff\xd8")
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", "/api/camera.mjpg")
        r = c.getresponse()
        self.assertIn("multipart/x-mixed-replace", r.getheader("Content-Type"))
        chunk = r.read(2000)
        self.assertIn(b"--frame", chunk)
        c.close()

    def test_xo_game(self):
        code, g, _ = self.call("POST", "/api/xo/new", {"human": "X"})
        self.assertEqual(code, 200)
        self.assertEqual(g["board"], [""] * 9)
        self.assertEqual(self.call("POST", "/api/xo/move", {"cell": 9})[0], 400)
        for _ in range(9):
            g = self.call("GET", "/api/xo")[1]
            if g["winner"]:
                break
            cell = next(i for i, c in enumerate(g["board"]) if not c)
            code, g, _ = self.call("POST", "/api/xo/move", {"cell": cell})
            self.assertEqual(code, 200)
            if not g["winner"]:
                self.assertEqual(self.call("POST", "/api/xo/move", {"cell": cell})[0], 400)
        self.assertIn(g["winner"], ("O", "draw"))  # perfect opponent never loses
        self.assertNotEqual(g["winner"], "X")
        self.assertEqual(self.call("POST", "/api/xo/move", {"cell": 0})[0], 400)
        # human plays O: robot opens
        g = self.call("POST", "/api/xo/new", {"human": "O"})[1]
        self.assertEqual(g["board"].count("X"), 1)
        self.assertEqual(g["next"], "O")
        self.assertEqual(self.call("POST", "/api/xo/new", {"human": "Z"})[0], 400)

    def test_minimax_blocks_and_wins(self):
        self.assertEqual(sim.xo_best_move(["X", "X", "", "O", "O", "", "", "", ""], "X"), 2)
        self.assertEqual(sim.xo_best_move(["X", "X", "", "", "O", "", "", "", ""], "O"), 2)

    def test_pick(self):
        code, p, _ = self.call("POST", "/api/pick/plan", {})
        self.assertEqual(code, 200)
        self.assertTrue(p["ok"])
        self.assertGreaterEqual(len(p["steps"]), 3)
        for st in p["steps"]:
            self.assertEqual(len(st["pose"]), 5)
            self.assertTrue(all(0 <= a <= 180 for a in st["pose"]))
        self.assertEqual(self.call("POST", "/api/pick/run", {})[0], 400)
        self.assertEqual(self.call("POST", "/api/pick/run", {"confirm": False})[0], 400)
        self.assertEqual(self.call("POST", "/api/pick/run", {"confirm": True})[0], 200)
        self.wait_for(lambda s: s["gesture"] == "pick" or s["joints"]["G"] != 60)
        self.assertEqual(self.call("POST", "/api/pick/home", {})[0], 200)
        self.wait_for(lambda s: s["pose"] == "rest" and s["gesture"] is None, timeout=25)

    def test_system(self):
        code, s, _ = self.call("GET", "/api/system")
        self.assertEqual(code, 200)
        self.assertTrue(s["subsystems"])
        self.assertTrue(s["commits"])
        self.assertTrue(s["branches"])
        self.assertIn("merged", s["branches"][0])
        self.assertIn("hash", s["commits"][0])

    def test_errors(self):
        code, e, _ = self.call("GET", "/api/nope")
        self.assertEqual(code, 404)
        self.assertIn("error", e)
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("POST", "/api/arm/joints", b"{not json", {"Content-Type": "application/json"})
        r = c.getresponse()
        self.assertEqual(r.status, 400)
        r.read()
        c.close()

    def test_sse(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", "/api/events")
        r = c.getresponse()
        self.assertEqual(r.status, 200)
        self.assertIn("text/event-stream", r.getheader("Content-Type"))
        first = b""
        while b"\n\n" not in first:
            first += r.read(1)
        text = first.decode()
        self.assertTrue(text.startswith("event: state"))
        data = json.loads(text.split("data: ", 1)[1])
        self.assertIn("joints", data)
        self.call("POST", "/api/arm/pose", {"name": "up"})
        buf = b""
        end = time.time() + 5
        while b"event: log" not in buf and time.time() < end:
            buf += r.read(64)
        self.assertIn(b"event: log", buf)
        c.close()  # abrupt client disconnect must not break the server
        time.sleep(0.4)
        self.assertEqual(self.call("GET", "/api/state")[0], 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
