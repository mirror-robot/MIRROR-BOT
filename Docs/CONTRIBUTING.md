# Contributing

## Scope

Keep changes focused on the subsystem they affect. Preserve the existing
source paths used by Arduino IDE and Raspberry Pi bench procedures.

| Area | Path | Current owner |
| --- | --- | --- |
| Leader firmware | `firmware/Leader_arm/` | Leader ESP32 |
| Follower firmware | `firmware/Follower_arm/` | Follower ESP32 |
| Pi controller | `leader_udp_test.py` | Raspberry Pi |
| Saved poses | `motions/` | Pi/X-O calibration |
| Host tests | `tests/` | Controller protocol |
| Documentation | `docs/` | Shared |

## Change rules

- Do not commit Wi-Fi passwords, private logs, build output, or `.DS_Store`.
- Keep joint order, packet layout, units, and endpoint changes documented.
- Do not mix old angle-offset calibration with the current pulse-calibrated
  X-O path.
- Treat firmware and Pi changes to the shared UDP interface as one tested
  change set.
- Record hardware checks as `Pass`, `Fail`, `Blocked`, or `Not run`; do not
  claim a bench test that was not performed.

## Verification checklist

- [ ] Confirm the branch and working tree before editing.
- [ ] Run `python3 -m unittest discover -s tests -v`.
- [ ] Check the relevant CLI help or dry-run behavior.
- [ ] Compile the affected Arduino sketch when firmware is changed.
- [ ] Run the bench bring-up procedure for hardware changes.
- [ ] Update the relevant document under `docs/`.
- [ ] Review the final diff for unrelated files and credentials.

## AI-assisted changes

When requesting assistance, provide the subsystem, branch, expected result,
and relevant hardware constraints. Ask the assistant to inspect the current
working tree first, preserve existing changes, and report changed files and
actual verification results separately from planned tests.
