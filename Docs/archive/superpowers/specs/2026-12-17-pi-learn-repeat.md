# Pi Learn/Repeat Design

## Intent

Make the Raspberry Pi the controller for a first Learn/Repeat workflow while preserving the existing Leader delta packet and Follower UDP interface.

## Scope

- Learn mode records accepted six-joint delta packets and their timing.
- Learn mode continues forwarding live packets to the Follower.
- Repeat mode replays a saved motion from the Pi to the Follower.
- Replay generates fresh monotonically increasing sequence numbers.
- Motion files are JSON so they can be inspected and edited during calibration.

Out of scope: Tic-Tac-Toe, ROS 2 integration, motor calibration UI, and changing the Follower packet format.

## Proposed interface

```text
python3 leader_udp_test.py monitor
python3 leader_udp_test.py learn --name wave
python3 leader_udp_test.py repeat --name wave
```

Motion files are stored under `motions/<name>.json`. Each sample contains elapsed milliseconds and six signed deltas in centidegrees.

## Safety and behavior

- Only packets with the existing version/flags/length are accepted.
- Live packets are forwarded only to the configured Follower address.
- Learn records the packet after validation and forwards it unchanged.
- Repeat sends samples at their recorded timing and uses new sequence numbers.
- The Follower remains responsible for its packet timeout and motor limits.
- Tic-Tac-Toe will later build on the same motion/replay primitives.
