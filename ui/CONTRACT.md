# MIRROR-BOT Control Deck: shared contract

A browser dashboard for the robot. Python stdlib backend (no new pip installs), vanilla
HTML/CSS/JS frontend (no CDN, no build step, works offline). Everything lives in `ui/`.

Run: `python ui/server.py` (simulation mode, default) or `python ui/server.py --port COM13 --camera 1`
(real hardware). Open http://127.0.0.1:8750

## Safety rules (every agent)
- NEVER open COM13 or any serial port, never move the real arm, never open the camera while testing.
  Test only in simulation (`--sim`, the default). Hardware runs only when the user starts it.
- Do not run git commands that commit, push, merge or stash. Do not touch files outside your ownership.
- The follower firmware protocol (for context): USB serial 115200, line `B:90 S:90 E:90 W:90 G:120\n`
  (logical angles 0-180, replies `OK` or `ERR`). Typed words: fold, up, open, close, stop, and gestures
  wave nod shake_no bow point shrug sulk dance. Rest pose (L shape) = B90 S90 E90 W90 G60 (gripper 60).

## File ownership
| File | Owner |
|---|---|
| `ui/server.py`, `ui/sim.py`, `ui/test_server.py` | backend agent |
| `ui/static/index.html`, `base.css`, `app.js` | shell agent |
| `ui/static/arm.js`, `arm.css` | arm agent |
| `ui/static/vision.js`, `vision.css` | vision agent |
| `ui/static/voice.js`, `voice.css`, `system.js`, `system.css` | voice and system agent |

## HTML mount points (shell agent creates, panel agents fill)
`<section id="panel-arm">`, `#panel-vision`, `#panel-voice`, `#panel-system`, plus `#topbar`, `#toasts`,
`#estop` (global emergency stop button, always visible). Each panel script exports nothing; it runs on
`DOMContentLoaded`, finds its section, builds its own DOM inside it and listens for `window` event
`mirror:state` (detail = state object, below). The shell loads, in order: base.css, arm.css, vision.css,
voice.css, system.css, then app.js, arm.js, vision.js, voice.js, system.js (all `defer`).

`app.js` exposes `window.MIRROR = { api(path, body?) -> Promise<json>, toast(msg, kind), state }`
(`kind` = info | ok | warn | err). `api` does GET when no body, POST JSON otherwise, and rejects with
`Error(message)` on non-2xx.

## Design tokens (CSS variables defined in base.css, used by every panel, never hard-code colours)
`--bg:#0b0d10; --surface:#12161b; --surface-2:#1a2027; --line:#262e37; --text:#e8ecef; --muted:#8a96a3;
--accent:#ff5a36 (mirror orange); --accent-2:#3de0d0 (cyan); --ok:#4ade80; --warn:#fbbf24; --err:#ff4d6d;
--radius:14px; --radius-sm:8px; --gap:16px; --font:"Inter","Segoe UI",system-ui,sans-serif;
--mono:ui-monospace,"Cascadia Code",Consolas,monospace; --glow:0 0 24px color-mix(in srgb,var(--accent) 35%,transparent)`.
Panels are cards: `background:var(--surface); border:1px solid var(--line); border-radius:var(--radius)`.
Class names are prefixed per panel (`arm-`, `vis-`, `voc-`, `sys-`) so the CSS files never collide.
Persona: the robot is MIRROR, sarcastic and rude in micro-copy (empty states, toasts), never in errors that
matter (safety messages stay clear). Layout is a responsive 12-column grid; works from 360 px to 4K;
respects `prefers-reduced-motion`; keyboard accessible with visible focus rings; contrast AA.

## API (JSON, all under the same origin)
State object (`GET /api/state`, also pushed on SSE):
```json
{ "t": 1730000000.1, "mode": "sim|live", "link": "ok|lost|sim", "estop": false,
  "joints": {"B":90,"S":90,"E":90,"W":90,"G":60},          // logical angles
  "target": {"B":90,"S":90,"E":90,"W":90,"G":60},
  "pose": "rest|up|fold|custom", "gesture": null,           // gesture name while playing
  "can": {"found":true,"u":335,"v":280,"x":0.0,"y":14.2,"calibrated":true},
  "xo": {"board":["","X","","O","","","","",""],"next":"X","winner":null,"thinking":false},
  "voice": {"listening":false,"level":0.0,"last_heard":"","last_reply":""},
  "system": {"cpu":12.0,"fps":28.4,"latency_ms":9,"uptime_s":123} }
```
- `GET /api/events`  Server-Sent Events: `event: state` (state object, 10 Hz) and `event: log`
  (`{"t":..,"level":"info|warn|err|robot","text":".."}`).
- `GET /api/camera.mjpg` multipart MJPEG (sim mode: generated animated test card with a drawn can).
- `GET /api/snapshot.jpg` one JPEG.
- `POST /api/arm/joints` `{"B":..,"S":..,"E":..,"W":..,"G":..}` any subset; server clamps to 0-180 and
  limits each joint to 8 degrees per call (it moves toward the target in steps). Returns state.
- `POST /api/arm/pose` `{"name":"rest|up|fold|open|close"}`.
- `POST /api/arm/gesture` `{"name":"wave|nod|shake_no|bow|point|shrug|sulk|dance"}`.
- `POST /api/stop` emergency stop: freezes target = current, `estop:true`. `POST /api/resume` clears it.
- `POST /api/voice/say` `{"text":".."}` simulated voice command (sim) or forwarded to the app (live);
  returns `{"reply":".."}` using the same keyword rules as the laptop app (wave, nod, hold the can, ...).
  `POST /api/voice/listen` `{"on":true|false}`.
- `GET /api/vision` the `can` and `xo` parts of state plus `detections:[{label,score,box:[x,y,w,h]}]`.
- `POST /api/xo/new` `{"human":"X|O"}`; `POST /api/xo/move` `{"cell":0-8}` (human move, server answers with
  minimax); `GET /api/xo`.
- `POST /api/pick/plan` -> `{"ok":true,"steps":[{"name":"hover","pose":[B,S,E,W,G]},...],"reason":""}`;
  `POST /api/pick/run` requires `{"confirm":true}` else 400; `POST /api/pick/home`.
- `GET /api/system` -> `{"subsystems":[{"name":"Leader arm","status":"ok|warn|off","detail":".."},...],
  "branches":[{"name":"Follower_ARM","merged":true},...],"commits":[{"hash":"2b1b803","msg":"..","t":..}]}`
  (server reads real `git log` / branch list when git is available, falls back to static sample data).
- Errors: JSON `{"error":".."}` with 4xx. All handlers must work with no hardware attached.

## Definition of done (each agent)
Self-check by reading your files back; JS must parse (`node --check file.js` if node exists);
Python must pass `python -m py_compile`; the backend agent also writes `ui/test_server.py` (stdlib
unittest, starts the server on a random port in sim mode and hits every endpoint). Report in under 150
words: files written, anything the other agents must know, anything you could not verify.
