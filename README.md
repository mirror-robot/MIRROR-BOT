# Follower Arm

The follower ESP32 receives joint targets from the Raspberry Pi and
controls six servos through the PCA9685.

## Branch workflow

- The subsystem leader and assistant develop and test on the follower dev branch.
- The subsystem leader reviews the work and promotes it by pull request
  to the finalized Follower arm branch.
- Pi-side mirroring and Replay changes go through raspi-dev.

## What this team owns

- Joint-to-servo mapping, calibration, and joint limits.
- Command validation, freshness checks, and local command-loss behavior.
- Follower status reporting.
- FreeRTOS integration after the leader implementation is validated.

## First milestone

Apply a valid target to one servo and report the applied command.
Confirm that stale or out-of-range targets are rejected before enabling
all six joints.

The proposed Pi interfaces are `/follower/joint_commands` and
`/follower/status`. Status reports the command applied by the controller.
Physical joint movement is checked separately on the bench.

## Before opening a pull request

- Record the board, toolchain, build steps, and joint-limit configuration.
- Verify joint direction and travel against the configured limits.
- Interrupt the command link and verify the agreed local response.
- Attach bench results and link any matching Pi pull request.

