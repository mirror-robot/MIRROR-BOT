
# Leader Arm

The leader ESP32 reads six AS5600 joint encoders through the TCA9548A
I²C multiplexer. It calibrates each reading and sends the six joint
angles to the Raspberry Pi.

## Branch workflow

- The subsystem leader and assistant develop and test on the leader dev branch.
- The subsystem leader reviews the work and promotes it by pull request
  to the finalized Leader arm branch.
- Matching Pi receiver changes go through raspi-dev.

## What this team owns

- Encoder channel order, joint zero positions, and direction calibration.
- FreeRTOS tasks for periodic encoder scanning, communication, and health status.
- Joint sample timestamps, sequence numbers, and validity.

## First milestone

Publish six calibrated joint angles and confirm the Pi receives them
on the proposed ROS 2 topic `/leader/joint_states`.

## Before opening a pull request

- Record the ESP32 board, toolchain, and build and flash steps.
- Move each joint individually and verify its reported angle and direction.
- Disconnect a sensor and confirm its reading is marked invalid.
- Interrupt communication and verify the encoder scan still runs.
- Attach sample output and link any matching Pi pull request.
=======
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
