# Raspberry Pi

The Raspberry Pi runs the ROS 2 software that connects the leader arm,
follower arm, and rover. It manages motion modes, mirrors the leader during
Teach, records joint trajectories, and sends targets to the follower during Replay.

## Branch workflow

- The subsystem leader and assistant develop and test on `raspi-dev`.
- The subsystem leader reviews the work and promotes it by pull request
  to the finalized Raspberry Pi branch.
- Firmware changes go through the corresponding ESP32 dev branch.
  Link the matching pull requests when an interface change affects both sides.

## What this team owns

- ROS 2 packages, launch files, and Pi-side subsystem interfaces.
- Leader joint ordering and freshness checks before forwarding targets.
- Teach recording, Replay execution, and recording status.
- Motion-mode coordination so only one mode is active at a time
  and the rover stays stopped during arm modes.
- Pi-side handling of subsystem disconnects and reconnects.

## First milestone

Receive all six leader joint readings in the agreed order. Move one
leader joint at a time and verify that the corresponding reading
updates. Forward a valid target to one follower servo and confirm
that the controller reports the applied command.

The proposed follower interfaces are `/follower/joint_commands` and
`/follower/status`. Confirm physical movement separately on the bench.

## Pi Learn/Repeat trial

The current UDP trial keeps the Leader's six signed centidegree deltas and
lets the Pi forward or replay them. The configured endpoints are Leader
`192.168.1.10:5006` → Pi `:5005` and Pi → Follower `192.168.1.9:5007`.

From the repository root on the Pi:

```text
python3 leader_udp_test.py monitor
python3 leader_udp_test.py learn --name first_motion
# Move the Leader, then press Ctrl+C to save motions/first_motion.json.
python3 leader_udp_test.py repeat --name first_motion
```

`monitor` is also the default when no subcommand is supplied. During Learn,
valid packets continue to reach the Follower immediately. Repeat uses the
recorded timing and generates new packet sequence numbers, so it does not
replay the Leader's old sequence values. Restart the Follower before the
first trial if it still has a previous sequence state.

Motion files contain the six joint names and samples with elapsed milliseconds
(`t_ms`) plus signed centidegree deltas (`deltas`). Runtime recordings are
ignored by Git.

## X-O calibrated positions

The calibrated X-O positions are stored as Pi motion files:

```text
motions/xo_square_0.json through motions/xo_square_8.json
motions/xo_pick.json
```

Each file stores one target pose in `source_pulses_us`. The Pi converts those
pulses to signed deltas when the file is sent, so you can edit the pulse values
directly without recalculating the deltas manually.

**Follower firmware must match the X-O sketch:** the X-O pulses were calibrated with
`pwm.setOscillatorFrequency(31690000)` and `pwm.writeMicroseconds()`. `FollowerV1.ino` now does the same, so the
same microsecond number gives the same servo position. Reflash the Follower after pulling this change.
The `lift` position is intentionally not included yet.

The current Follower home pulse calibration is `[1998, 2471, 2780, 2780,
1358, 1667]` microseconds for Base through Gripper. The callable home pose is
stored as `motions/xo_home.json`.

To send one calibrated square position from the Pi:

```text
python3 leader_udp_test.py repeat --name xo_square_0
python3 leader_udp_test.py repeat --name xo_square_1
python3 leader_udp_test.py repeat --name xo_square_8
```

To send the pickup position:

```text
python3 leader_udp_test.py repeat --name xo_pick
```

To send the calibrated home pose:

```text
python3 leader_udp_test.py repeat --name xo_home
```

These are single target poses. The servo moves toward each target using its
own motion behavior; a future X-O controller can add timed intermediate
samples for coordinated multi-pose trajectories.

## Before opening a pull request

- Record the Raspberry Pi model, ROS 2 distribution, build steps, and launch command.
- Verify that Teach mirrors the leader while recording. Disconnect the
  follower and confirm the recording is marked interrupted and excluded
  from normal Replay.
- Verify that Replay moves to the first recorded pose, runs the trajectory,
  and holds the final pose after normal completion.
- Verify that only one motion mode is active and the rover stays stopped
  during arm modes.
- Attach test results and link any matching firmware pull requests.

## Laptop -> Pi TCP control (X-O)

`raspi_xo_server.py` runs on the Pi (192.168.1.11, port 5050). It moves the Follower with UDP motion packets
(smooth, one packet every 20 ms) and runs the tic-tac-toe model. `xo_pi_client.py` runs on the laptop.

```text
Pi:      python3 raspi_xo_server.py            # add --dry to test without moving the arm
Laptop:  python xo_pi_client.py check          # tests every link and says what to fix
         python xo_pi_client.py home           # then: pick, sq 4, play 4, seq xo_home xo_pick ...
         python xo_pi_client.py playai "XO..X...."   # the Pi's model picks the O move and the arm plays it
```

`PLAY n` = pick a piece, close the gripper, go via home, move over square n, release, go home.
Squares are the arm's numbering 0-8 (0 = cell 11 ... 8 = cell 33); `PLAYAI` maps board cells to arm squares.
Commands answer when the arm has arrived, so the next command continues from where it is. `STOP` aborts.

## Control panel and modes

`control_panel.py` runs on the laptop and opens a web page (http://127.0.0.1:8765) that sends commands to the Pi.
Modes, one at a time (switching stops the previous one): Manual (home / mid / pickup / dance / squares),
XO game (starts `xo_game.py` on the laptop), Mirror (Follower copies the Leader), Learn (record a Leader motion
into `motions/<name>.json`), Repeat (replay a saved motion). On the Pi the same modes are `MODE MANUAL|MIRROR|LEARN <name>|REPEAT <name>`
in `raspi_xo_server.py`; the server owns the single packet counter, so the Leader forwarding no longer fights
the XO commands. Do not run `leader_udp_test.py monitor` at the same time as `MODE MIRROR` (UDP 5005 would be busy).

```text
Pi:      python3 raspi_xo_server.py
Laptop:  python control_panel.py            # needs xo_pi_client.py next to it, and xo_game.py for the XO mode
```
