"""Simple window to drive the arm and calibrate the XO pick-up (and squares), then hardcode it.

    python xo_calibrate.py --port COM13      real arm (xo_squares sketch on the ESP32)
    python xo_calibrate.py --dry             simulated arm, just try the window

Close the Arduino serial monitor first. Move the arm with the sliders / - + buttons (or the
arrow keys: Left/Right = selected joint -/+, Up/Down = previous/next joint), then press a Save button.
  Save PICKUP : the open gripper is around the X piece, low enough to grip it.
  Save LIFT   : the arm is straight up above the pose you saved last (travel height).
  Grip OPEN / CLOSED : the gripper as it is now (closed = holding a piece).
  squares 1-9 : the gripper is over that square, low enough to let the piece go.
  Test        : the real fetch-and-place to a square.
  Write to firmware : puts everything into xo_squares.ino (between the GENERATED POSES markers).
                      Upload the sketch again afterwards.
Everything is also kept in xo_hardcoded_poses.json next to this file.
"""
import argparse
import json
import queue
import re
import threading
import time
import tkinter as tk
from pathlib import Path

HERE = Path(__file__).resolve().parent
POSES_FILE = HERE / "xo_hardcoded_poses.json"
SKETCH = HERE.parent / "firmware" / "Follower_arm" / "arduino" / "xo_squares" / "xo_squares.ino"
NAMES = ["BASE", "SHOULDER", "ELBOW", "WRIST_PITCH", "WRIST_ROLL", "GRIPPER"]
HOME = [1998, 2471, 2780, 2780, 1358, 1667]
US_MIN, US_MAX = 500, 2900
SQ_NAMES = ["11", "12", "13", "21", "22", "23", "31", "32", "33"]


def us_to_deg(us):
    return max(0.0, min(180.0, (us / 5.43 - 102) * 180.0 / 410.0))


class Link:
    """Serial link to the sketch, used from one worker thread. Commands are lines; a command is
    done when the reply line contains `done` (or on timeout)."""

    def __init__(self, port, dry):
        self.dry, self.ser = dry, None
        self.pose = list(HOME)
        self.grip_open = self.grip_closed = 1667
        if not dry:
            import serial
            self.ser = serial.Serial()
            self.ser.port, self.ser.baudrate, self.ser.timeout = port, 115200, 0.2
            self.ser.dtr = self.ser.rts = False          # opening must not reset the board
            self.ser.open()
            time.sleep(0.5)

    def _parse(self, line):
        if line.startswith("Now at:"):
            vals = re.findall(r"=(\d+)us", line)
            if len(vals) == 6:
                self.pose = [int(v) for v in vals]

    def run(self, command, done=None, timeout=20):
        """Send one command; return the lines seen. Updates self.pose from 'Now at:' lines."""
        lines = []
        if self.dry:                                     # a pretend arm
            time.sleep(0.15)
            c = command.split()
            if c[0] == "j":
                self.pose[int(c[1])] = int(c[2])
            elif c[0] == "n":
                self.pose[int(c[1])] += int(c[2])
            elif c[0] == "h":
                self.pose = list(HOME)
            elif c[0] in ("o", "c"):
                self.pose[5] = self.grip_open if c[0] == "o" else self.grip_closed
            elif c[0] == "gopen":
                self.grip_open = self.pose[5]
            elif c[0] == "gclose":
                self.grip_closed = self.pose[5]
            elif c[0] == "pt":
                time.sleep(1.0)
                self.pose = list(HOME)
            elif c[0] == "p":
                time.sleep(1.0)
                self.pose = list(HOME)
            return ["(dry) " + command]
        self.ser.reset_input_buffer()
        self.ser.write((command + "\n").encode())
        end = time.time() + timeout
        while time.time() < end:
            line = self.ser.readline().decode("ascii", "replace").replace("\x00", "").strip()
            if not line:
                continue
            lines.append(line)
            self._parse(line)
            if "ERROR" in line or (done and done in line):
                break
            if not done and line.startswith("Now at:"):
                break
        return lines

    def refresh(self):
        if self.dry:
            return
        self.run("show")

    def close(self):
        if self.ser:
            self.ser.close()


