# Follower ARM: live angle stream and smooth motion

Status: design agreed, `wire_frame.h` and `move.h` implemented, UDP receive and watchdog **not yet wired into the sketch**. 21 host unit tests and the simulation pass (section 9). The sketch has not yet been compiled in the Arduino IDE.

Goal: leader joint angles reach the follower servos with total delay **under 50 ms**, appearing real-time, with smooth simultaneous motion of all six joints.

## 1. Data path

```
 LEADER ESP32               RASPBERRY PI                         FOLLOWER ESP32
 read 6 sensors  ──UDP──►  stamp arrival, log,   ──UDP──►  [1] receive datagram
 build 17-byte    ~100 Hz   forward as new         17 B     [2] wire::decode  (length, version, range, seq)
 frame                      datagram                        [3] newest frame wins, never queued
                                                            [4] mover.moveTo(i, angle, ~10 ms, Linear) x6
                                                            [5] loop: mover.update() -> PCA9685 -> servos
                                                            [6] no accepted frame for 200 ms -> hold / safe pose
```

- UDP: no handshake, no resend. A lost frame is replaced by the next one 10 ms later.
- Nothing needs to flow back for the arm to work. A status message from the follower to the Pi (last seq applied, faults) can be added later for logging.
- One leader and one follower: no arm id needed. With two arms, give each its own UDP port.

## 2. Frame format, version 1 (live stream)

One UDP datagram = one frame = **17 bytes**, little-endian.

| Offset | Size | Field | Notes |
|---|---|---|---|
| 0 | 1 | `version` | `0x01`. Any other value is dropped. |
| 1 | 2 | `seq` | `uint16`, wrap-aware ordering (wraps about every 11 min at 100 Hz) |
| 3 | 2 | `leader_time` | `uint16`, units of **100 µs**, leader's own timer. Only for spotting irregular spacing: compare deltas, never absolute values (wraps every 6.5 s). |
| 5 | 12 | `angles[6]` | six `uint16`, **centi-degrees** (9000 = 90.00°), joint order 0..5 |

Rules:
- **Joint number = position in the frame.** There is no per-entry id. Joint 0 on the leader is joint 0 on the follower; the follower maps index to servo through `JOINT_CHANNELS` in `follower_config.h`.
- **All six joints, every frame.** No partial updates. If those are ever needed, add a new `version`.
- **Fixed length is the first check.** A datagram that is not exactly 17 bytes is dropped.
- **No CRC.** UDP's checksum covers corruption; the follower still range-checks every angle.
- **Decode field by field at fixed offsets**, never by casting a struct over the buffer (padding/alignment).
- Bytes on the wire barely matter for latency (a few µs); the format favours fast decoding and safe dropping, not minimum size.

Example: seq 0x0102, leader_time 0x0304, joint 0 = 90.00°, others 0:

```
01 02 01 04 03 28 23 00 00 00 00 00 00 00 00 00 00
```

### Sender-side responsibilities (leader / Pi tools)
1. Convert each sensor reading to degrees (offset, scale, direction) and then to centi-degrees.
2. Put them in joint order 0..5 and **clamp to the follower's limits** (0 to 180 deg for now). The follower rejects the *whole* frame if any one angle is out of range.
3. Send at a fixed rate (about 100 Hz), incrementing `seq` by 1 per frame.

### Follower acceptance (implemented in `wire::decode`)
Checks run in this order, and a failed check changes no state:

| Status | Meaning |
|---|---|
| `BadLength` | not exactly 17 bytes |
| `BadVersion` | version byte is not 1 |
| `OutOfRange` | any angle outside `[ANGLE_MIN_DEG, ANGLE_MAX_DEG]` |
| `StaleSeq` | `seq` is not newer than the last accepted one (duplicate or older, wrap-aware) |
| `Ok` | frame decoded, `lastSeq` advanced |

The first frame after boot is accepted whatever its seq.

### Frame format, version 2 (adds a flags byte; used by `firmware/Follower_arm/arduino/follower_arm`)

One UDP datagram = **18 bytes**, little-endian. Version 1 (17 bytes, above) is still accepted and means "move".

