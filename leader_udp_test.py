import argparse
import json
import os
import re
import socket
import struct
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional, Sequence, Tuple


# version, flags, sequence, reserved, six int16 centidegree deltas, reserved
MOTION = struct.Struct("<BBHH6hI")
PROTOCOL_VERSION = 3
MOTION_FLAGS = 1
JOINTS = ("Base", "Shoulder", "Elbow", "Forearm", "Wrist", "Gripper")
HOME_PULSE_US = (1998, 2471, 2780, 2780, 1358, 1667)
PULSE_US_PER_DEGREE = 2000.0 / 180.0
DIRECTION = (1, 1, -1, -1, 1, 1)
PI_LISTEN_ENDPOINT = ("0.0.0.0", 5005)
ROUTER_PREFIX = "192.168.1"                          # the home router; anything else is a phone hotspot
HOTSPOT_PREFIX = "172.20.10"                         # fallback guess (iPhone) when MIRROR_NET=hotspot and no route is found
PI_LAST, LEADER_LAST, FOLLOWER_LAST = 11, 10, 9      # the last number of each device on EVERY network


def network_prefix() -> str:
    """First three numbers of the network this computer is on (from the default route's gateway).
    MIRROR_PREFIX=a.b.c forces it; MIRROR_NET=router|hotspot forces the home router / iPhone prefix."""
    forced = os.environ.get("MIRROR_PREFIX", "").strip()
    if re.fullmatch(r"\d{1,3}\.\d{1,3}\.\d{1,3}", forced):
        return forced
    net = os.environ.get("MIRROR_NET", "").lower()
    if net == "router":
        return ROUTER_PREFIX
    if net == "hotspot":
        return HOTSPOT_PREFIX
    try:
        import subprocess
        routes = subprocess.run(["ip", "-4", "route", "show", "default"], capture_output=True, text=True,
                                timeout=2).stdout
    except Exception:                                   # not Linux, no `ip`: assume the home router
        return ROUTER_PREFIX
    return prefix_from_routes(routes)


def prefix_from_routes(routes: str) -> str:
    match = re.search(r"via (\d{1,3}\.\d{1,3}\.\d{1,3})\.\d{1,3}", routes)
    return match.group(1) if match else ROUTER_PREFIX


def on_hotspot() -> bool:
    return network_prefix() != ROUTER_PREFIX


def endpoints(prefix: str):
    return (prefix + f".{LEADER_LAST}", 5006), (prefix + f".{FOLLOWER_LAST}", 5007), prefix + f".{PI_LAST}"


NETWORK_PREFIX = network_prefix()
LEADER_ENDPOINT, FOLLOWER_ENDPOINT, PI_ADDRESS = endpoints(NETWORK_PREFIX)
HOTSPOT_LEADER_ENDPOINT, HOTSPOT_FOLLOWER_ENDPOINT = LEADER_ENDPOINT, FOLLOWER_ENDPOINT
MOTIONS_DIR = Path(__file__).resolve().parent / "motions"
MOTION_FORMAT = 1
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


@dataclass(frozen=True)
class MotionPacket:
    sequence: int
    deltas: tuple[int, ...]


class SequenceGenerator:
    def __init__(self, initial: Optional[int] = None) -> None:
        if initial is None:
            initial = int(time.monotonic() * 20) & 0xFFFF
        self._next = initial & 0xFFFF

    def next(self) -> int:
        value = self._next
        self._next = (self._next + 1) & 0xFFFF
        return value


def build_motion_packet(sequence: int, deltas: Sequence[int]) -> bytes:
    if len(deltas) != len(JOINTS):
        raise ValueError("a motion packet requires six joint deltas")
    if not all(-32768 <= int(delta) <= 32767 for delta in deltas):
        raise ValueError("joint deltas must fit in signed int16")
    return MOTION.pack(
        PROTOCOL_VERSION,
        MOTION_FLAGS,
        sequence & 0xFFFF,
        0,
        *(int(delta) for delta in deltas),
        0,
    )


def decode_motion_packet(
    packet: bytes, sender: Optional[tuple[str, int]] = None
) -> Optional[MotionPacket]:
    if sender is not None and sender != LEADER_ENDPOINT:
        return None
    if len(packet) != MOTION.size:
        return None

    version, flags, sequence, _reserved, *values = MOTION.unpack(packet)
    if version != PROTOCOL_VERSION or flags != MOTION_FLAGS:
        return None
    return MotionPacket(sequence, tuple(values[: len(JOINTS)]))


def format_deltas(deltas: Iterable[int]) -> str:
    return " | ".join(
        f"{joint} {delta / 100:+.2f} deg"
        for joint, delta in zip(JOINTS, deltas)
    )


def motion_path(name: str, motions_dir: Path = MOTIONS_DIR) -> Path:
    if not SAFE_NAME.fullmatch(name):
        raise ValueError("motion name may contain only letters, numbers, '_' and '-'")
    return motions_dir / f"{name}.json"


def pulse_targets_to_deltas(pulses: Sequence[int]) -> tuple[int, ...]:
    if len(pulses) != len(JOINTS):
        raise ValueError("a pulse target requires six joint values")
    if not all(isinstance(pulse, int) and not isinstance(pulse, bool) for pulse in pulses):
        raise ValueError("pulse targets must be integer microsecond values")

    return tuple(
        round((pulse - home) * 100.0 / PULSE_US_PER_DEGREE) * direction
        for pulse, home, direction in zip(pulses, HOME_PULSE_US, DIRECTION)
    )


