# Raspberry Pi

The Raspberry Pi runs the ROS 2 software that connects the leader arm,
follower arm, and rover. It manages motion modes, mirrors the leader during
Teach, records joint trajectories, and sends targets to the follower during Replay.

## Branch workflow

- The subsystem leader and assistant develop and test on `raspi-dev`.
- The subsystem leader reviews the work and promotes it by pull request
  to the finalized Raspberry Pi branch.
- Firmware changes go through the corresponding ESP32 dev branch.
  Link the matching pull requests when an interface change affects both sides.

## What this team owns

- ROS 2 packages, launch files, and Pi-side subsystem interfaces.
- Leader joint ordering and freshness checks before forwarding targets.
- Teach recording, Replay execution, and recording status.
- Motion-mode coordination so only one mode is active at a time
  and the rover stays stopped during arm modes.
- Pi-side handling of subsystem disconnects and reconnects.

## First milestone

Receive all six leader joint readings in the agreed order. Move one
leader joint at a time and verify that the corresponding reading
updates. Forward a valid target to one follower servo and confirm
that the controller reports the applied command.

The proposed follower interfaces are `/follower/joint_commands` and
`/follower/status`. Confirm physical movement separately on the bench.

## Before opening a pull request

- Record the Raspberry Pi model, ROS 2 distribution, build steps, and launch command.
- Verify that Teach mirrors the leader while recording. Disconnect the
  follower and confirm the recording is marked interrupted and excluded
  from normal Replay.
- Verify that Replay moves to the first recorded pose, runs the trajectory,
  and holds the final pose after normal completion.
- Verify that only one motion mode is active and the rover stays stopped
  during arm modes.
- Attach test results and link any matching firmware pull requests.