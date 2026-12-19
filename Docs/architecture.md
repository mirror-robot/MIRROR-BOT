# Architecture

## Scope

The implemented system is a UDP bridge and motion player for a six-joint
Leader/Follower arm. The Pi is the only component that sends motion packets to
the Follower during normal operation.

## Components

| Component | Responsibility | Source |
| --- | --- | --- |
| Leader ESP32 | Read six AS5600 sensors through a TCA9548A and publish deltas | `firmware/Leader_arm/LeaderV1.ino` |
| Raspberry Pi | Validate, forward, record, and replay motion packets | `leader_udp_test.py` |
| Follower ESP32 | Accept Pi packets and command six PCA9685 servo channels | `firmware/Follower_arm/FollowerV1.ino` |
| Motion files | Store one or more named poses/trajectories | `motions/*.json` |

## Data flow

1. The Leader captures its first valid sensor readings as its reference pose.
2. Each sensor cycle computes a signed shortest-path delta in centidegrees.
3. The Leader sends a fixed 22-byte UDP packet to the Pi.
4. The Pi accepts packets only from the configured Leader endpoint.
5. Monitor and Learn forward accepted packets to the Follower.
6. Learn records accepted deltas with elapsed `t_ms` values.
7. Repeat sends saved samples with fresh sequence numbers.
8. The Follower accepts packets only from the configured Pi IP and applies the
   deltas against its calibrated home pulse widths.

## Current limitations

- UDP is unauthenticated and intended for a trusted local network.
- X-O files are single-pose commands, not smooth trajectories.
- The Pi controller is a standalone Python script, not a ROS 2 package.
- Servo safety limits and mechanical acceptance limits require bench validation.
