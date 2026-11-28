# Follower Arm firmware: one-servo bench test

Milestone 1: send one target angle over serial, check it against limits, drive one MG996R through the PCA9685. Raspberry Pi communication and six-joint motion are later milestones.

- Board: ESP32 DevKit (PROPOSED)
- Framework: Arduino IDE (PROPOSED)
- Servo is not driven until the first valid command.

## Configuration

All values are in `arduino/follower_servo_test/follower_config.h`. **Every value is PROPOSED/TBD** until confirmed on the real hardware.

| Item | Value | Status |
|---|---|---|
| I2C SDA / SCL | GPIO 21 / 22 | Proposed |
| PCA9685 address | 0x40 | Proposed |
| Servo channel | 3 (JSON `joint` stays 0) | Confirmed by wiring |
| PWM frequency | 50 Hz | Proposed |
| Pulse range | 500 to 2500 us | Proposed, calibrate |
| Angle limits | 0 to 180 deg | TBD, calibrate with horn detached |

## Before uploading, confirm

- SDA/SCL wiring matches the table, and PCA9685 address jumpers give 0x40.
- Servo is on channel 0.
- Servo V+ comes from a separate regulated 5 to 6 V supply, with common ground to the ESP32.
- Horn is detached or the arm is unloaded for the first move.

## Build, upload, monitor

Open `arduino/follower_servo_test/follower_servo_test.ino` in the Arduino IDE, then follow `arduino/README.md` (board, libraries, upload, serial monitor at 115200).

## Serial session

```
PCA9685 OK at 0x40, 50 Hz.
Follower single-servo test ready. Servo idle until a valid command.
> 90
ACCEPTED: angle=90.0 pulse=1500us ticks=307
> 200
REJECTED: angle 200.0 outside [0.0, 180.0]
> abc
REJECTED: 'abc' is not a number
```

If the PCA9685 does not answer, boot prints `ERROR: PCA9685 not found ...` and angle commands are rejected.

## Command protocol (PROPOSED)

One JSON object per line. Transport-independent: USB serial now, UDP over Wi-Fi later with the same messages.

```
laptop -> ESP32: {"seq":12,"joint":0,"angle":90.0}
ESP32 -> laptop: {"seq":12,"status":"accepted","joint":0,"angle":90.0,"pulse_us":1500}
                 {"seq":13,"status":"rejected","reason":"out_of_range","min":0.0,"max":180.0}
```

- `seq` must increase. Equal or older `seq` is rejected as `stale_seq`. Only accepted commands advance it.
- Reject reasons: `bad_json`, `missing_field`, `unknown_joint`, `out_of_range`, `stale_seq`, `not_ready`.
- Typing a plain angle (e.g. `90`) in the serial monitor still works.

## Sending commands from the laptop

Close the serial monitor first (one program per port), then:

```
python tools/send_angle.py COM5 90          # one angle
python tools/send_angle.py COM5 0 90 180    # several, 1 s apart
python tools/send_angle.py COM5             # interactive
```

Replace `COM5` with your port (Device Manager, Ports).

## Unit tests (no hardware)

Any C++17 compiler works, no PlatformIO. From `firmware/Follower_arm`:

```
c++ -std=c++17 -Iarduino/follower_servo_test -Itest/host_shim test/test_wire/test_main.cpp -o t && ./t
c++ -std=c++17 -Iarduino/follower_servo_test -Itest/host_shim test/test_move/test_main.cpp -o t && ./t
c++ -std=c++17 -Iarduino/follower_servo_test test/sim_stream.cpp -o sim && ./sim   # end-to-end latency simulation
```

`test_wire` and `test_move` cover the live-stream frame and the smooth-motion module. `test_servo_logic` and `test_protocol` were written for Unity and ArduinoJson from PlatformIO and are not runnable as-is without those libraries.

## Bench results

| Test | Status |
|---|---|
| Build in Arduino IDE | Not run |
| No motion at boot | Not run |
| `90` moves to centre | Not run |
| `0` / `180` reach ends | Not run |
| `-5` / `181` rejected | Not run |
| Non-numeric input rejected | Not run |
