#!/usr/bin/env python3
"""MIRROR control panel: a web page on THIS computer that sends commands to the Raspberry Pi.

    python control_panel.py                 # opens http://127.0.0.1:8765 in the browser
    python control_panel.py --pi 192.168.1.11 --pi-port 5050

The Pi must be running raspi_xo_server.py. Modes (one at a time, switching stops the previous one):
    Manual   buttons for home / mid / pickup / dance / each square
    XO game  starts xo_game.py here (camera + model); the arm is moved through the Pi
    Mirror   the Follower copies the Leader live
    Learn    mirror and record into motions/<name>.json (Stop saves it)
    Repeat   replay a saved motion
    Follow   two cameras (hand + side) drive the arm live, through the Pi
    Voice    a voice assistant that sends the same commands

Only the standard library is used. The page talks to this program, this program talks TCP to the Pi
(a browser cannot open a raw TCP connection by itself).
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import xo_pi_client as pi

HERE = Path(__file__).resolve().parent
ALLOWED = {"PING", "STATUS", "MOTIONS", "MODE", "HOME", "PICK", "MID", "SQ", "PLAY", "DANCE", "STOP", "SEQ",
           "PLAYAI", "AI", "ACC", "GESTURE", "POSE"}


class Panel:
    def __init__(self, host, port, web_port=8765):
        self.host, self.port, self.web_port = host, port, web_port
        self.procs = {"xo": None, "follow": None, "voice": None}   # programs started here (and only those)
        self.lock = threading.Lock()
        self.voice_log = []

    def ask(self, line, timeout=120):
        return pi.ask(self.host, self.port, line, timeout)

    def running(self, name):
        proc = self.procs.get(name)
        return proc is not None and proc.poll() is None

    def stop_proc(self, name):
        proc = self.procs.get(name)
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()
        self.procs[name] = None

    # kept for the older names
    def xo_running(self):
        return self.running("xo")

    def stop_xo(self):
        self.stop_proc("xo")

    def script(self, name):
        for folder in (HERE, HERE / "laptop", HERE.parent / "laptop"):
            if (folder / name).exists():
                return folder / name
        return None

    def xo_script(self):
        return self.script("xo_game.py")

    def command(self, line):
        verb = line.split()[0].upper() if line.split() else ""
        if verb not in ALLOWED:
            return "ERR command not allowed: " + verb
        with self.lock:
            if verb == "MODE" or verb == "STOP":     # any mode change or STOP ends the game / follow here too
                self.stop_proc("xo")
                self.stop_proc("follow")
        try:
            return self.ask(line)
        except OSError as error:
            return f"ERR cannot reach the Pi {self.host}:{self.port} ({error})"

    def _to_manual(self):
        try:
            reply = self.ask("MODE MANUAL", 30)
        except OSError as error:
            return f"ERR cannot reach the Pi ({error})"
        return reply

    def xo_action(self, action):
        with self.lock:
            if action == "stop":
                self.stop_proc("xo")
                return "OK XO game stopped"
            if self.running("xo"):
                return "OK XO game already running"
            script = self.xo_script()
            if script is None:
                return "ERR xo_game.py not found next to this file or in laptop/"
            self.stop_proc("follow")                  # one program at a time: they share the cameras
        reply = self._to_manual()
        if not reply.startswith("OK"):
            return reply
        with self.lock:
            self.procs["xo"] = subprocess.Popen([sys.executable, str(script), "--pi", self.host], cwd=str(script.parent))
        return "OK XO game started (its window opens on this computer)"

    def follow_action(self, body):
        """Start or stop follow_tracker.py: front camera -> hand, side camera -> arm. Only the Pi touches the Follower."""
        action = str(body.get("action", ""))
        with self.lock:
            if action == "stop":
                self.stop_proc("follow")
                stopped = True
            else:
                stopped = False
                if self.running("follow"):
                    return "OK follow already running"
                script = self.script("follow_tracker.py")
                if script is None:
                    return "ERR follow_tracker.py not found next to this file or in laptop/"
                self.stop_proc("xo")
        if stopped:
            self._to_manual()                         # the tracker could not say goodbye itself
            return "OK follow stopped, the arm holds its pose"
        cmd = [sys.executable, str(script), "--pi", self.host, "--pi-port", str(self.port)]
        for flag, key in (("--hand-cam", "hand_cam"), ("--side-cam", "side_cam")):
            try:
                index = int(body.get(key, -1))
            except (TypeError, ValueError):
                index = -1
            if index >= 0:
                cmd += [flag, str(index)]
        if "--hand-cam" not in cmd and "--side-cam" not in cmd:
            return "ERR pick at least one camera"
        cmd += ["--arm", "left" if body.get("arm") == "left" else "right"]
        if body.get("style") in ("reach", "puppet", "hands"):
            cmd += ["--style", body["style"]]
        if body.get("style", "hands") in ("hands", "reach") and "--hand-cam" not in cmd:
            return "ERR this style needs the front camera"
        reply = self._to_manual()
        if not reply.startswith("OK"):
            return reply
        with self.lock:
            self.procs["follow"] = subprocess.Popen(cmd, cwd=str(script.parent))
        return "OK follow started: a window opens; stand so the cameras see you, then press C to set your zero"

    def voice_action(self, body):
        action = str(body.get("action", ""))
        with self.lock:
            if action == "stop":
                self.stop_proc("voice")
                return "OK voice assistant stopped"
            if self.running("voice"):
                return "OK voice assistant already running"
            script = self.script("voice_assistant.py")
            if script is None:
                return "ERR voice_assistant.py not found next to this file or in laptop/"
            cmd = [sys.executable, str(script), "--panel", f"http://127.0.0.1:{self.web_port}"]
            if body.get("wake") is False:
                cmd.append("--no-wake")
            self.voice_log = []
            proc = subprocess.Popen(cmd, cwd=str(script.parent), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace",
                                    env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"})
            self.procs["voice"] = proc

            def pump():
                for line in proc.stdout:
                    line = line.rstrip()
                    if line and not any(k in line for k in ('huggingface', 'symlink', 'warnings.warn', 'HF_TOKEN', 'Developer Mode')):
                        self.voice_log = (self.voice_log + [line])[-12:]
            threading.Thread(target=pump, daemon=True).start()
        return "OK voice assistant starting (the first start loads the speech model, ~20 s)"

    def stop_all(self):
        for name in list(self.procs):
            self.stop_proc(name)

    def state(self):
        out = {"pi_host": f"{self.host}:{self.port}", "xo_running": self.running("xo"),
               "follow_running": self.running("follow"), "voice_running": self.running("voice"), "voice_log": self.voice_log[-8:]}
        try:
            reply = self.ask("STATUS", 10)
            out["status"] = json.loads(reply[3:]) if reply.startswith("OK ") else None
            out["error"] = None if out["status"] else reply
        except OSError as error:
            out["status"], out["error"] = None, f"cannot reach the Pi ({error})"
        return out


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>MIRROR control panel</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{--bg:#14161a;--card:#1d2026;--line:#2c313a;--text:#e8eaed;--dim:#8b93a1;--acc:#4da3ff;--ok:#3ecf8e;--bad:#ff5c5c}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 system-ui,Segoe UI,sans-serif}
header{display:flex;gap:14px;align-items:center;padding:14px 20px;border-bottom:1px solid var(--line);flex-wrap:wrap}
h1{font-size:18px;margin:0;margin-right:auto}
.pill{padding:3px 10px;border-radius:99px;border:1px solid var(--line);color:var(--dim);font-size:13px}
.pill.ok{color:var(--ok);border-color:var(--ok)}.pill.bad{color:var(--bad);border-color:var(--bad)}
main{max-width:980px;margin:0 auto;padding:18px;display:grid;gap:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px}
.card h2{font-size:13px;margin:0 0 10px;color:var(--dim);text-transform:uppercase;letter-spacing:.06em;font-weight:600}
.modes{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px}
button,select,input{font:inherit;color:var(--text);background:#262b33;border:1px solid var(--line);border-radius:8px;padding:9px 12px}
button{cursor:pointer}button:hover{border-color:var(--acc)}button:active{transform:translateY(1px)}
button.on{background:var(--acc);border-color:var(--acc);color:#08121f;font-weight:600}
button.stop{background:var(--bad);border-color:var(--bad);color:#fff;font-weight:700;width:100%;padding:14px;font-size:16px}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.grid{display:grid;grid-template-columns:repeat(3,64px);gap:6px}
.grid button{padding:14px 0}
#log{background:#101216;border:1px solid var(--line);border-radius:8px;padding:10px;height:150px;overflow:auto;font:13px/1.5 ui-monospace,Consolas,monospace;color:var(--dim);white-space:pre-wrap}
.hint{color:var(--dim);font-size:13px;margin-top:8px}
[hidden]{display:none!important}
</style></head><body>
<header><h1>MIRROR control panel</h1>
<span class="pill" id="pPi">Pi: ...</span><span class="pill" id="pFol">Follower: ...</span>
<span class="pill" id="pLead">Leader: ...</span><span class="pill" id="pMode">mode: ...</span></header>
<main>
<section class="card"><h2>Mode</h2>
<div class="modes">
<button data-mode="manual">Manual</button><button data-mode="xo">XO game</button>
<button data-mode="mirror">Mirror Leader</button><button data-mode="learn">Learn</button>
<button data-mode="repeat">Repeat</button><button data-mode="follow">Follow me</button></div>
<div class="hint">One mode at a time. Switching stops the previous one first; the arm holds its last pose.</div></section>

<section class="card" id="sManual"><h2>Manual</h2>
<div class="row"><button data-cmd="HOME">Home</button><button data-cmd="MID">Mid pose</button>
<button data-cmd="PICK">Pickup</button><button data-cmd="DANCE">Dance</button></div>
<div class="row" style="margin-top:10px"><span class="pill">moves</span>
<button data-cmd="GESTURE wave">Wave</button><button data-cmd="GESTURE nod">Nod</button><button data-cmd="GESTURE shake">Shake no</button>
<button data-cmd="GESTURE bow">Bow</button><button data-cmd="GESTURE shrug">Shrug</button><button data-cmd="GESTURE excited">Excited</button>
<button data-cmd="GESTURE fistbump">Fist bump</button><button data-cmd="GESTURE straight">Stand straight</button></div>
<div class="row" style="margin-top:8px"><button data-cmd="POSE SAVE straight">Save current pose as "stand straight"</button></div>
<div class="hint">To teach "stand straight": switch to Mirror, hold the Leader straight up, switch back, press the Save button above. Until then Stand straight refuses to move.</div>
<div class="row" style="margin-top:12px"><span class="pill">squares</span>
<button id="sqMove" class="on">Move over</button><button id="sqPlay">Place a piece</button></div>
<div class="grid" id="grid" style="margin-top:10px"></div></section>

<section class="card" id="sXo" hidden><h2>XO game</h2>
<div class="row"><button id="xoStart">Start game</button><button id="xoStop">Stop game</button>
<span class="pill" id="pXo">not running</span></div>
<div class="hint">The game window opens on this computer (camera and model). You are X; place a piece, then press SPACE in that window.</div></section>

<section class="card" id="sFollow" hidden><h2>Follow me: 3 motors per hand</h2>
<div class="row"><span class="pill">camera</span><input id="handCam" type="number" min="0" max="9" value="1" style="width:70px">
<button id="folStart">Start following</button><button id="folStop">Stop following</button>
<span class="pill" id="pFol2">not running</span></div>
<div class="hint"><b>LEFT hand</b> (green): slide left / right = base, twist = wrist roll, open hand / fist = gripper open / closed.<br>
<b>RIGHT hand</b> (orange): raise / lower = shoulder, push toward / pull from the camera = elbow, tilt fingers toward / away from the camera = wrist pitch.<br>
In its window: press <b>C</b> with both hands up and open (do this first), SPACE = pause, 1-6 = flip one joint's direction, Q = quit.
The window says if a hand is NOT SEEN. Keep the hands apart. The arm only moves through the Pi.</div></section>

<section class="card" id="sLearn" hidden><h2>Learn</h2>
<div class="row"><input id="learnName" placeholder="motion name, e.g. wave" size="22">
<button id="learnStart">Start recording</button><button id="learnStop">Stop and save</button></div>
<div class="hint">Move the Leader arm while recording. Names starting with xo_ are protected.</div></section>

<section class="card" id="sRepeat" hidden><h2>Repeat</h2>
<div class="row"><select id="motionSel"></select><button id="repStart">Play it</button></div></section>

<section class="card"><h2>Second ESP (accessory): 2 motors</h2>
<div class="row"><button id="acc1">Mode 1</button><button id="acc2">Mode 2</button><span class="pill" id="pAcc">no ESP</span></div>
<div class="row" style="margin-top:12px"><span class="pill" style="min-width:90px">Motor 0</span>
<input id="m0" type="range" min="0" max="180" value="30" style="flex:1;min-width:200px"><span class="pill" id="m0v" style="min-width:48px">30&deg;</span></div>
<div class="row" style="margin-top:8px"><span class="pill" style="min-width:90px">Motor 1</span>
<input id="m1" type="range" min="0" max="180" value="150" style="flex:1;min-width:200px"><span class="pill" id="m1v" style="min-width:48px">150&deg;</span></div>
<div class="row" style="margin-top:8px"><button id="mBoth">Move both now</button><button id="mMid">Both to 90&deg;</button>
<span class="hint" style="margin:0">Drag a slider and let go: that motor moves. Works in every mode.</span></div></section>

<section class="card"><h2>Voice assistant</h2>
<div class="row"><button id="vStart">Start listening</button><button id="vStop">Stop listening</button>
<label class="pill"><input type="checkbox" id="vWake" checked> say "mirror" first</label><span class="pill" id="pVoice">off</span></div>
<div id="vLog" class="hint" style="font-family:Consolas,monospace;white-space:pre-wrap;color:#e8eaed;min-height:1.4em"></div>
<details open class="hint"><summary><b>Everything you can say</b> (start with "mirror"; "stop" and "shut up" work alone)</summary>
<table style="width:100%;border-collapse:collapse;margin-top:6px;line-height:1.7">
<tr><td valign="top"><b>Moves</b></td><td>"home" &middot; "middle" &middot; "pick up" &middot; "dance" &middot; "square five" (1-9)<br>
"wave" / "say hi" / "hello" &middot; "nod" &middot; "shake your head" &middot; "bow" &middot; "shrug" &middot; "get excited" &middot; "fist bump" &middot; "stand straight"</td></tr>
<tr><td valign="top"><b>Follow</b></td><td>"follow me" (both hands, left and right, one camera) &middot; "follow my arm" (two cameras) &middot; "follow my hand" (one hand chases) &middot; "stop following"</td></tr>
<tr><td valign="top"><b>Modes</b></td><td>"mirror the leader" &middot; "play a game" &middot; "accessory one" / "accessory two" &middot; "learn wave" &middot; "repeat wave" &middot; "list motions" &middot; "status"</td></tr>
<tr><td valign="top"><b>Talk</b></td><td>"say &lt;anything&gt;" &middot; "who are you" &middot; "how are you" &middot; "tell me a joke" &middot; "what time is it" &middot; "I'm bored" &middot; "I love you" &middot; "are you smart" &middot; "thanks" &middot; "bye" ... or just chat, it answers anything (better with Ollama running)</td></tr>
<tr><td valign="top"><b>Stop</b></td><td>"stop" (stops everything, no wake word needed) &middot; "shut up" (silences it)</td></tr></table></details>
</section>

<section class="card"><button class="stop" id="stop">STOP EVERYTHING</button></section>
<section class="card"><h2>Log</h2><div id="log"></div></section>
</main>
<script>
const $=s=>document.querySelector(s);let placeMode=false,state={};
const log=t=>{const l=$('#log');l.textContent+=new Date().toLocaleTimeString()+'  '+t+'\\n';l.scrollTop=l.scrollHeight};
async function api(path,body){const r=await fetch(path,{method:body?'POST':'GET',headers:{'X-Panel':'1','Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});return r.json()}
async function cmd(line){log('> '+line);const r=await api('/api/cmd',{line});log(r.reply);refresh();return r.reply}
function show(mode){for(const [m,id] of [['manual','sManual'],['xo','sXo'],['follow','sFollow'],['learn','sLearn'],['repeat','sRepeat']])$('#'+id).hidden=(m!==mode);
 document.querySelectorAll('[data-mode]').forEach(b=>b.classList.toggle('on',b.dataset.mode===mode))}
let chosen='manual';
document.querySelectorAll('[data-mode]').forEach(b=>b.onclick=async()=>{const m=b.dataset.mode;chosen=m;show(m);
 if(m==='manual')await cmd('MODE MANUAL');
 if(m==='mirror')await cmd('MODE MIRROR');
 if(m==='follow'){return}
 if(m==='xo'){log('> start the XO game');const r=await api('/api/xo',{action:'start'});log(r.reply);refresh()}});
document.querySelectorAll('[data-cmd]').forEach(b=>b.onclick=()=>cmd(b.dataset.cmd));
for(let i=0;i<9;i++){const b=document.createElement('button');b.textContent=''+(Math.floor(i/3)+1)+(i%3+1);b.onclick=()=>cmd((placeMode?'PLAY ':'SQ ')+i);$('#grid').appendChild(b)}
$('#sqMove').onclick=()=>{placeMode=false;$('#sqMove').classList.add('on');$('#sqPlay').classList.remove('on')};
$('#sqPlay').onclick=()=>{placeMode=true;$('#sqPlay').classList.add('on');$('#sqMove').classList.remove('on')};
$('#xoStart').onclick=async()=>{const r=await api('/api/xo',{action:'start'});log(r.reply);refresh()};
$('#xoStop').onclick=async()=>{const r=await api('/api/xo',{action:'stop'});log(r.reply);refresh()};
$('#folStart').onclick=async()=>{const r=await api('/api/follow',{action:'start',hand_cam:+$('#handCam').value,style:'hands'});log(r.reply);refresh()};
$('#folStop').onclick=async()=>{const r=await api('/api/follow',{action:'stop'});log(r.reply);refresh()};
$('#vStart').onclick=async()=>{const r=await api('/api/voice',{action:'start',wake:$('#vWake').checked});log(r.reply);refresh()};
$('#vStop').onclick=async()=>{const r=await api('/api/voice',{action:'stop'});log(r.reply);refresh()};
$('#learnStart').onclick=()=>{const n=$('#learnName').value.trim();if(!n){log('type a name first');return}cmd('MODE LEARN '+n)};
$('#learnStop').onclick=()=>cmd('MODE MANUAL');
$('#repStart').onclick=()=>{const n=$('#motionSel').value;if(n)cmd('MODE REPEAT '+n)};
$('#stop').onclick=()=>cmd('STOP');
$('#acc1').onclick=()=>{cmd('ACC 1');setSliders(30,150)};$('#acc2').onclick=()=>{cmd('ACC 2');setSliders(150,45)};
let sliderBusy=false;
function setSliders(a,b){$('#m0').value=a;$('#m1').value=b;$('#m0v').textContent=a+'\u00b0';$('#m1v').textContent=b+'\u00b0'}
for(const [id,vid,idx] of [['#m0','#m0v',0],['#m1','#m1v',1]]){
 $(id).oninput=()=>{sliderBusy=true;$(vid).textContent=$(id).value+'\u00b0'};
 $(id).onchange=async()=>{await cmd('ACC SET '+(idx===0?$(id).value+' -':'- '+$(id).value));sliderBusy=false}}
$('#mBoth').onclick=()=>cmd('ACC SET '+$('#m0').value+' '+$('#m1').value);
$('#mMid').onclick=()=>{setSliders(90,90);cmd('ACC SET 90 90')};
function pill(id,text,cls){const e=$(id);e.textContent=text;e.className='pill '+(cls||'')}
async function refresh(){let s;try{s=await api('/api/state')}catch(e){pill('#pPi','panel offline','bad');return}
 state=s;const st=s.status;
 if(!st){pill('#pPi','Pi: '+(s.error||'no answer'),'bad');pill('#pFol','Follower: ?');pill('#pLead','Leader: ?');pill('#pMode','mode: ?');return}
 pill('#pPi','Pi: '+s.pi_host,'ok');
 pill('#pFol','Follower: '+(st.follower_ping?'reachable':'no ping'),st.follower_ping?'ok':'bad');
 const age=st.leader_age_s;pill('#pLead','Leader: '+(age===null?'no packets yet':(age<2?'live':age+' s ago')),age!==null&&age<2?'ok':'');
 const mode=s.xo_running?'xo game':s.follow_running?'follow me':st.mode+(st.name?' '+st.name:'');pill('#pMode','mode: '+mode);
 const acc=await api('/api/cmd',{line:'ACC'});let a=null;try{a=JSON.parse(acc.reply.slice(3))}catch(e){}
 if(a&&a.angles&&!sliderBusy&&a.angles[0]!==null)setSliders(a.angles[0],a.angles[1]);
 pill('#pAcc',a?(a.clients.length?('ESP connected, mode '+a.mode+(a.confirmed===a.mode?' confirmed':'')):'no ESP connected'):'not enabled on the Pi',a&&a.clients.length?'ok':'');
 pill('#pXo',s.xo_running?'running':'not running',s.xo_running?'ok':'');
 $('#vLog').textContent=s.voice_running?((s.voice_log||[]).join('\\n')||'starting... (the speech model takes ~20 s to load)'):'';
 pill('#pFol2',s.follow_running?'running':'not running',s.follow_running?'ok':'');pill('#pVoice',s.voice_running?'listening':'off',s.voice_running?'ok':'');
 const sel=$('#motionSel');const cur=sel.value;if(sel.options.length!==st.motions.length){sel.innerHTML='';st.motions.forEach(m=>{const o=document.createElement('option');o.textContent=m;sel.appendChild(o)});sel.value=cur}
 if(s.xo_running&&chosen!=='xo'){chosen='xo';show('xo')}
 if(s.follow_running&&chosen!=='follow'){chosen='follow';show('follow')}
 if(!s.xo_running&&!s.follow_running&&chosen!=='follow'&&st.mode!=='manual'&&st.mode!==chosen){chosen=st.mode;show(st.mode==='mirror'?'mirror':st.mode)}}
show('manual');refresh();setInterval(refresh,2000);
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    panel = None

    def log_message(self, *args):
        pass

    def send(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/":
            self.send(200, PAGE, "text/html")
        elif self.path == "/api/state":
            self.send(200, json.dumps(self.panel.state()))
        else:
            self.send(404, "{}")

    def do_POST(self):
        if self.headers.get("X-Panel") != "1":                 # a web page elsewhere cannot add this header
            return self.send(403, json.dumps({"reply": "ERR forbidden"}))
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        except ValueError:
            return self.send(400, json.dumps({"reply": "ERR bad request"}))
        if self.path == "/api/cmd":
            reply = self.panel.command(str(body.get("line", "")))
        elif self.path == "/api/follow":
            reply = self.panel.follow_action(body)
        elif self.path == "/api/voice":
            reply = self.panel.voice_action(body)
        elif self.path == "/api/xo":
            reply = self.panel.xo_action(str(body.get("action", "")))
        else:
            return self.send(404, "{}")
        print(f"{self.path} {body} -> {reply[:90]}", flush=True)
        self.send(200, json.dumps({"reply": reply}))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pi", default=pi.HOST, help="the Pi's address (default %(default)s)")
    ap.add_argument("--pi-port", type=int, default=pi.PORT)
    ap.add_argument("--web-port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    Handler.panel = Panel(args.pi, args.pi_port, args.web_port)
    server = ThreadingHTTPServer(("127.0.0.1", args.web_port), Handler)
    url = f"http://127.0.0.1:{args.web_port}"
    print(f"Control panel at {url}  ->  Pi {args.pi}:{args.pi_port}   (Ctrl+C to quit)", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        Handler.panel.stop_all()


if __name__ == "__main__":
    main()
