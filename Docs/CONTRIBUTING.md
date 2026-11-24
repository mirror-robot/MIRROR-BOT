# Repository Development Guide

## Copy this prompt when using AI

```text
Help me with [task] for [Leader Arm / Follower Arm / Rover / Raspberry Pi].
My development branch is [exact branch name]. The expected result is [result].

Read CONTRIBUTING.md, the subsystem README, and the relevant wiring,
interface, and test files before proposing changes. If you lack access,
ask for the relevant files or excerpts. Check the current branch and
working tree before editing. Preserve teammates' existing changes.

Keep changes within the subsystem's owned paths. Reuse existing code and
conventions. Ask before changing pin mappings, power wiring, safety
behavior, shared interfaces, or another subsystem. Flag conflicts between
code and documentation. Mark unconfirmed ESP32 pins, ROS 2 topics, rates,
and acceptance limits as proposed or TBD.

Put firmware in firmware/, Pi packages in ros2_ws/src/, editable hardware
designs in hw/, and bench-facing schematics and procedures in docs/.
Update the existing relevant document when behavior or wiring changes.
Keep measured results separate from expected results. Never invent a
passing test, and record hardware tests you could not run as Not run.

At the end, list changed files, how to build and verify the change, actual
test results, and any related changes another team needs. Leave branch
promotion, pushes, and pull request merges to the team unless explicitly
authorized. Keep credentials and private logs out of prompts and commits.
```

## Branch workflow

Each subsystem has a development branch for daily work and a finalized
branch for reviewed changes. Use the exact spelling shown by `git branch -r`.

| Work | Development branch | Reviewed branch |
|---|---|---|
| Leader arm firmware and hardware | `Leader_ARM_Dev` | `Leader_ARM` |
| Follower arm firmware and hardware | Follower dev | `Follower_ARM` |
| Rover firmware and hardware | Rover dev | `Rover_ESP32` |
| Pi and ROS 2 | Raspi dev | `Raspi` |
| Full-system verification | Integration dev | `main` |

1. Check `git status` and fetch recent changes. Switch to your subsystem dev
   branch. Use a short-lived feature branch from dev if you need to work
   independently, then open a pull request back to dev.
2. Build and bench-test on dev. Keep each change focused and include the
   matching documentation.
3. The subsystem leader reviews promotion from dev to its finalized branch.
   On GitHub, **base** is the finalized branch and **compare** is dev.
   The Pi maintainer coordinates promotion into `Raspi`.
4. The integration maintainer brings compatible finalized branches into
   Integration dev, records the tested commits, and promotes the tested
   combination into `main` by pull request.

For a firmware change that also needs Pi updates, use the firmware dev branch
and Raspi dev for their respective changes. Link both pull requests and test
the matching versions together. Agree on changes to shared topics, message
fields, units, or joint ordering with the sending and receiving teams.

## Where files go

| Location | Contents |
|---|---|
| `README.md` | Shared project overview and links to this guide and subsystem READMEs |
| `firmware/leader_arm/`, `firmware/follower_arm/`, `firmware/rover_esp32/` | ESP32 source, build configuration, and component README |
| `ros2_ws/src/` | Pi-side ROS 2 packages, launch/config files, and shared ROS 2 interfaces |
| `hw/leader_arm/`, `hw/follower_arm/`, `hw/rover/` | Editable schematic sources, CAD, and bills of materials |
| `docs/leader_arm/`, `docs/follower_arm/`, `docs/rover/` | Current wiring PDF and bring-up workbook for that subsystem |
| `docs/raspi/` | Pi setup and controller connection instructions |
| `docs/requirements/`, `docs/architecture/` | Shared requirements, traceability matrix, and architecture references maintained on `main` |
| `docs/integration/` | `Final_System_Integration_Test_Plan.pdf` |
| `tests/integration/` | Runnable end-to-end tests and test fixtures, when added |

At the bench, open your subsystem workbook's **Test Cases** tab first. Record
each execution in **Run Log** with the firmware commit, wiring revision,
measurements, units, and evidence. Use **Pass**, **Fail**, or **Blocked** for
attempted verification outcomes and **Not run** for untouched tests.
Pending acceptance limits block formal acceptance. Use the final integration
PDF after subsystem bring-up.

## Pull request checklist

- [ ] Correct base branch and subsystem paths.
- [ ] Describe what changed and how to reproduce the build or test.
- [ ] Update the relevant README, diagram, interface reference, or test case
  when its instructions or expected behavior change.
- [ ] Record checks actually run and link bench evidence. List any pending
  hardware checks or unresolved acceptance limits.
- [ ] Link matching firmware or Pi pull requests and get review from both
  sides of changed interfaces.
- [ ] Keep generated build files, credentials, and unrelated edits out.
