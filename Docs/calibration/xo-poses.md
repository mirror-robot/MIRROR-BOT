# X-O pose calibration

## Joint order

Every pulse array uses this order:

```text
Base, Shoulder, Elbow, Wrist_Pitch, Wrist_Roll, Gripper
```

## Follower home pulses

```text
[1998, 2471, 2780, 2780, 1358, 1667] µs
```

These values are defined in `HOME_PULSE_US` in the Follower firmware.

## Pose mapping

| Board cell | Motion file |
| --- | --- |
| 11 | `xo_square_0.json` |
| 12 | `xo_square_1.json` |
| 13 | `xo_square_2.json` |
| 21 | `xo_square_3.json` |
| 22 | `xo_square_4.json` |
| 23 | `xo_square_5.json` |
| 31 | `xo_square_6.json` |
| 32 | `xo_square_7.json` |
| 33 | `xo_square_8.json` |
| pickup | `xo_pick.json` |

## Recalibration procedure

1. Put the Follower in its mechanical home pose and measure one safe pulse per
   channel.
2. Update `HOME_PULSE_US` in the firmware and the home motion file.
3. For each X-O cell, record the six target pulses and update only
   `source_pulses_us` in its JSON file.
4. Do not add the former Claude angle offsets to the pulse files.
5. Upload the Follower firmware and pull the Pi files before testing.
6. Send `xo_home`, then one target pose, while monitoring the Follower serial
   output.

The Pi recalculates deltas from `source_pulses_us` when loading a calibrated
pose. The `samples[].deltas` value is retained for file readability but is not
authoritative when `source_pulses_us` is present.
