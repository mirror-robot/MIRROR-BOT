# Raspberry Pi operations

## Update the checkout

```bash
cd ~/Mirror_robot/MIRROR-BOT
git switch Raspi_Dev
git pull --ff-only origin Raspi_Dev
```

Confirm the Pi address before testing:

```bash
hostname -I
```

The current Follower firmware expects the Pi at `192.168.1.11`.

## Live monitor

```bash
python3 leader_udp_test.py monitor
```

The Pi should display accepted Leader deltas and forward every valid packet to
the Follower.

## Learn

```bash
python3 leader_udp_test.py learn --name first_motion
```

Move the Leader, then press `Ctrl+C`. The Pi saves a JSON file under `motions/`
and preserves the live forwarding behavior while recording.

## Repeat

```bash
python3 leader_udp_test.py repeat --name first_motion
python3 leader_udp_test.py repeat --name xo_square_0
```

The X-O files currently contain one sample, so the expected output is
`replay 1/1`.

## Troubleshooting

| Symptom | First check |
| --- | --- |
| Pi prints `replay 1/1`, Follower prints nothing | Pi IP, Follower `PI_IP`, and UDP port `5007` |
| Follower prints `PCA9685 not found` | I²C wiring, address `0x40`, and PCA power |
| Target pulses are wrong | Pi pulled the latest `leader_udp_test.py` and JSON files |
| Correct pulses but physical shift remains | Servo horn position, channel wiring, power, and mechanical calibration |
