"""MIRROR-BOT Control Deck backend (stdlib only).

Usage:
    python ui/server.py                       # simulation (default)
    python ui/server.py --port COM13 --camera 1   # real hardware
"""
import argparse
import json
import mimetypes
import os
import queue
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sim  # noqa: E402
from sim import BadRequest, Conflict, JOINTS, Robot  # noqa: E402

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
REPO = os.path.dirname(HERE)

mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("application/json", ".json")


# ------------------------------------------------------------------ live robot

class LiveRobot(Robot):
    """Real follower arm over USB serial. Only constructed with --port."""

    mode = "live"

    def __init__(self, port, camera=None):
        super().__init__()
        self.port_name = port
        self.ser = None
        self.link = "lost"
        self._fails = 0
        self._cap = None
        self._cam_frame = None
        self._camera_idx = camera

    def connect(self):
        import serial  # pyserial, only needed for live mode
        ser = serial.Serial()
        ser.port = self.port_name
        ser.baudrate = 115200
        ser.timeout = 0.25
        ser.write_timeout = 0.5
        ser.dtr = False   # set BEFORE open so the board is not reset
        ser.rts = False
        ser.open()
        self.ser = ser
        self.link = "ok"
        self.log("info", "serial open on %s" % self.port_name)
        if self._camera_idx is not None and cv2 is not None:
            self._cap = cv2.VideoCapture(self._camera_idx)
            threading.Thread(target=self._grab, daemon=True, name="camera").start()

    def _grab(self):
        while not self._stop.is_set():
            ok, img = self._cap.read()
            if not ok:
                time.sleep(0.2)
                continue
            ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])
            if ok:
                self._cam_frame = buf.tobytes()

    def frame_jpeg(self):
        return self._cam_frame or super().frame_jpeg()

    def _output(self, joints):
        """Send one B:.. line and read OK/ERR. Called from the tick thread under lock."""
        if not self.ser:
            return
        line = "B:%d S:%d E:%d W:%d G:%d\n" % tuple(int(joints[k]) for k in JOINTS)
        t0 = time.time()
        try:
            self.ser.write(line.encode("ascii"))
            reply = self.ser.readline().decode("ascii", "ignore").strip()
        except Exception as e:
            self._fails += 1
            self.link = "lost"
            self.log("err", "serial error: %s" % e)
            return
        self.latency_ms = int((time.time() - t0) * 1000)
        if reply.startswith("OK"):
            self._fails = 0
            self.link = "ok"
        elif reply.startswith("ERR"):
            self.log("warn", "firmware replied ERR to %s" % line.strip())
        else:
            self._fails += 1
            if self._fails >= 5:
                self.link = "lost"

    def shutdown(self):
        super().shutdown()
        try:
            if self.ser:
                self.ser.close()
            if self._cap:
                self._cap.release()
        except Exception:
            pass


# ------------------------------------------------------------------ git info

_git_cache = {"t": 0, "data": None}

SAMPLE_BRANCHES = [{"name": n, "merged": True} for n in
                   ("Follower_ARM", "Leader_ARM", "Raspi", "Raspi_Dev", "Rover_ESP32", "Rover_ESP32_Dev")]
SAMPLE_COMMITS = [{"hash": "2b1b803", "msg": "Merge origin/Rover_ESP32 into integration", "t": 0},
                  {"hash": "5d21013", "msg": "Merge origin/Rover_ESP32_Dev into integration", "t": 0}]


def _git(*args):
    r = subprocess.run(["git", "-C", REPO] + list(args), capture_output=True, text=True,
                       timeout=3, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip())
    return r.stdout


def _branch_names(out):
    names = []
    for ln in out.splitlines():
        ln = ln.strip()
        if not ln or "->" in ln:
            continue
        names.append(ln)
    return names


def git_info():
    now = time.time()
    if _git_cache["data"] and now - _git_cache["t"] < 10:
        return _git_cache["data"]
    branches, commits = SAMPLE_BRANCHES, SAMPLE_COMMITS
    try:
        out = _git("log", "-8", "--format=%h%x1f%s%x1f%ct")
        cs = []
        for ln in out.splitlines():
            p = ln.split("\x1f")
            if len(p) == 3:
                cs.append({"hash": p[0], "msg": p[1], "t": int(p[2])})
        if cs:
            commits = cs
        allb = _branch_names(_git("branch", "-r"))
        try:
            merged = set(_branch_names(_git("branch", "-r", "--merged", "integration")))
        except Exception:
            merged = set()
        if allb:
            branches = [{"name": b.split("/", 1)[1] if "/" in b else b, "merged": b in merged}
                        for b in allb]
    except Exception:
        pass
    data = {"branches": branches, "commits": commits}
    _git_cache.update(t=now, data=data)
    return data


# ------------------------------------------------------------------ HTTP

