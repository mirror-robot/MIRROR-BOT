# MIRROR laptop test app: user guide

Control the follower arm from a laptop with your hand (through the webcam) and your voice. You can try it with **no arm at all**: the app draws one on screen. MIRROR is rude on purpose.

## What you need

- A Windows laptop with a webcam, microphone and speakers
- Python 3.11
- Internet for the first run only
- Optional: an ESP32 and a USB **data** cable (some cables only charge)

## 1. Install (once)

Open PowerShell in the project folder (`MIRROR-BOT`) and run:

```powershell
py -3.11 -m venv C:\mirror-venv
C:\mirror-venv\Scripts\python -m pip install --use-feature=truststore -r laptop\requirements.txt
```

The install can take more than 10 minutes. The environment goes in `C:\mirror-venv` to keep file paths short.

## 2. Run

```powershell
C:\mirror-venv\Scripts\python laptop\mirror_laptop.py
```

The first run downloads the hand tracking and speech models. A window called **MIRROR test** opens: your camera on the left, the drawn arm on the right. Voice is ready when the window says `press V to talk`.

The app starts **stopped**, with the arm folded. Press `f` to follow your hand.

**To talk:** press `v`, say one command, then pause. The screen shows `LISTENING` while it hears you. Press `m` to silence its chatter.

## 3. Hand control

Hold one hand up to the camera.

| You do | The arm does |
|---|---|
| Move left or right | Turns the base |
| Move up or down | Moves the shoulder |
| Move closer or farther | Moves the elbow |
| Pinch or spread thumb and index finger | Works the gripper |

If the camera loses your hand, the arm holds its position.

## 4. Voice commands

Press `v` first, then say one command.

| Say | What happens |
|---|---|
| "stop", "halt", "freeze", "emergency" | Stops |
| "follow", "follow me", "follow my hand", "mirror", "copy me" | Follows your hand |
| "home", "go home", "reset", "fold", "shrink" | Folds up (the start position) |
| "wave", "say hi", "say hello" | Waves |
| "dance" | Dances |
| "nod", "say yes" | Nods |
| "say no", "shake your head" | Shakes no |
| "bow", "take a bow" | Bows |
| "point" | Points |
| "shrug" | Shrugs |
| "sulk", "be sad" | Droops |
| "open", "open gripper" | Opens the gripper |
| "close", "grab", "close gripper" | Closes the gripper |
| "status", "what are you doing" | Says its current mode |

## 5. Keyboard

Click the video window first.

| Key | Action |
|---|---|
| `v` | Talk (press again to finish early) |
| `m` | Mute or unmute the chatter |
| `f` | Follow hand |
| `Space` | Stop |
| `h` | Home |
| `w` | Wave |
| `d` | Dance |
| `q` | Quit |

**Pressing `v` cuts MIRROR off so it can hear you.** To stop the arm, `Space` is the fastest way.

## 6. Connect the ESP32 (optional)

1. In the Arduino IDE, install the **esp32** boards package and the **Adafruit PWM Servo Driver** library.
2. Open `firmware/Follower_arm/arduino/follower_arm/follower_arm.ino`.
3. Check these two settings near the top:
   - `LINK_MODE 3` (commands come from the laptop over USB)
   - `SERVOS_CONNECTED 0` (no servos yet)
4. Select your board and port, then upload.
5. **Close the Arduino serial monitor.** Only one program can use the port.
6. Find the port number in Device Manager under **Ports (COM & LPT)**.
7. Run the app with that port:

```powershell
C:\mirror-venv\Scripts\python laptop\mirror_laptop.py --port COM5
```

Give the board a few seconds to restart. It is working when a line starting `RX seq=` appears in the window and keeps changing.

## 7. When the arm is built

- Wire the PCA9685: SDA to GPIO 21, SCL to GPIO 22, servos on channels 0 to 5 (base first, gripper last).
- Power the servos from their own supply, **not from the ESP32**, and connect the grounds together.
- Keep a switch on the servo power within reach. Voice and keyboard stop are not an emergency stop.
- The gesture angles and joint limits are **untested on a real arm**. Narrow `LIMIT_MIN` and `LIMIT_MAX` in `motion.h`, especially for the gripper.
- Set `SERVOS_CONNECTED 1` and upload again. The arm moves to its folded position at startup, so clear the area first. The folded angles are set in `FOLDED_POSE` (sketch) and `HOME` (app): change both together.

## Problems

| Problem | Try |
|---|---|
| "Could not open the camera" | Add `--camera 1`, and close other apps using the camera |
| It ignores your voice | Watch the bar under `LISTENING`. If it doesn't move, check the Windows microphone settings |
| It takes too long to answer | Add `--speech-model base.en` (faster, less accurate) |
| It chatters too much | Add `--chatter 30`, or press `m` |
| "Voice is off" in the terminal | Read the message after it. The keyboard still works |
| You want keyboard only | Add `--no-voice` |
| Port error, or "access denied" | Check the port number and close the serial monitor |
| No `RX` line | Check `LINK_MODE 3`, upload again, and try another USB cable |
| Certificate error during install | Keep `--use-feature=truststore` in the install command |
