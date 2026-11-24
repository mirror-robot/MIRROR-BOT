# Robotic Manipulation and Mobile Robotics Platform

This repository contains the ESP32 firmware and Raspberry Pi software
for the leader arm, follower arm, and rover.

## Repository layout

| Path | Contents |
|---|---|
| `firmware/leader_arm/` | Leader encoders, calibration, and FreeRTOS tasks |
| `firmware/follower_arm/` | Follower servo control and command validation |
| `firmware/rover_esp32/` | Rover motor control, encoders, and IMU |
| `ros2_ws/` | Raspberry Pi packages, interfaces, and launch files |
| `hardware/` | Schematics, wiring, CAD, and bills of materials |
| `docs/` | Architecture and interface documentation |
| `tests/integration/` | Full-system test procedures and results |

## Integration workflow

1. Each team develops and bench-tests changes on its dev branch.
2. The subsystem leader promotes reviewed changes to its finalized branch.
3. The integration maintainer brings compatible versions of the firmware
   and Pi software into integration-dev.
4. Record the tested commits, hardware configuration, and test results.
5. Open a pull request from integration-dev to Main after integration passes.

## End-to-end checks

- The Pi receives all six leader joint readings in the correct order.
- Teach mirrors the leader while recording. If the follower disconnects,
  the recording is marked interrupted and excluded from normal Replay.
- Replay moves the follower to the first recorded pose, runs the
  trajectory, and holds the final pose after normal completion.
- Only one motion mode is active at a time. The rover stays stopped
  during arm modes.
- Command loss and recovery follow the agreed behavior for each subsystem.
