# Mirror Bot

A leader/follower robotic arm teleoperation platform, with an RC car and an AI layer as the second phase.

A leader arm with AS5600 magnetic angle sensors is moved by hand. A follower arm with servos copies the motion in real time.

```
leader sensors -> leader ESP32 -> (UDP) -> RPi bridge -> (UDP) -> follower ESP32 -> PCA9685 -> servos
```

## Subsystems

| ID | Subsystem | Folder |
| --- | --- | --- |
| S0 | Mechanical | `hardware/cad/` |
| S1 | Leader arm | `firmware/leader-esp32/` |
| S2 | Follower arm | `firmware/follower-esp32/` |
| S3 | Communication and middleware | `rpi/` |
| S4 | RC car | `firmware/rc-car/` |
| S5 | AI and perception | `ai/` |
| S6 | Systems engineering (docs and tests) | `docs/`, `tests/`, `tools/` |

## Phases and integration gates

- **MVP:** one-to-one mirroring over plain UDP (gates I0 to I4).
- **Extra:** message format, RTOS scheduling, micro-ROS, RC car and AI (gates I5 and I6).

Each gate repeats the tests of the gates before it. The full list is in the requirements document.

## Documentation

| Document | Folder |
| --- | --- |
| Functional requirements (IDs like `S1-FR-03`) | `docs/requirements/` |
| Wiring diagrams | `docs/wiring/` |
| State machines | `docs/state-machines/` |
| Test documentation | `docs/test/` |
| Function and variable documentation | `docs/api-reference/` |
| Timing analysis (before and after RTOS) | `docs/timing/` |
| Document templates | `docs/templates/` |

## Working rules

- One change, one branch, one pull request. Name branches `<subsystem>/<short-topic>`, for example `s1/tca-multi-read`.
- A hardware change and its wiring diagram update go in the same pull request.
- A pull request that changes behaviour names the requirement IDs it covers and links its test result.
- Network settings and gains live in per-node config files, not in source code.

## Status

Phase 0 (kickoff). Open questions are tracked in section 13 of the requirements document.