| Offset | Size | Field | Notes |
|---|---|---|---|
| 0 | 1 | `version` | `0x02` |
| 1 | 1 | `flags` | bit0 `ENABLE`, bit1 `HOME`. Bits 2 to 7 must be 0, otherwise the frame is dropped (`BadFlags`). |
| 2 | 2 | `seq` | as version 1 |
| 4 | 2 | `leader_time` | as version 1 |
| 6 | 12 | `angles[6]` | six `uint16` centi-degrees, joint order 0..5 |

What the follower does with an accepted frame:

| ENABLE | HOME | Action |
|---|---|---|
| 1 | 0 | Move to the frame's angles (normal streaming) |
| 0 | 0 | **Hold**: stay where it is, ignore the angles |
| any | 1 | Go to the home pose, ignore the angles (HOME wins) |

Checks run in this order: version, exact length for that version, flags (v2), every angle in range, then seq. Angles are range-checked even when HOLD or HOME makes them unused, so the sender must always fill valid angles. Example, seq 2, ENABLE, joint 0 = 110.00 deg, joints 1..5 = 70, 100, 80, 120, 60 deg:

```
02 01 02 00 0A 00 F8 2A 58 1B 10 27 40 1F E0 2E 70 17
```

## 3. Other message types (not the live stream)

- **JSON** for slow things: set limits, start calibration, debug. Several times larger and slower to parse; never on the live path. The existing serial JSON in `protocol.h` stays for bench testing.
- **micro-ROS** (Extra phase) would replace the hand-made bytes with ROS messages, still over UDP via an agent on the Pi.

## 4. Smooth simultaneous motion (`move.h`)

`move::Mover` holds per-joint current angle, target, start time, duration and easing.

- `addJoint(channel, startAngle)` registers up to `MAX_JOINTS` (6) joints.
- `moveTo(joint, target, durationMs, nowMs, ease)` starts a move **from the joint's current position**, so retargeting mid-move is safe.
- `update(nowMs)` is called every pass of `loop()`. It steps each active joint in turn and writes the PCA9685 only if that joint's angle changed. Writes are microseconds apart, so the motors appear to move at the same time.

Two easings:

| Ease | Use |
|---|---|
| `Linear` | **Live stream.** Constant speed toward the newest target. |
| `Smooth` (smoothstep) | Discrete, slow moves (go home, demos). Do **not** use for the stream: with a ~10 ms catch-up it drops velocity to zero at every frame boundary, so the arm lags and feels sluggish. |

`STREAM_CATCHUP_MS = 10` (about one frame period at 100 Hz) in `follower_config.h`.

## 5. Latency budget (target: under 50 ms, leader sensor to servo moving)

Estimates, not measurements. Verify on hardware.

| Stage | Typical | Worst case |
|---|---|---|
| Wait for next 100 Hz sample | 5 ms | 10 ms |
| Read 6 sensors via mux | 2 to 3 ms | 3 ms |
| Wi-Fi hop 1 (leader to Pi) | 2 ms | 10+ ms (spikes) |
| Pi receive, log, forward | under 1 ms | 1 ms (logging must not block) |
| Wi-Fi hop 2 (Pi to follower) | 2 ms | 10+ ms |
| Follower decode and dispatch | under 0.1 ms | 0.1 ms |
| PCA9685 / servo pulse refresh at 50 Hz | 10 ms | 20 ms |
| Smoothing (`STREAM_CATCHUP_MS`) | 10 ms | 10 ms |

Everything except smoothing is already about 22 ms typical and 50+ ms worst case, so smoothing has to stay near one frame period.

Rules that keep the budget:
- **Newest frame wins.** Never queue frames; if two arrive in one pass, use only the newest.
- **Disable Wi-Fi power saving on both ESP32s.** Default modem sleep can add tens of ms and is usually the largest hidden latency source.
- **Pi logging must be non-blocking:** buffer and flush from a background thread, never one flush per packet.
- The 50 Hz servo pulse refresh is a hardware floor. Raising the PWM rate is the only lever and depends on the servo tolerating it: do not change it without testing.

## 6. Clocks, ordering, freshness, delay measurement

