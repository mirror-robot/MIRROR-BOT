# UDP motion protocol

## Endpoints

| Link | Address |
| --- | --- |
| Leader → Pi | `192.168.1.10:5006` → Pi UDP port `5005` |
| Pi → Follower | Pi ephemeral source port → `192.168.1.9:5007` |

The Follower accepts packets only when the sender IP is the configured Pi IP
(`192.168.1.11` in the current firmware).

## Packet layout

The packet is 22 bytes, little-endian, equivalent to Python `struct` format
`<BBHH6hI`:

| Offset | Size | Field | Meaning |
| ---: | ---: | --- | --- |
| 0 | 1 | version | `3` |
| 1 | 1 | flags | `1` for motion |
| 2 | 2 | sequence | unsigned 16-bit sequence number |
| 4 | 2 | reserved | zero |
| 6 | 12 | deltas | six signed 16-bit centidegree values |
| 18 | 4 | reserved | zero |

Joint order is always:

```text
Base, Shoulder, Elbow, Forearm, Wrist, Gripper
```

## Sequence behavior

The Follower accepts the first valid packet and then accepts only newer
16-bit sequence values using wraparound-safe comparison. Repeat generates new
sequence values instead of replaying recorded Leader values.

## X-O pose conversion

X-O JSON files contain calibrated pulse targets in `source_pulses_us`. The Pi
converts each target to a signed delta relative to the Follower home pulses,
including the configured Elbow and Forearm direction reversals, before packing
the UDP message. The Follower therefore uses the same wire format for live
sync and saved poses.
