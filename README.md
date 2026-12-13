# MIRROR-BOT

A leader/follower robot arm platform with a rover, a Raspberry Pi coordinator and a
laptop app that adds hand tracking, voice, vision, tic-tac-toe and can picking.
"MIRROR" is the (deliberately rude) voice persona of the robot.

## Repository layout

| Path | Contents |
|---|---|
| `firmware/Leader_arm/` | Leader ESP32: joint encoders, calibration, ESP-NOW sender |
| `firmware/Follower_arm/` | Follower ESP32: PCA9685 + 6 servos, offsets, gestures, `B:S:E:W:G` USB line |
| `firmware/Rover_ESP32/` | Rover ESP32: motors, wheel encoders, IMU |
| `firmware/Raspi/`, `Raspi/` | Raspberry Pi side (ROS 2 coordination, Teach / Replay) |
| `laptop/` | Laptop app: hand mirror, voice, can vision, XO robot, pick + calibration tools |
| `jetson/` | Jetson voice and XO AI helpers |
| `hardware/simulink/` | Power and signal models |
| `Docs/` | Contributing guide, subsystem specs, presentation |
| `tests/` | Integration and bench tests |

## Subsystems

### Leader arm
The leader ESP32 reads six joint encoders, applies joint calibration and sends the readings
in the agreed joint order. The Pi (or laptop) uses them to mirror the leader on the follower
during Teach and to record joint trajectories.

Bench checks: all six encoders valid, each reading on the right joint and unit, zero position
and direction correct after calibration, stale or missing readings detected.
Open decision: the final leader-to-Pi transport and message format.

### Follower arm
The follower ESP32 receives joint targets and drives six servos through the PCA9685.

- Joint-to-servo mapping, offsets, calibration and joint limits.
- Command validation, freshness checks (watchdog) and local command-loss behaviour.
- Follower status reporting.

First milestone: apply a valid target to one servo and report the applied command; confirm
stale or out-of-range targets are rejected before enabling all six joints.
Proposed Pi interfaces: `/follower/joint_commands` and `/follower/status`.

### Rover ESP32
The rover ESP32 receives drive commands, controls the motors and reads the wheel encoders and IMU.

First milestone: with the wheels lifted, send a low-speed command to one motor, verify wheel and
encoder direction, stop sending and confirm the motor stops within the agreed timeout.

### Raspberry Pi
Runs the ROS 2 software that connects leader, follower and rover: motion modes, Teach recording,
Replay, freshness checks, one active mode at a time, rover stopped during arm modes.

### Laptop app
Hand tracking mirror, push-to-talk voice (faster-whisper + Piper), optional local AI (Ollama),
can detection, tic-tac-toe that places pieces, and the pick / self-calibration tools.
See `laptop/README.md`.

## Branch workflow

Each subsystem has a dev branch and a finalized branch. The subsystem leader and assistant develop
and bench-test on the dev branch; the leader reviews and promotes by pull request. Firmware changes
go through the matching ESP32 dev branch; Pi-side changes through the Raspi dev branch. Link matching
pull requests when an interface change touches both sides. The `integration` branch merges all of them.

## Before opening a pull request

- Record the board, toolchain, build steps and configuration (limits, offsets, drive settings).
- Verify joint direction and travel, encoder direction and IMU axis mapping.
- Interrupt the command link and verify the agreed stop and recovery behaviour.
- Attach bench results and link any matching pull request.

See `Docs/CONTRIBUTING.md` for the full guide.

## Secrets

Never commit Wi-Fi credentials. The follower sketch should read them from a local, git-ignored file.
