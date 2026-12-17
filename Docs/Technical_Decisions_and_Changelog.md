# MIRROR-BOT: technical decisions, protocols and change log

Everything decided, defined and changed in the project, from the first model to the current
`integration` branch. Each section opens with a one-line takeaway so it can be lifted straight
into a slide. A suggested slide outline is at the end (section 14).

Status labels used below: **verified** = tested on the real arm or by an automated test;
**built** = compiles / passes offline tests but not proven on hardware; **guess** = a working
assumption that is still open.

---

## 1. System at a glance

*Takeaway: a leader arm drives a follower arm; a laptop adds eyes, ears and a rude voice; a
Pi/Jetson coordinates.*

```
   Leader arm (ESP32, 6 encoders) --ESP-NOW--+
                                             v
   Laptop (hand tracking, voice, vision) --USB--> Follower ESP32 --I2C--> PCA9685 --> 6 servos
        |  ^                                      ^
        |  +-- Jetson TX2 (local AI: STT, LLM, TTS, camera)       Raspberry Pi (ROS 2: Teach / Replay)
        +----- Web dashboard (ui/) over HTTP/SSE
   Rover ESP32 (motors, encoders, IMU) <-- Pi
```

| Part | Hardware | Role |
|---|---|---|
| Leader arm | ESP32 + 6 encoders | reads joint angles, sends them (ESP-NOW) |
| Follower arm | ESP32 + PCA9685 + 6 x MG996R | applies angles to servos |
| Rover | ESP32, motors, wheel encoders, IMU | drive base (spec only in this repo) |
| Raspberry Pi | ROS 2 | Teach (record) and Replay, motion-mode coordination |
| Laptop | Windows, Python 3.11 venv | hand mirror, voice, vision, XO game, pick, dashboard |
| Jetson | TX2 4 GB, JetPack 4.6 (L4T R32.7.5), Ubuntu 18.04, Python 3.6 | local AI (planned) |
| Camera | USB webcam on a tripod | board reading, can detection, calibration |

---

## 2. Follower arm hardware map

*Takeaway: six servos on PCA9685 channels 0 to 5, in order from base to gripper.*

| Joint # | Name | Meaning | PCA9685 channel |
|---|---|---|---|
| 0 | B | base (rotation) | ch0 |
| 1 | S | shoulder | ch1 |
| 2 | E | elbow | ch2 |
| 3 | WB | wrist bend (pitch) | ch3 |
| 4 | WT | wrist twist (roll) | ch4 |
| 5 | G | gripper | ch5 |

- I2C: SDA 21, SCL 22, PCA9685 at 0x40. PWM 50 Hz.
- Pulse range: 600 us = servo 0 deg, 2400 us = servo 180 deg (linear; `angleToTicks`, 4096 ticks per period).
- Board: `esp32:esp32:esp32` (core 4.0.0). `arduino-cli` is inside the Arduino IDE install folder.
- Early in the project the wrist roll was left out of the laptop line (only five joints); the
  names `WB` and `WT` and the six-joint line were added later (section 3.3).

---

## 3. Protocols

### 3.1 Live angle stream (wire frame, UDP / ESP-NOW / USB payload)

*Takeaway: one 18-byte frame per update, validated as a whole or dropped.*

Defined in `firmware/Follower_arm/arduino/follower_arm/wire_frame.h`; little-endian.

| Offset | Size | Field |
|---|---|---|
| 0 | 1 | version (`0x02`) |
| 1 | 1 | flags: bit0 ENABLE, bit1 HOME, bits 2-7 must be 0 |
| 2 | 2 | seq (uint16, wrap-aware ordering) |
| 4 | 2 | leader_time (units of 100 us, jitter analysis only) |
| 6 | 12 | angles[6], each uint16 centi-degrees, joint order 0..5 |

- Version 1 (17 bytes, no flags byte) is still accepted and treated as ENABLE.
- Flags: ENABLE=1 apply angles; ENABLE=0 HOLD (stay put); HOME=1 go to home pose (wins over ENABLE).
- Decode checks in order: version, exact length, flags, every angle in range, then sequence. A
  frame failing any check is dropped entirely; the sequence state only advances on accepted frames.
