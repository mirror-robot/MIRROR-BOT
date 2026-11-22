# Mirror Bot

A leader/follower robotic arm teleoperation platform, with an RC car and an AI layer as the second phase.

A leader arm with AS5600 magnetic angle sensors is moved by hand. A follower arm with servos copies the motion in real time.

```
leader sensors -> leader ESP32 -> (UDP) -> RPi bridge -> (UDP) -> follower ESP32 -> PCA9685 -> servos
```

## Repository layout

One repo, one folder per subsystem. Everything a subsystem owns lives in its folder. Anything two subsystems depend on lives in `common/` or `docs/`.

| Folder | Subsystem | Contents |
| --- | --- | --- |
| `leader-arm/` | S0 and S1 | `cad/`, `firmware/`, `docs/`, `tests/` |
| `follower-arm/` | S0 and S2 | `cad/`, `firmware/`, `docs/`, `tests/` |
| `bridge/` | S3 (RPi side) | `src/`, `micro-ros-agent/`, `docs/`, `tests/` |
| `rc-car/` | S0 and S4 | `cad/`, `firmware/`, `docs/`, `tests/` |
| `ai/` | S5 | `src/`, `docs/`, `tests/` |
| `common/` | S3 (shared) | `interface/` (message format, topics), `config/` (shared settings) |
| `docs/` | S6 (system level) | `requirements/`, `wiring/`, `timing/`, `templates/`, `integration/` |
| `tests/integration/` | S6 | Tests for gates I1 to I6 |
| `tools/` | S6 | Latency and log analysis scripts |

Each subsystem's `docs/` folder holds its own wiring diagram, state machine, test cases and function and variable reference. The system-level wiring diagram, the requirements document and the timing analysis live in the top-level `docs/`.

## Phases and integration gates

- **MVP:** one-to-one mirroring over plain UDP (gates I0 to I4).
- **Extra:** message format, RTOS scheduling, micro-ROS, RC car and AI (gates I5 and I6).

Each gate repeats the tests of the gates before it. The full list is in the requirements document.

## Working rules

- One change, one branch, one pull request. Name branches `<subsystem>/<short-topic>`, for example `s1/tca-multi-read`.
- A hardware change and its wiring diagram update go in the same pull request.
- A pull request that changes behaviour names the requirement IDs it covers and links its test result.
- A change in `common/` needs review from the owner of each side of the interface (see `CODEOWNERS`).
- Network settings and gains live in per-node config files, not in source code.

## Status

Phase 0 (kickoff). Open questions are tracked in section 13 of the requirements document.