class Handler(BaseHTTPRequestHandler):
    server_version = "MirrorDeck/1.0"
    robot = None  # set by make_server via subclass

    def log_message(self, fmt, *args):
        pass

    # -- helpers
    def _send(self, code, body, ctype="application/json", extra=None):
        if not isinstance(body, (bytes, bytearray)):
            body = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _err(self, code, msg):
        self._send(code, {"error": msg})

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            return {}
        if n > 1 << 20:
            raise BadRequest("body too large")
        raw = self.rfile.read(n)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            raise BadRequest("invalid JSON")

    # -- routing
    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def _dispatch(self, method):
        path = self.path.split("?", 1)[0]
        try:
            if path.startswith("/api/"):
                self._api(method, path)
            elif method == "GET":
                self._static(path)
            else:
                self._err(405, "method not allowed")
        except BadRequest as e:
            self._safe_err(400, str(e))
        except Conflict as e:
            self._safe_err(409, str(e))
        except (BrokenPipeError, ConnectionError, OSError):
            pass
        except Exception as e:
            self._safe_err(500, "internal error: %s" % e)

    def _safe_err(self, code, msg):
        try:
            self._err(code, msg)
        except Exception:
            pass

    def _api(self, method, path):
        r = self.robot
        gets = {
            "/api/state": lambda: r.state(),
            "/api/vision": lambda: r.vision(),
            "/api/xo": lambda: r.xo_state(),
            "/api/system": lambda: self._system(),
        }
        if method == "GET":
            if path in gets:
                return self._send(200, gets[path]())
            if path == "/api/events":
                return self._sse()
            if path == "/api/camera.mjpg":
                return self._mjpeg()
            if path == "/api/snapshot.jpg":
                return self._send(200, r.frame_jpeg(), "image/jpeg")
            return self._err(404, "unknown endpoint")

        b = self._body()
        if not isinstance(b, dict):
            raise BadRequest("body must be a JSON object")
        if path == "/api/arm/joints":
            return self._send(200, r.set_joints(b))
        if path == "/api/arm/pose":
            return self._send(200, r.set_pose(b.get("name")))
        if path == "/api/arm/gesture":
            return self._send(200, r.play_gesture(b.get("name")))
        if path == "/api/stop":
            return self._send(200, r.emergency_stop())
        if path == "/api/resume":
            return self._send(200, r.resume())
        if path == "/api/voice/say":
            return self._send(200, r.voice_say(b.get("text")))
        if path == "/api/voice/listen":
            return self._send(200, r.voice_listen(b.get("on")))
        if path == "/api/xo/new":
            return self._send(200, r.xo_new(b.get("human", "X")))
        if path == "/api/xo/move":
            return self._send(200, r.xo_move(b.get("cell")))
        if path == "/api/pick/plan":
            return self._send(200, r.pick_plan())
        if path == "/api/pick/run":
            if b.get("confirm") is not True:
                raise BadRequest("confirm:true is required to run a pick")
            return self._send(200, r.pick_run())
        if path == "/api/pick/home":
            return self._send(200, r.pick_home())
        self._err(404, "unknown endpoint")

    def _system(self):
        g = git_info()
        return {"subsystems": self.robot.subsystems(), "branches": g["branches"], "commits": g["commits"]}

    # -- streaming
    def _sse(self):
        r = self.robot
        q = r.subscribe()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            while not self.server.stopping.is_set():
                out = "event: state\ndata: %s\n\n" % json.dumps(r.state())
                try:
                    while True:
                        ev = q.get_nowait()
                        out += "event: log\ndata: %s\n\n" % json.dumps(ev)
                except queue.Empty:
                    pass
                self.wfile.write(out.encode("utf-8"))
                self.wfile.flush()
                self.server.stopping.wait(0.1)
        except (BrokenPipeError, ConnectionError, OSError, ValueError):
            pass
        finally:
            r.unsubscribe(q)

    def _mjpeg(self):
        r = self.robot
        try:
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            while not self.server.stopping.is_set():
                jpg = r.frame_jpeg()
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                 + str(len(jpg)).encode() + b"\r\n\r\n" + jpg + b"\r\n")
                self.wfile.flush()
                self.server.stopping.wait(1 / 15)
        except (BrokenPipeError, ConnectionError, OSError, ValueError):
            pass

    # -- static files
    def _static(self, path):
        from urllib.parse import unquote
        rel = unquote(path).lstrip("/") or "index.html"
        if "\x00" in rel:
            return self._err(400, "bad path")
        full = os.path.realpath(os.path.join(STATIC, rel))
        root = os.path.realpath(STATIC)
        if full != root and not full.startswith(root + os.sep):
            return self._err(403, "forbidden")
        if os.path.isdir(full):
            full = os.path.join(full, "index.html")
        if not os.path.isfile(full):
            return self._err(404, "not found")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/json",):
            ctype += "; charset=utf-8"
        with open(full, "rb") as f:
            data = f.read()
        self._send(200, data, ctype)


class DeckServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr, handler, robot):
        super().__init__(addr, handler)
        self.robot = robot
        self.stopping = threading.Event()

    def close_all(self):
        self.stopping.set()
        self.shutdown()
        self.server_close()
        self.robot.shutdown()


def make_server(host="127.0.0.1", port=8750, robot=None):
    """Build (but do not start) a server. port=0 picks a free port."""
    robot = robot or Robot()
    handler = type("BoundHandler", (Handler,), {"robot": robot})
    srv = DeckServer((host, port), handler, robot)
    robot.start()
    return srv


def main():
    ap = argparse.ArgumentParser(description="MIRROR-BOT Control Deck")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--http-port", type=int, default=8750)
    ap.add_argument("--sim", action="store_true", help="simulation mode (default)")
    ap.add_argument("--port", help="serial port for live mode, e.g. COM13")
    ap.add_argument("--camera", type=int, help="camera index (live mode)")
    a = ap.parse_args()

    if a.port and not a.sim:
        robot = LiveRobot(a.port, a.camera)
        robot.connect()
    else:
        robot = Robot()
    srv = make_server(a.host, a.http_port, robot)
    print("MIRROR Control Deck (%s) on http://%s:%d" % (robot.mode, a.host, srv.server_address[1]))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.stopping.set()
        srv.server_close()
        robot.shutdown()


if __name__ == "__main__":
    main()
