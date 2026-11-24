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

# Raspberry Pi and ROS 2

The Raspberry Pi connects the leader, follower, and rover controllers.
It also runs mode coordination, Teach and Replay, and vision.

## Branch workflow

- All three subsystem teams contribute Pi-side work through raspi-dev.
- Keep ROS 2 package source under `ros2_ws/src/`.
- The Pi maintainer coordinates review and promotion from raspi-dev to Raspi.
- When an interface changes, review it with both the sending and receiving
  teams. Link the matching firmware pull request.

## What belongs here

- ROS 2 communication gateways for the three ESP32 controllers.
- Shared ROS 2 messages, services, and actions.
- Mode coordination, trajectory recording and playback, and vision.
- Pi configuration and launch files.

## First milestone

Receive six valid leader joint angles on `/leader/joint_states`.
Move one joint at a time and confirm the right value changes on the Pi.

## Before opening a pull request

- Record the Pi OS, ROS 2 distribution, dependencies, and launch command used.
- Check that the affected packages build and launch.
- Verify the changed topic, service, or action with the matching firmware
  or a test publisher.
- For mode changes, verify that rover drive and arm motion cannot be active
  at the same time.