- Sequence compare uses serial-number arithmetic (`seqNewer`), so the 16-bit counter may wrap.
- **Watchdog:** if no valid frame arrives for `FRAME_TIMEOUT_MS = 200`, the follower declares the
  link lost and holds. This value is tested in `test_motion.cpp` and must not be loosened.

### 3.2 Laptop to follower over USB (link mode 3)

*Takeaway: the same frame, wrapped with a header and an XOR checksum.*

```
AA 55 | 18-byte v2 frame | XOR checksum
```
115200 baud. A send error is caught and shown as "USB LOST" rather than crashing the app.
A live frame from the laptop cancels any gesture playing on the ESP32.

### 3.3 Typed / line commands on the follower USB serial (115200, newline)

*Takeaway: a human-readable console on the same port, used for calibration and the pick tools.*

| Command | Effect | Reply |
|---|---|---|
| `fold` | go to the fold pose | `OK, target: ...` |
| `up` | all joints 90 | `OK, target: ...` |
| `open` / `close` | gripper 120 / 60 | `OK, ...` |
| `stop` | hold where it is | `OK, ...` |
| `<joint 0-5> <angle>` | one joint | `OK, target: ... \| at servo (with offsets): ...` |
| `wave nod shake_no bow point shrug sulk dance` (aliases: hello, yes, no, sad) | plays a keyframe gesture on the ESP32, ends at REST | `OK, gesture X`, later `gesture done` |
| `B:60 S:225 E:320 WB:90 WT:90 G:60` | six-joint pose, logical angles | `OK` when all joints are within 1 deg (or after 6 s), `ERR` if any value is outside its range |
| `B:90 S:90 E:90 W:90 G:120` | older five-joint line (W = WB, WT unchanged) | same |
| `pose` | report the current target | `POSE b s e wb wt g` |
| `max <joint 0-5> <servo deg 90..300>` | let one servo turn past 180 until reboot | `OK, joint n servo max x = angle up to y` |

Notes: typed line buffer is 64 characters; the board also prints an idle counter line
`frames ok=N rejected=N`, which tools must ignore.
Opening the port with pyserial resets the ESP32 through DTR/RTS unless `dtr=False; rts=False`
are set **before** `open()`. A reset makes the firmware re-write the fold pose (the arm jumps).
Boot output contains garbage bytes; print with `ascii()`/`errors="replace"`.

### 3.4 Link modes (compile-time `LINK_MODE`)

| Mode | Source | Use |
|---|---|---|
| 0 | built-in dummy messages | bench test with no sender |
| 1 | UDP over Wi-Fi | Pi to follower |
| 2 | ESP-NOW from the leader | leader to follower (channel 1) |
| 3 | USB serial from the laptop | current: laptop AI and tools |

`SERVOS_CONNECTED` 0 = bare ESP32 test, 1 = PCA9685 and servos wired.

### 3.5 Voice / AI

- Push-to-talk (key `v`): microphone -> **faster-whisper** `base.en` (cached model tried first,
  `local_files_only`) -> keyword command matcher -> action; free speech not matched goes to a
  local LLM -> **Piper** text to speech.
- Local LLM: **Ollama** `/api/chat` (laptop), model from env `MIRROR_LLM`; the laptop only had
  `qwen2.5:0.5b`, and first-call load took more than 150 s (warm calls about 14 s): too slow to be
  convincing. Flags: `--no-ai`, `--local-gestures`.
- Persona: MIRROR, deliberately rude (system prompt in `jetson/mirror_prompt.txt`).
- Jetson plan: whisper.cpp + llama.cpp (`llama-server`, OpenAI-style `/v1/chat/completions` on
  port 8080) + Piper binary, because Ollama does not run on Ubuntu 18.04 (section 11).

### 3.6 Web dashboard API (`ui/CONTRACT.md`)

JSON over HTTP on port 8750, plus Server-Sent Events.

