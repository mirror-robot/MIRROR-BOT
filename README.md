# Leader Arm — Robotic Manipulation and Mobile Robotics Platform

The leader arm uses an ESP32 to read six joint encoders. The firmware applies joint calibration and sends the readings to the Raspberry Pi in the agreed joint order. The Pi uses those readings to mirror the leader on the follower arm during Teach and to record joint trajectories.

## Branch layout

| Path | Contents |
|---|---|
| `firmware/leader_arm/` | ESP32 firmware, encoder channel mapping, calibration, and FreeRTOS tasks |
| `hardware/` | Leader arm schematic, wiring, and component information |
| `docs/` | Leader-to-Pi interface, joint order, angle units, and calibration procedure |
| `tests/subsystems/` | Leader arm bring-up workbook and bench test results |

## Development workflow

1. Develop and bench-test changes on the leader arm dev branch.
2. Bring up one encoder first. Verify its zero position, direction, and reading as the joint moves.
3. Repeat for all six joints, then move one joint at a time and verify that the corresponding reading updates on the Pi.
4. Record the firmware commit, hardware revision, calibration settings, and test results.
5. Promote reviewed changes to the finalized leader arm branch for the integration maintainer to bring into `integration-dev`.

## Bench checks

- All six encoders produce valid readings.
- Each reading matches the correct physical joint and uses the agreed angle units.
- Each joint reports the expected zero position and direction after calibration.
- The Pi receives all six readings in the agreed order.
- A missing encoder reading or a dropped connection is detected. The Pi can distinguish fresh joint readings from stale data.

## Project files

- [Leader Arm Wiring Schematic](https://chatgpt.com/library?file_id=libfile_d5f243358fe88191aef68d097b817189&account_id=personal)
- [Leader Arm Bring-Up Tests](https://chatgpt.com/library?file_id=libfile_2e4e949c18f48191b48901a40db00e91&account_id=personal)

## Open interface decision

The leader-to-Pi transport is still open. Once agreed, document the transport, message format, update rate, and connection-loss behavior in `docs/`.