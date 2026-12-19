# Bench bring-up and verification

## Safety

- Keep a power disconnect within reach.
- Do not test against a person or a hard stop.
- Start with the arm unloaded and verify each joint independently.
- Confirm the PCA9685 and servo supplies share ground with the ESP32.

## Bring-up order

1. Upload the Leader firmware and confirm `Leader IP 192.168.1.10`.
2. Upload the Follower firmware and confirm `PCA9685 ready` and
   `Follower IP 192.168.1.9`.
3. Confirm the Pi is `192.168.1.11`.
4. Run `monitor` and verify live deltas.
5. Run `repeat --name xo_home`.
6. Run one X-O pose and compare the Follower serial target pulses with the
   JSON pulse table.

## Expected Follower output

For `xo_square_0`, the intended target pulses are:

```text
Base 1912, Shoulder 882, Elbow 1620,
Wrist_Pitch 852, Wrist_Roll 1297, Gripper 1107 µs
```

This confirms the software conversion. It does not by itself certify the
mechanical arm position; servo horns and linkages must still be checked.

## Evidence to record

For each test, record:

- Git commit of the Pi script and firmware source.
- ESP32 board and port.
- Pi, Leader, and Follower IP addresses.
- JSON motion name.
- Follower serial output.
- Physical result: `Pass`, `Fail`, `Blocked`, or `Not run`.