| Endpoint | Purpose |
|---|---|
| `GET /api/state`, `GET /api/events` (SSE) | state object at 10 Hz, log lines |
| `GET /api/camera.mjpg`, `/api/snapshot.jpg` | camera stream |
| `POST /api/arm/joints`, `/pose`, `/gesture` | motion (server limits each call to 8 deg) |
| `POST /api/stop`, `/api/resume` | emergency stop (motion endpoints then return 409) |
| `POST /api/voice/say`, `/listen` | voice commands |
| `GET /api/vision`, `/api/xo`; `POST /api/xo/new`, `/move` | vision and tic-tac-toe |
| `POST /api/pick/plan`, `/run`, `/home` | pick; `run` needs `{"confirm":true}` else 400 |
| `GET /api/system` | subsystem health, merged branches, recent commits |

Simulation is the default; live serial only with `--port`.

---

## 4. Technical decisions and their reasons

| # | Decision | Reason |
|---|---|---|
| 1 | One fixed follower sketch path (`firmware/Follower_arm/arduino/follower_arm/`: `follower_arm.ino`, `motion.h`, `wire_frame.h`, `dummy_messages.h`); version is a header comment, bumped per git push; tests live in `.../test/follower_arm/` | no folder per version; Arduino needs the folder name to match the sketch |
| 2 | Logical angles in software, calibration offsets applied in firmware (`servo = angle + OFFSET`, `JOINT_OFFSETS` macro, default zeros in `motion.h`) | every tool (laptop, Pi, tests) speaks one angle language; recalibrating means editing one block; PC unit tests unaffected |
| 3 | Joint limits follow the offsets: `LIMIT_MIN = -offset`, `LIMIT_MAX = servoMax - offset` | the old fixed 0-180 logical cap hid part of every servo's travel ("angle must be 180") |
| 4 | Per-joint `JOINT_SERVO_MAX` (elbow 250, others 180) and a runtime `max` command | the elbow servo physically turns past 180; found by testing instead of assuming |
| 5 | Gestures play on the ESP32 itself, not streamed | smooth even if the laptop stalls; a live frame cancels them |
| 6 | `B:... ` line replies `OK` only after arrival (within 1 deg or 6 s) | the laptop can wait for a pose before the next step: needed for pick sequences |
| 7 | Open the serial port with DTR/RTS low | avoid resetting the board and jolting the arm |
| 8 | 200 ms watchdog, 8 deg per call limit in the dashboard, 8 deg per step in the calibration tools | safety on real hardware |
| 9 | Fold/rest pose = `{60, 225, 320, 90, 90, 60}` (B S E WB WT G); servo values 120/180/250/60/90/60 | found by hand with `fold_tuner.py`; WB/WT left neutral because they are not calibrated |
| 10 | Rest pose was first an L shape (all 90), then the fold | the L shape was a temporary rest while the fold was unknown; the original fold values pre-dated the offsets and gave an L, so they were only a guess |
| 11 | Pick tools never trust an uncalibrated camera map (`grab_can` refuses unless calibrated) | prevents the arm swinging at the wrong spot |
| 12 | No machine-specific secrets in git: Wi-Fi credentials live only in the local follower sketch | **the follower sketch contains the Wi-Fi password: do not commit or push that file as it is** |
| 13 | Dashboard in vanilla HTML/CSS/JS + Python stdlib server, simulation by default | no installs, works offline, cannot move the arm by accident |
| 14 | TX2 AI stack is CPU-only (whisper.cpp, llama.cpp, Piper) | JetPack 4.6 / CUDA 10.2 / Python 3.6 is too old for current GPU AI tools |
| 15 | Calibration through a stand-alone Arduino sketch (`servo_calibrate`) | one place to find offsets and true servo travel without the control firmware in the way |

---

## 5. Arm kinematics and what was measured

*Takeaway: the shoulder and elbow follow the model; the wrist did not, and link lengths are still uncertain.*

Conventions confirmed from side-view photos with the can as a 12 cm ruler:

- Shoulder angle is measured from horizontal: 90 = vertical, smaller leans forward, larger leans back.
- Forearm direction = shoulder - elbow (degrees above horizontal), so shoulder 90 / elbow 90 is the
  L shape with a level forearm. A larger elbow value tilts the forearm **down**.
- Gripper direction = forearm + (wrist - 90). A larger wrist value tilts the gripper **up**
  (the planner first assumed the opposite: this was fixed in `pick_can.py`).