def load_poses():
    try:
        data = json.loads(POSES_FILE.read_text())
    except Exception:
        data = {}
    data.setdefault("squares", {})
    data.setdefault("pick", None)
    data.setdefault("lift", None)
    data.setdefault("grip_open", None)
    data.setdefault("grip_closed", None)
    return data


def c_array(values):
    return "{" + ", ".join(str(int(v)) for v in values) + "}"


def generated_block(data):
    sq = data["squares"]
    pick, lift = data["pick"], data["lift"]
    rows = []
    for i in range(9):
        rows.append("  " + (c_array(sq[str(i)]) if str(i) in sq else "{0,0,0,0,0,0}"))
    return "\n".join([
        "// BEGIN GENERATED POSES  (written by laptop/xo_calibrate.py, \"Write to firmware\")",
        "// Hardcoded pick-up / lift / gripper / square poses. Used when the ESP32 flash holds nothing taught.",
        f"const bool HARDCODED_PICK_OK = {'true' if pick else 'false'};",
        f"const int  PICK_PULSES_US[NUM_CHANNELS] = {c_array(pick or [0] * 6)};",
        f"const bool HARDCODED_LIFT_OK = {'true' if lift else 'false'};",
        f"const int  LIFT_DELTA_US[NUM_CHANNELS]  = {c_array(lift or [0] * 6)};",
        f"const int  GRIP_OPEN_US   = {int(data['grip_open'] or 1667)};",
        f"const int  GRIP_CLOSED_US = {int(data['grip_closed'] or 1667)};",
        "const bool GEN_SQ_OK[9] = {" + ", ".join("true" if str(i) in sq else "false" for i in range(9)) + "};",
        "const int  GEN_SQ[9][NUM_CHANNELS] = {",
        ",\n".join(rows),
        "};",
        "// END GENERATED POSES",
    ])


def write_sketch(data):
    text = SKETCH.read_text(encoding="utf-8")
    pattern = re.compile(r"// BEGIN GENERATED POSES.*?// END GENERATED POSES", re.S)
    if not pattern.search(text):
        raise RuntimeError("markers not found in " + str(SKETCH))
    SKETCH.write_text(pattern.sub(lambda _m: generated_block(data), text, count=1), encoding="utf-8")


