# Rover ESP32

The rover ESP32 reads six wheel encoders and the IMU, regulates motor
output locally, and handles rover commands from the Raspberry Pi.

## Branch workflow

- The subsystem leader and assistant develop and test on the rover dev branch.
- The subsystem leader reviews the work and promotes it by pull request
  to Rover_Esp32.
- Pi-side rover control and telemetry changes go through raspi-dev.

## What this team owns

- Encoder direction, wheel speed measurement, and IMU orientation.
- Motor output, local speed control, and command-loss behavior.
- Rover telemetry and controller status.
- FreeRTOS integration after the follower implementation is validated.

## First milestone

On a secured bench setup, send a drive command from the Pi and verify
that encoder feedback matches the direction of motion. Send a stop
command and verify the rover responds.

The proposed ROS 2 interfaces include `/rover/command`,
`/rover/encoder_states`, and `/rover/imu`.

## Before opening a pull request

- Record the board, toolchain, and motor-driver configuration used.
- Verify all six encoder channels and the IMU orientation.
- Test forward, reverse, rotation, and stop.
- Interrupt the command link and verify the agreed local response.
- Attach bench results and link any matching Pi pull request.