def _validate_samples(samples: object) -> list[dict[str, object]]:
    if not isinstance(samples, list):
        raise ValueError("motion samples must be a list")

    validated: list[dict[str, object]] = []
    previous_time = -1
    for sample in samples:
        if not isinstance(sample, dict):
            raise ValueError("each motion sample must be an object")
        timestamp = sample.get("t_ms")
        deltas = sample.get("deltas")
        if (
            isinstance(timestamp, bool)
            or not isinstance(timestamp, int)
            or timestamp < 0
            or timestamp < previous_time
        ):
            raise ValueError("sample times must be non-negative and non-decreasing")
        if (
            not isinstance(deltas, list)
            or len(deltas) != len(JOINTS)
            or any(
                isinstance(delta, bool)
                or not isinstance(delta, int)
                or not -32768 <= delta <= 32767
                for delta in deltas
            )
        ):
            raise ValueError("each sample must contain six signed int16 deltas")
        validated.append({"t_ms": timestamp, "deltas": deltas[:]})
        previous_time = timestamp
    return validated


def save_motion(path: Path, samples: object) -> None:
    validated = _validate_samples(samples)
    payload = {
        "format": MOTION_FORMAT,
        "joints": list(JOINTS),
        "samples": validated,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as temporary:
            json.dump(payload, temporary, indent=2)
            temporary.write("\n")
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def load_motion(path: Path) -> list[dict[str, object]]:
    try:
        with path.open(encoding="utf-8") as motion_file:
            payload = json.load(motion_file)
    except FileNotFoundError as error:
        raise ValueError(f"motion file not found: {path}") from error
    except json.JSONDecodeError as error:
        raise ValueError(f"invalid motion JSON: {path}") from error

    if not isinstance(payload, dict):
        raise ValueError("motion file must contain an object")
    if payload.get("format") != MOTION_FORMAT:
        raise ValueError("unsupported motion format")
    if payload.get("joints") != list(JOINTS):
        raise ValueError("motion joints do not match the six-joint controller")
    samples = _validate_samples(payload.get("samples"))

    # Calibrated pose files are authored in pulse widths. Convert them to the
    # signed centidegree deltas expected by the UDP/follower protocol at send
    # time, so editing source_pulses_us changes the commanded pose directly.
    source_pulses = payload.get("source_pulses_us")
    if source_pulses is not None:
        if not isinstance(source_pulses, list):
            raise ValueError("source_pulses_us must be a list")
        if len(samples) != 1:
            raise ValueError("pulse-calibrated motion files require one sample")
        deltas = pulse_targets_to_deltas(source_pulses)
        return [{"t_ms": samples[0]["t_ms"], "deltas": list(deltas)}]

    return samples


def receive_motion(sock: socket.socket) -> Optional[Tuple[bytes, MotionPacket]]:
    packet, sender = sock.recvfrom(256)
    decoded = decode_motion_packet(packet, sender)
    if decoded is None:
        return None
    return packet, decoded


def monitor(sock: socket.socket, record: Optional[list[dict[str, object]]] = None) -> None:
    print("Waiting for raw angles from the Leader ESP32 on UDP port 5005...")
    last_print = 0.0
    started_at: Optional[float] = None

    while True:
        received = receive_motion(sock)
        if received is None:
            continue
        packet, decoded = received
        sock.sendto(packet, FOLLOWER_ENDPOINT)

        if record is not None:
            now = time.monotonic()
            if started_at is None:
                started_at = now
            record.append(
                {
                    "t_ms": round((now - started_at) * 1000),
                    "deltas": list(decoded.deltas),
                }
            )

        now = time.monotonic()
        if now - last_print < 0.25:
            continue
        print(f"seq={decoded.sequence} | {format_deltas(decoded.deltas)}")
        last_print = now


def learn(sock: socket.socket, path: Path) -> None:
    samples: list[dict[str, object]] = []
    print(f"Learning motion into {path}; press Ctrl+C to save and stop.")
    try:
        monitor(sock, samples)
    except KeyboardInterrupt:
        if not samples:
            print("No valid Leader packets received; motion was not saved.")
            return
        save_motion(path, samples)
        print(f"Saved {len(samples)} samples to {path}")


def repeat(sock: socket.socket, path: Path) -> None:
    samples = load_motion(path)
    if not samples:
        raise ValueError("motion file contains no samples")

    sequence = SequenceGenerator()
    started_at = time.monotonic()
    for index, sample in enumerate(samples):
        target_time = started_at + int(sample["t_ms"]) / 1000
        remaining = target_time - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)
        packet = build_motion_packet(sequence.next(), sample["deltas"])
        sock.sendto(packet, FOLLOWER_ENDPOINT)
        if index == 0 or index == len(samples) - 1 or index % 20 == 0:
            print(f"replay {index + 1}/{len(samples)}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Pi controller for Leader/Follower motion")
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("monitor", help="forward and display live Leader packets")
    learn_parser = subparsers.add_parser("learn", help="forward and record live motion")
    learn_parser.add_argument("--name", required=True, help="motion name")
    repeat_parser = subparsers.add_parser("repeat", help="replay a saved motion")
    repeat_parser.add_argument("--name", required=True, help="motion name")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    command = args.command or "monitor"
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            if command == "repeat":
                repeat(sock, motion_path(args.name))
                return

            sock.bind(PI_LISTEN_ENDPOINT)
            if command == "learn":
                learn(sock, motion_path(args.name))
            else:
                monitor(sock)
    except ValueError as error:
        raise SystemExit(f"Motion error: {error}") from error


if __name__ == "__main__":
    main()
