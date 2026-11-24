# Rover ESP32

The rover ESP32 receives drive commands from the Raspberry Pi,
controls the motors, and reads the wheel encoders and IMU.

## Branch workflow

- The subsystem leader and assistant develop and test on the rover ESP32 dev branch.
- The subsystem leader reviews the work and promotes it by pull request
  to the finalized rover ESP32 branch.
- Pi-side drive commands, rover status handling, and motion-mode
  coordination go through `raspi-dev`.

## What this team owns

- Motor control, motor direction, and output limits.
- Wheel encoder readings, direction, and scaling.
- IMU readings and axis mapping.
- Drive command validation, freshness checks, and local command-loss behavior.
- Rover status reporting to the Raspberry Pi.

## First milestone

With the wheels lifted, send a valid low-speed command to one motor.
Verify the wheel direction and encoder count direction. Stop sending
commands and confirm that the motor stops within the agreed timeout.
Repeat for the other motor before testing both together.

## Before opening a pull request

- Record the ESP32 board, motor driver, toolchain, build steps,
  and drive configuration.
- Verify forward and reverse motor direction, encoder direction,
  and IMU axis mapping.
- Verify that stale or invalid commands are rejected. Interrupt the
  command link and check the agreed stop and recovery behavior.
- With the Pi connected, confirm that the rover stays stopped during arm modes.
- Attach bench results and link any matching Pi pull request.