The three devices' timers are not synchronised and do not need to be:
- **Order:** `seq`. The follower ignores anything not newer than the last accepted frame.
- **Freshness:** the follower measures time since the last accepted frame with its own `millis()` (`wire::frameExpired`). If nothing arrives for `FRAME_TIMEOUT_MS` (200 ms) it holds still or goes to a safe pose.
- **Delay measurement:** the Pi stamps each frame on arrival and departure with its single clock (added delay, jitter). Total leader-to-servo delay is measured outside the system: toggle a leader pin at each sensor read and watch the servo signal on a logic analyzer.
- Time sync (NTP from the Pi, or round-trip halving) is only needed for one-way delay numbers inside the system. Not needed for the MVP.

## 7. Code map

| File | Role |
|---|---|
| `firmware/Follower_arm/arduino/follower_servo_test/wire_frame.h` | Frame decode/encode, wrap-aware seq, watchdog helper. Pure C++, no hardware calls. |
| `firmware/Follower_arm/arduino/follower_servo_test/move.h` | `Mover`, easing, `parseAngles` (placeholder CSV input for bench use). Pure C++. |
| `firmware/Follower_arm/arduino/follower_servo_test/follower_config.h` | `JOINT_CHANNELS`, `HOME_ANGLE_DEG`, `STREAM_CATCHUP_MS`, `FRAME_TIMEOUT_MS` (all TBD until confirmed on hardware) |
| `firmware/Follower_arm/arduino/follower_servo_test/follower_servo_test.ino` | Bench input today: serial CSV `a0,...,a5` through `Mover` |
| `firmware/Follower_arm/test/sim_stream.cpp` | End-to-end simulation: leader signal, lossy network, decode, `Mover`, 50 Hz PWM refresh. Reports lag and tracking error. |
| `firmware/Follower_arm/test/test_wire`, `test_move` | Host unit tests, plain C++ (`test/host_shim/unity.h` replaces Unity), see firmware README |

Note: the header is named `wire_frame.h`, not `wire.h`. On Windows (case-insensitive) `#include <Wire.h>` would resolve to a project file called `wire.h` and the build would stop linking the real Arduino Wire library (this actually happened under PlatformIO; the Arduino IDE has the same risk).

## 8. Open items

- Wire into the sketch: UDP receive on the follower, call `wire::decode`, then `moveTo(... Linear)` for each joint, plus the 200 ms watchdog and the safe-pose behaviour.
- Wi-Fi setup on all three devices, power save off.
- Confirm `JOINT_CHANNELS` against the real wiring. `HOME_ANGLE_DEG = 90` is an assumed boot position: the first move eases from it, which can cause a sudden swing if a joint actually sits elsewhere.
- Measure real latency and tune `STREAM_CATCHUP_MS`. If the arm still feels sluggish, make the module carry velocity across frames.
- Sender side: the leader frame builder and the Pi forwarder/logger.

## 9. Simulation results (`test/sim_stream.cpp`)

10 s of motion, six joints (+-60 deg sines, 0.5 to 1.5 Hz), 100 Hz frames, 50 Hz PWM refresh. "Lag" is the best-fit delay between leader signal and servo command, network delay included. It does **not** include sensor read time (about 2 to 3 ms) or physical servo response, so add those.

| Case | Lag | Mean / max error at that lag |
|---|---|---|
| Ideal network, linear 10 ms (current design) | 21 ms | 1.2 / 5.6 deg |
| Wi-Fi 2 to 6 ms, 2% loss, linear 10 ms | 24 ms | 1.2 / 8.4 deg |
| Bad Wi-Fi: 2 to 10 ms, 5% loss, 3% spikes of +40 ms, linear 10 ms | 27 ms | 1.3 / 14.5 deg |
| Wi-Fi 2 to 6 ms, smoothstep 10 ms | 23 ms | 1.3 / 11.0 deg |
| Wi-Fi 2 to 6 ms, linear 100 ms (old setting) | 107 ms | 6.2 / 19.2 deg |
| Wi-Fi 2 to 6 ms, smoothstep 100 ms (first version) | 150+ ms | 23.7 / 45.7 deg |

Takeaways: the current design stays well inside 50 ms in simulation; the 100 ms smoothing from the first version would have broken the goal by itself. Watchdog: with frames stopping at 1000 ms, expiry is flagged at 1201 ms (timeout 200 ms). The network model is invented (uniform delay, random loss), so treat the numbers as a sanity check, not a measurement.
