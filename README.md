# MIRROR-BOT

MIRROR-BOT is a six-joint robotic-arm prototype. The current checkout contains
two ESP32 firmware sketches, a Raspberry Pi UDP controller, calibrated X-O
motion poses, and host-side protocol tests.

This repository is a bench prototype. ROS 2, rover integration, a web UI, and
the X-O game controller are planned work, not implemented components in this
checkout.

## Current system

```text
Leader ESP32 + six AS5600 sensors
        │ UDP: 192.168.1.10:5006 → Pi:5005
        ▼
Raspberry Pi controller
        │ UDP: Pi:ephemeral → 192.168.1.9:5007
        ▼
Follower ESP32 + PCA9685 + six MG995R servos
```

The Leader measures joint movement relative to its captured reference pose and
sends six signed centidegree deltas. The Pi can monitor, forward, learn, and
repeat those packets. Calibrated X-O files store pulse-width targets; the Pi
converts them to the same delta packet used by the follower. The Follower
converts deltas into calibrated PCA9685 pulse targets.

## Repository layout

```text
firmware/
  Leader_arm/LeaderV1.ino       Leader ESP32 firmware
  Follower_arm/FollowerV1.ino   Follower ESP32 firmware
leader_udp_test.py               Raspberry Pi controller and UDP protocol
motions/                         Checked-in X-O poses; runtime recordings ignored
tests/                           Host-side Python unit tests
docs/                            Architecture, protocol, calibration, and operations docs
```

Source paths are intentionally unchanged because they are used by Arduino IDE
and by existing bench procedures.

## Quick start

### Raspberry Pi

From the repository root on the Pi:

```bash
python3 leader_udp_test.py monitor
python3 leader_udp_test.py learn --name first_motion
# Move the Leader, then press Ctrl+C to save the motion.
python3 leader_udp_test.py repeat --name first_motion
```

To send one calibrated X-O pose:

```bash
python3 leader_udp_test.py repeat --name xo_home
python3 leader_udp_test.py repeat --name xo_square_0
python3 leader_udp_test.py repeat --name xo_pick
```

Each X-O file contains one target pose, so a repeat command sends one packet
and prints `replay 1/1`.

### ESP32 firmware

Open the relevant `.ino` file in Arduino IDE, select the ESP32 board and port,
compile, and upload. The Follower firmware must be uploaded directly to the
Follower ESP32; Git and the Raspberry Pi do not flash the board.

The current I²C pins are SDA `21` and SCL `22` for both sketches. Confirm the
board wiring and power before applying servo commands.

## Calibration model

The Follower home pulse calibration is ordered as Base, Shoulder, Elbow,
Wrist_Pitch, Wrist_Roll, Gripper:

```text
[1998, 2471, 2780, 2780, 1358, 1667] µs
```

Edit `source_pulses_us` in an X-O JSON file to change a target pose. The Pi
calculates the signed deltas; do not manually add the old Claude angle offsets
to these files. See [docs/calibration/xo-poses.md](docs/calibration/xo-poses.md).

## Verification

Run host-side tests from a configured Python environment:

```bash
python3 -m unittest discover -s tests -v
```

For bench verification, check the Follower serial output, then send
`xo_home`, followed by one X-O pose. The reported target pulses should match
the pose file. See [docs/testing/bench-bringup.md](docs/testing/bench-bringup.md).

## Documentation

- [Architecture](docs/architecture.md)
- [UDP motion protocol](docs/protocols/udp-motion.md)
- [Raspberry Pi operations](docs/operations/raspi.md)
- [X-O calibration](docs/calibration/xo-poses.md)
- [Bench bring-up and verification](docs/testing/bench-bringup.md)
- [Repository contribution guide](docs/CONTRIBUTING.md)

## Security and safety

Wi-Fi credentials are compile-time firmware configuration and must not be
shared in public commits. Keep the servo power supply separate from the ESP32
logic supply, use a common ground, and test with a reachable power disconnect.
Pulse values near or beyond the safe mechanical range must be validated on the
assembled arm before unattended operation.
