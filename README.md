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