- The real servo travel is larger than the nominal 180 on the elbow (it reaches servo 250).
- The wrist servo seemed to bend less than commanded (about half) and the wrist sometimes did not
  react: **guess**: it was sitting against a hard stop and sagging the 6 V rail, or it was outside
  its range. Not yet resolved.
- Link lengths used by the planner (from a teammate's script): L1 13.5, L2 8.5, wrist-to-tip 12.0,
  shoulder height 9.75 cm. Photo estimates disagreed (one measurement suggested L1 about 22 cm), so
  these remain **uncertain**.

Offsets in the sketch (servo = logical + offset): B +60, S -45, E -70, WB -30, WT 0, G 0.
WB's -30 came from an early guess and is kept because it was provided repeatedly; WB and WT are
**not calibrated** yet. The offset sign convention was assumed "added" and never independently confirmed.

---

## 6. Laptop software (`laptop/`)

| File | What it does | Status |
|---|---|---|
| `mirror_laptop.py` | camera + MediaPipe hand landmarker mirrors the hand to the arm; push-to-talk voice; gestures; can commands; AI fallback; flags `--no-can --guess-can --no-ai --local-gestures` | built; hand/voice partly verified |
| `can_vision.py` | `CanFinder`: MediaPipe `efficientdet_lite0` object detector (bottle/cup/vase/wine glass allowlist) in a thread; `CanMap`: linear map from 3 or more taught samples to arm angles (`can_calibration.json`) | built |
| `xo_camera.py` | reads a tic-tac-toe board from the camera. `read_cells_pieces()` (HSV): dark pixels over 10% of a cell = O, white over 6% = X | verified on photo crops (200/200 random boards) |
| `xo_play.py` | on-screen tic-tac-toe vs MIRROR with trash talk; `--mistakes p` makes it blunder | built |
| `xo_robot.py` | the arm places the pieces: board corners clicked, cells and pick-up spots taught by jogging (`xo_arm_calibration.json`), `place_script()` builds pickup, carry, release, home | built; **never taught on hardware** |
| `pick_can.py` | red-object pick: homography from table calibration points, height correction, IK, `plan_pick` (hover, down, grip, lift, drop, release, home), serial `Arm` class | built; planner accuracy not proven |
| `self_calibrate.py` | moves the tip over a grid, user clicks the gripper tip each stop, fits a homography, **refuses to save above 1 cm mean error** | verified once (0.39 cm after removing a bad click), but the arm model was wrong at the time |
| `fold_tuner.py` / `.bat` | type angles by hand; asks the arm for its pose first; per-joint ranges; `max`; `save` prints paste-ready lines | built |

Notable decisions inside these tools:

- **Tic-tac-toe AI** uses minimax (unbeatable by default); `--mistakes` adds deliberate errors.
- **Board reading:** the stale `board_calibration.json` from an earlier camera position was being
  reloaded silently, so the corner-click step now always runs unless `--keep-board`.
- **Teaching safety:** `xo_robot.py` refuses to save a taught pose identical to HOME ("the arm hasn't
  moved") after an early run silently saved nine identical poses.
- **Pick geometry:** the planner now respects servo limits (angle + offset must stay inside the servo
  range), tries several gripper pitches (75, 65, 55, 45), grabs the upper part of the can (0.75 of
  its height) because the shoulder cannot lean low enough, and aims at the can's top rim instead of
  the middle of its red body.
- **Cameras:** index 0 is the laptop camera; index 1 was the external webcam (it sometimes
  disappeared); first frames are dark so 30-60 frames are discarded.

---

## 7. Follower firmware changes (chronological)

1. Added calibration offsets (`OFFSET_*`, `JOINT_OFFSETS`) applied in `motion.h writeAngle`, with clamp.
2. Rest pose changed to the L shape (all joints 90).
3. Built-in gesture engine: keyframe tables (`G_WAVE ... G_SULK`), `startGesture`, `gestureTick`, each ends at REST.
4. Typed pose line `B:S:E:W:G` with `pendingOk`/`okTick` (`OK`/`ERR`).
5. Joint limits made relative to offsets (`-offset .. 180-offset`); typed-range check changed to match.
6. Per-joint servo maximum (`SERVO_MAX`, `setServoMax`) and the typed `max` command; `pose` report.
7. Elbow `JOINT_SERVO_MAX = 250`; fold pose set to `{60, 225, 320, 90, 90, 60}`.
8. Six-joint line `B:.. S:.. E:.. WB:.. WT:.. G:..` (old five-joint line kept).
9. Separate stand-alone sketch `servo_calibrate` for manual calibration (section 9).

Tests: `test_motion.cpp` has 1247 checks; **2 fail and failed before these changes too**
(`wiggle one joint`, `stream: watchdog helper`); left untouched.

---

## 8. Calibration workflow (current)

1. Upload `firmware/Follower_arm/arduino/servo_calibrate/servo_calibrate.ino` (Serial Monitor 115200, Newline).
2. Move each joint by typing servo angles (`e 250`, `s +5`, `all 120 180 250 60 90 60`, `us e 2400`).
3. `zero <joint>` in the reference (L shape) pose prints the offset; `mark <joint> hi|lo` records safe ends.
4. `code` prints the `OFFSET_*`, `JOINT_SERVO_MAX` and pose lines to paste into `follower_arm.ino`.
5. Re-flash the control firmware. Keep each joint a few degrees inside its end stop.

Two procedures that were tried and why they were abandoned or changed:

- *Camera click calibration* (`self_calibrate.py`): worked once, but the planner's arm model was wrong,
  so the map and the arm disagreed. The tool still stands, but should be re-run after the model is right.
- *Side-view measuring with the can as a ruler*: good for conventions (section 5), too imprecise for lengths
  because the can and the arm sit at different distances from the camera.

---

## 9. Web dashboard (`ui/`)

Built in parallel by five agents against one contract file (`ui/CONTRACT.md`):

| Agent | Files |
|---|---|
| Backend | `server.py`, `sim.py`, `test_server.py` (15 tests pass) |
| Shell and design system | `static/index.html`, `base.css`, `app.js` |
| Arm panel | `static/arm.js`, `arm.css` (live side-view drawing, sliders, poses, gestures) |
| Vision panel | `static/vision.js`, `vision.css` (camera overlay, tic-tac-toe, pick plan with confirmation) |
| Voice and system | `static/voice.js`, `voice.css`, `system.js`, `system.css` |

Design: dark mission-control theme, mirror-orange accent, cyan secondary, global emergency stop
(also the Space key), reduced-motion support. All five JS files pass `node --check`. The
page was **not** verified in a browser (the headless browser check was interrupted).
The simulator's rest pose in `ui/sim.py` is still a placeholder fold, not the real one.

---

## 10. Git and branches

*Takeaway: every branch is merged into a new `integration` branch; nothing was pushed.*

- Branches merged: `main`, `Follower_ARM`, `Follower_ARM_Dev`, `Leader_ARM`, `Leader_ARM_Dev`, `Raspi`,
  `Raspi_Dev`, `Rover_ESP32`, `Rover_ESP32_Dev`. The original branches were not changed.
- `README.md` conflicted on every branch (each described only its own subsystem); replaced by one unified README.
- Merging propagated deletions already present on the dev branches (the old SyRS and traceability matrix).
- Subsystem spec docs (Leader, Rover) were lost in one merge and restored from their branches.
- The follower sketch with the Wi-Fi password was kept out of every commit (stashed, restored).
- Uncommitted now: follower `.ino` / `motion.h`, `servo_calibrate/`, `fold_tuner.py/.bat`, `ui/`,
  `jetson/setup_tx2.sh`, this document.
- Commit trailer used: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

---

## 11. Jetson TX2

- Board: Jetson TX2, 3.7 GB RAM, 14 GB root disk (7.6 GB free), L4T R32.7.5, Ubuntu 18.04, Python 3.6.9.
  Reachable over SSH at the LAN address; no key was set up, so nothing was run on it remotely.
- Decision: CPU-only AI with whisper.cpp (`tiny.en`), llama.cpp (`qwen2.5-1.5b-instruct` Q4) and the Piper
  aarch64 binary; Ollama, current `faster-whisper`, `piper-tts` and `mediapipe` are not supported on this
  OS and Python.
- `jetson/setup_tx2.sh` automates it (swap file, gcc-8, pip cmake, builds, model downloads, cleanup).
  **Untested**: written without access to the board.
- `jetson/voice.py` now talks to `llama-server` by default (`MIRROR_BACKEND=ollama` keeps the old path) and can use whisper.cpp for speech to text (`MIRROR_WHISPER_CPP`, `MIRROR_WHISPER_MODEL`). Tested against a mock server only, not on the board.
- Fallback plan: the TX2 does camera, microphone and serial; the heavy AI runs on the laptop.

---

## 12. Earlier work (before the arm calibration phase)

- Simulink power and signal models for the follower arm (`hardware/simulink/`), scenarios and results.
- A 17-slide design-choices deck (`Docs/Presentation/`, built with `pptxgenjs`).
- Leader firmware: fake-data ESP-NOW sender used to test the follower; prints its own MAC for pairing.
- Follower live-stream and motion document: `Docs/Follower_ARM/live-stream-and-motion.md`.

---

## 13. Problems met, and what they taught

| Problem | Cause (found or suspected) | Resolution |
|---|---|---|
| USB port disappearing, `WriteFile failed` | servo current brownouts through the shared supply (**suspected**) | separate 6 V supply, shared ground, 1000 uF cap at the PCA9685, short USB cable (advice given) |
| "Access is denied" on COM13 | Arduino IDE serial monitor or a second build holding the port | close the IDE/monitor before any tool opens the port |
| Build error `libsdetect.d: No such file` and missing `partitions.bin` | two builds sharing one Arduino build cache | build into a private folder (`--build-path`) |
| Board answering `use b s e w r g, or p, or t` | an older, different sketch was on the board | re-flashed the project firmware |
| Angles ignored after a tool update | tool sent the new six-name line before the firmware was flashed | always flash the firmware before using a tool that needs it |
| Arm hit the can during a pick test | planner overshoot from the wrong kinematic model | documented; the pick is paused until calibrated |
| Frames "rejected" | version/length/flag/range/sequence checks of section 3.1 | checks listed so each rejection reason can be read |

---

## 14. Open items (be honest about these on a slide)

- Pick-and-place is **not working yet**: link lengths and the wrist behaviour are unresolved. A taught
  (jogged) grasp for one fixed can spot is the fallback.
- WB and WT are not calibrated; the WB -30 offset is unverified.
- The offset sign (added vs subtracted) was never independently confirmed.
- The laptop app's `HOME` is the L shape on the 0-180 scale; its live frames cannot express the real
  fold (225/320), so the fold only exists in the firmware.
- XO placing was never taught or tested on the arm.
- Local AI is slow on the laptop and only planned on the Jetson.
- The dashboard has not been viewed in a browser, and its simulated rest pose is a placeholder.
- Two old firmware unit tests fail.
- Voltage sag / brownout hardware fix is not confirmed.

---

## 15. Suggested slide outline for the technical deck

1. Title and the one-line goal (mirror a leader arm; a laptop adds voice and vision)
2. System architecture (section 1 diagram)
3. Hardware and channel map (section 2)
4. The live-stream protocol (section 3.1: the frame, the checks, the 200 ms watchdog)
5. Links and modes (section 3.2 to 3.4: ESP-NOW, UDP, USB, dummy)
6. The command console (section 3.3 table)
7. Calibration design: logical angles, offsets, limits (decisions 2 to 4)
8. Calibration workflow and the `servo_calibrate` sketch (section 8)
9. Kinematics: what was measured (section 5), with a side-view photo
10. Vision: can finder, board reader, homography (section 6)
11. Voice and AI: pipeline, persona, local models (section 3.5)
12. Tic-tac-toe robot (minimax, piece reader, teaching)
13. Pick: pipeline, why it is paused (sections 5, 6, 14)
14. Dashboard and API (sections 3.6, 9)
15. Jetson TX2: constraints and the CPU-only stack (section 11)
16. Git integration and process (section 10)
17. Problems and lessons (section 13)
18. Open items and next steps (section 14)

Numbers worth quoting: 18-byte frame; 200 ms watchdog; 50 Hz servo PWM; 600 to 2400 us pulse;
elbow servo 250 degrees; 1247 firmware checks (2 known failing); 15 dashboard tests; 8 degrees per step;
8 branches merged; 6 joints on channels 0 to 5.
