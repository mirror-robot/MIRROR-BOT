# Follower Arm firmware: one-servo bench test

Milestone 1: send one target angle over serial, check it against limits, drive one MG996R through the PCA9685. Raspberry Pi communication and six-joint motion are later milestones.

- Board: ESP32 DevKit (PROPOSED)
- Framework: Arduino on PlatformIO (PROPOSED)
- Servo is not driven until the first valid command.

## Configuration

All values are in `include/follower_config.h`. **Every value is PROPOSED/TBD** until confirmed on the real hardware.

| Item | Value | Status |
|---|---|---|
| I2C SDA / SCL | GPIO 21 / 22 | Proposed |
| PCA9685 address | 0x40 | Proposed |
| Servo channel | 0 | Proposed |
| PWM frequency | 50 Hz | Proposed |
| Pulse range | 500 to 2500 us | Proposed, calibrate |
| Angle limits | 0 to 180 deg | TBD, calibrate with horn detached |

## Before uploading, confirm

- SDA/SCL wiring matches the table, and PCA9685 address jumpers give 0x40.
- Servo is on channel 0.
- Servo V+ comes from a separate regulated 5 to 6 V supply, with common ground to the ESP32.
- Horn is detached or the arm is unloaded for the first move.

## Build, upload, monitor

```
cd firmware/Follower_arm
pio run
pio run -t upload
pio device monitor -b 115200
```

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

## Bench results

| Test | Status |
|---|---|
| Build (`pio run`, PlatformIO 6.2.0, espressif32 8.0.0) | Pass: RAM 7.2%, Flash 22.8% |
| No motion at boot | Not run |
| `90` moves to centre | Not run |
| `0` / `180` reach ends | Not run |
| `-5` / `181` rejected | Not run |
| Non-numeric input rejected | Not run |