class App:
    def __init__(self, root, link):
        self.root, self.link = root, link
        self.data = load_poses()
        self.jobs = queue.Queue()
        self.sel = tk.IntVar(value=1)
        self.step = tk.IntVar(value=20)
        self.status = tk.StringVar(value="connecting...")
        self.test_sq = tk.StringVar(value="5")
        self.repeat = tk.StringVar(value="3")
        self.target = None                       # "pick" or 0..8: the position being re-calibrated
        self.target_btns = {}
        self.target_text = tk.StringVar(value="nothing selected")
        self.stop_flag = False
        self.sliders, self.readouts, self.save_btns = [], [], {}
        self.last_saved = None
        self.sending = False
        root.title("MIRROR - XO arm calibration")
        self.build()
        root.bind("<Left>", lambda e: self.nudge(self.sel.get(), -self.step.get()))
        root.bind("<Right>", lambda e: self.nudge(self.sel.get(), self.step.get()))
        root.bind("<Up>", lambda e: self.sel.set((self.sel.get() - 1) % 6))
        root.bind("<Down>", lambda e: self.sel.set((self.sel.get() + 1) % 6))
        threading.Thread(target=self.worker, daemon=True).start()
        self.job("refresh")
        self.tick()

    # ---------- window ----------
    def build(self):
        f = tk.Frame(self.root, padx=10, pady=8)
        f.pack()
        for ch, name in enumerate(NAMES):
            row = tk.Frame(f)
            row.pack(fill="x", pady=2)
            tk.Radiobutton(row, text=name, variable=self.sel, value=ch, width=12, anchor="w",
                           indicatoron=False).pack(side="left")
            tk.Button(row, text="-", width=3, command=lambda c=ch: self.nudge(c, -self.step.get())).pack(side="left")
            s = tk.Scale(row, from_=US_MIN, to=US_MAX, orient="horizontal", length=380, showvalue=False,
                         command=lambda v, c=ch: None)
            s.set(self.link.pose[ch])
            s.bind("<ButtonRelease-1>", lambda e, c=ch: self.job("move", c, self.sliders[c].get()))
            s.pack(side="left")
            self.sliders.append(s)
            tk.Button(row, text="+", width=3, command=lambda c=ch: self.nudge(c, self.step.get())).pack(side="left")
            r = tk.Label(row, text="", width=18, anchor="w", font=("Consolas", 9))
            r.pack(side="left")
            self.readouts.append(r)

        top = tk.Frame(f)
        top.pack(fill="x", pady=6)
        tk.Label(top, text="Step (us):").pack(side="left")
        for v in (5, 20, 50, 100):
            tk.Radiobutton(top, text=str(v), variable=self.step, value=v, indicatoron=False, width=4).pack(side="left")
        tk.Button(top, text="HOME", width=8, bg="#f4b183", command=lambda: self.job("home")).pack(side="left", padx=12)
        tk.Button(top, text="Open gripper", command=lambda: self.job("cmd", "o")).pack(side="left")
        tk.Button(top, text="Close gripper", command=lambda: self.job("cmd", "c")).pack(side="left", padx=4)

        box = tk.LabelFrame(f, text="Save what you see (green = saved)", padx=6, pady=6)
        box.pack(fill="x", pady=4)
        for key, text, cmd in (("pick", "Save PICKUP", self.save_pick), ("lift", "Save LIFT", self.save_lift),
                               ("grip_open", "Grip OPEN", self.save_gopen), ("grip_closed", "Grip CLOSED", self.save_gclose)):
            b = tk.Button(box, text=text, width=14, command=cmd)
            b.pack(side="left", padx=3)
            self.save_btns[key] = b
        grid = tk.Frame(box)
        grid.pack(side="left", padx=14)
        for i in range(9):
            b = tk.Button(grid, text=SQ_NAMES[i], width=4, command=lambda i=i: self.save_square(i))
            b.grid(row=i // 3, column=i % 3, padx=1, pady=1)
            self.save_btns["sq%d" % i] = b

        ed = tk.LabelFrame(f, text="Re-calibrate a saved position: pick it, the arm goes there and holds, adjust, Save to it", padx=6, pady=6)
        ed.pack(fill="x", pady=4)
        tk.Button(ed, text="PICKUP", width=9, command=lambda: self.select("pick")).pack(side="left", padx=3)
        self.target_btns["pick"] = ed.winfo_children()[-1]
        eg = tk.Frame(ed)
        eg.pack(side="left", padx=10)
        for i in range(9):
            b = tk.Button(eg, text=SQ_NAMES[i], width=4, command=lambda i=i: self.select(i))
            b.grid(row=i // 3, column=i % 3, padx=1, pady=1)
            self.target_btns[i] = b
        right = tk.Frame(ed)
        right.pack(side="left", padx=8)
        tk.Label(right, textvariable=self.target_text, font=("Segoe UI", 10, "bold"), fg="#1f4e79").pack(anchor="w")
        tk.Button(right, text="Save to selected", bg="#a9d18e", width=18, command=self.save_selected).pack(pady=3)
        tk.Button(right, text="Go there again", width=18, command=lambda: self.select(self.target)).pack()

        test = tk.Frame(f)
        test.pack(fill="x", pady=6)
        tk.Label(test, text="Test pick & place to square 1-9:").pack(side="left")
        tk.Spinbox(test, from_=1, to=9, width=3, textvariable=self.test_sq).pack(side="left", padx=4)
        tk.Button(test, text="Test", width=8, command=lambda: self.job("test", int(self.test_sq.get()))).pack(side="left")
        tk.Button(test, text="Write to firmware", bg="#a9d18e", command=self.write_fw).pack(side="right")

        pt = tk.LabelFrame(f, text="Pickup test: grab the piece, put it back, go home (adjust, Save PICKUP, test again)", padx=6, pady=6)
        pt.pack(fill="x", pady=4)
        tk.Label(pt, text="Repeat:").pack(side="left")
        tk.Spinbox(pt, from_=1, to=50, width=3, textvariable=self.repeat).pack(side="left", padx=4)
        tk.Button(pt, text="Pickup test", width=12, bg="#9dc3e6",
                  command=lambda: self.start_picktest()).pack(side="left", padx=6)
        tk.Button(pt, text="Stop repeating", command=lambda: setattr(self, "stop_flag", True)).pack(side="left")

        tk.Label(f, textvariable=self.status, anchor="w", fg="#1f4e79", wraplength=620, justify="left").pack(fill="x")
        self.paint()

    def paint(self):
        d = self.data
        for key in ("pick", "lift", "grip_open", "grip_closed"):
            self.save_btns[key].config(bg="#a9d18e" if d[key] else "SystemButtonFace")
        for i in range(9):
            self.save_btns["sq%d" % i].config(bg="#a9d18e" if str(i) in d["squares"] else "SystemButtonFace")

    def tick(self):
        """Keep sliders/readouts in step with the pose the arm reports."""
        for ch in range(6):
            us = self.link.pose[ch]
            self.readouts[ch].config(text=f"{us:4d} us  {us_to_deg(us):5.1f} deg")
            if not self.sending and abs(self.sliders[ch].get() - us) > 1:
                self.sliders[ch].set(us)
        self.root.after(200, self.tick)

    # ---------- jobs (one at a time, on the worker thread) ----------
    def job(self, *item):
        self.jobs.put(item)

    def nudge(self, ch, delta):
        us = max(US_MIN, min(US_MAX, self.link.pose[ch] + delta))
        self.job("move", ch, us)

    def worker(self):
        while True:
            kind, *a = self.jobs.get()
            self.sending = True
            try:
                if kind == "refresh":
                    self.link.refresh()
                    self.say("ready. Move the joints, then Save.")
                elif kind == "move":
                    self.link.run(f"j {a[0]} {a[1]}")
                elif kind == "home":
                    self.link.run("h", done="HOME reached", timeout=30)
                elif kind == "cmd":
                    self.link.run(a[0], done="reached")
                    self.link.refresh()
                elif kind == "goto":
                    key = a[0]
                    if key == "pick":
                        out = self.link.run("gp", done="PICK reached", timeout=40)
                    else:
                        out = self.link.run(str(key + 1), done="reached", timeout=40)
                    bad = [x for x in out if "ERROR" in x]
                    self.link.refresh()
                    name = "PICKUP" if key == "pick" else "square " + SQ_NAMES[key]
                    self.say(bad[0] if bad else "at %s. Adjust the joints, then press Save to selected." % name)
                elif kind == "picktest":
                    n = a[0]
                    for k in range(1, n + 1):
                        if self.stop_flag:
                            self.say("stopped after %d pickup test(s)." % (k - 1))
                            break
                        self.say("pickup test %d of %d ..." % (k, n))
                        out = self.link.run("pt", done="PICKTEST", timeout=120)
                        bad = [x for x in out if "ERROR" in x]
                        if bad:
                            self.say(bad[0])
                            break
                    else:
                        self.say("pickup test finished (%d). Not right? Adjust, Save PICKUP, run it again." % n)
                    self.link.refresh()
                elif kind == "test":
                    self.say(f"testing pick & place to square {SQ_NAMES[a[0] - 1]} ...")
                    out = self.link.run(f"p {a[0]}", done="PLACED", timeout=120)
                    bad = [x for x in out if "ERROR" in x]
                    self.say(bad[0] if bad else f"placed at {SQ_NAMES[a[0] - 1]}. Good? Otherwise fix and Save again.")
                    self.link.refresh()
                elif kind == "save":
                    a[0]()
            except Exception as exc:                     # a pulled cable, a closed port
                self.say("ERROR: " + str(exc))
            finally:
                self.sending = self.jobs.qsize() > 0

    def select(self, key):
        """Choose a saved position and send the arm to it (it stays there until you move it)."""
        if key is None:
            self.status.set("choose PICKUP or a square first.")
            return
        self.target = key
        name = "PICKUP" if key == "pick" else "square " + SQ_NAMES[key]
        for k, b in self.target_btns.items():
            b.config(bg="#ffd966" if k == key else "SystemButtonFace")
        self.target_text.set("editing: " + name)
        self.job("goto", key)

    def save_selected(self):
        if self.target is None:
            self.status.set("choose PICKUP or a square first, adjust the arm, then Save to selected.")
        elif self.target == "pick":
            self.save_pick()
        else:
            self.save_square(self.target)

    def start_picktest(self):
        try:
            n = max(1, min(50, int(self.repeat.get())))
        except ValueError:
            n = 1
        self.stop_flag = False
        self.job("picktest", n)

    def say(self, text):
        self.root.after(0, lambda: self.status.set(text))

    def store(self):
        POSES_FILE.write_text(json.dumps(self.data, indent=1))
        self.root.after(0, self.paint)

    def now(self):
        self.link.refresh()
        return list(self.link.pose)

    # ---------- saving ----------
    def save_pick(self):
        def go():
            p = self.now()
            self.link.run("teach pick 1", done="TAUGHT")
            self.data["pick"], self.last_saved = p, p
            self.store()
            self.say(f"PICKUP saved: {p}")
        self.job("save", go)

    def save_square(self, i):
        def go():
            p = self.now()
            self.link.run(f"teach {i + 1}", done="TAUGHT")
            self.data["squares"][str(i)] = p
            self.last_saved = p
            self.store()
            self.say(f"square {SQ_NAMES[i]} saved: {p}")
        self.job("save", go)

    def save_lift(self):
        def go():
            if self.last_saved is None:
                self.say("Save the PICKUP (or a square) first, lift the arm straight up, then Save LIFT.")
                return
            p = self.now()
            self.link.run("teach lift", done="TAUGHT")
            self.data["lift"] = [0] + [p[k] - self.last_saved[k] for k in (1, 2, 3)] + [0, 0]
            self.store()
            self.say(f"LIFT saved: shoulder {self.data['lift'][1]:+d} elbow {self.data['lift'][2]:+d} wrist {self.data['lift'][3]:+d}")
        self.job("save", go)

    def save_gopen(self):
        def go():
            p = self.now()
            self.link.run("gopen", done="gripper open=")
            self.data["grip_open"] = p[5]
            self.store()
            self.say(f"gripper OPEN = {p[5]} us")
        self.job("save", go)

    def save_gclose(self):
        def go():
            p = self.now()
            self.link.run("gclose", done="gripper open=")
            self.data["grip_closed"] = p[5]
            self.store()
            self.say(f"gripper CLOSED = {p[5]} us")
        self.job("save", go)

    def write_fw(self):
        d = self.data
        missing = [n for n, v in (("PICKUP", d["pick"]), ("LIFT", d["lift"]), ("grip OPEN", d["grip_open"]),
                                  ("grip CLOSED", d["grip_closed"])) if not v]
        try:
            write_sketch(d)
        except Exception as exc:
            self.status.set("could not write the sketch: " + str(exc))
            return
        self.status.set("written to " + SKETCH.name + ". Upload it to the ESP32 now."
                        + (("  (still missing: " + ", ".join(missing) + ")") if missing else ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", help="the arm's serial port, e.g. COM13")
    ap.add_argument("--dry", action="store_true", help="simulated arm")
    args = ap.parse_args()
    if not args.port and not args.dry:
        ap.error("give --port COM13 (or --dry)")
    link = Link(args.port, args.dry)
    root = tk.Tk()
    App(root, link)
    try:
        root.mainloop()
    finally:
        link.close()


if __name__ == "__main__":
    main()
