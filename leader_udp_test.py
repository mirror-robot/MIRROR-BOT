import secrets
import socket
import struct
import time

CONTROL = struct.Struct("<BBI")
MOTION = struct.Struct("<BBHH6hI")
JOINTS = ("Base", "Shoulder", "Elbow", "Forearm", "Wrist", "Gripper")

with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
    sock.bind(("0.0.0.0", 5005))
    print("Waiting for the Leader ESP32 on UDP port 5005...")

    while True:
        packet, leader = sock.recvfrom(256)
        if len(packet) == CONTROL.size and CONTROL.unpack(packet) == (3, 0x13, 0):
            break

    print(f"Leader found at {leader[0]}:{leader[1]}")
    input("Hold the leader at the reference pose and press Enter. ")

    session = secrets.randbelow(0xFFFFFFFF) + 1
    start = CONTROL.pack(3, 0x11, session)
    expected_ack = CONTROL.pack(3, 0x12, session)

    deadline = time.monotonic() + 3
    acknowledged = False
    while time.monotonic() < deadline and not acknowledged:
        sock.sendto(start, leader)
        retry_at = time.monotonic() + 0.25

        while time.monotonic() < retry_at:
            sock.settimeout(max(0.001, retry_at - time.monotonic()))
            try:
                packet, sender = sock.recvfrom(256)
            except socket.timeout:
                break
            if sender == leader and packet == expected_ack:
                acknowledged = True
                break

    if not acknowledged:
        raise SystemExit(
            "No SYNC_ACK. Check the required sensors and restart both tests."
        )

    print(f"SYNC_ACK received for session {session}")
    sock.settimeout(2)
    last_print = 0.0

    while True:
        try:
            packet, sender = sock.recvfrom(256)
        except socket.timeout:
            raise SystemExit("No packets for two seconds. Check the leader.")

        if sender != leader or len(packet) != MOTION.size:
            continue

        version, flags, seq, valid_mask, *fields = MOTION.unpack(packet)
        if version != 3 or flags != 1 or fields[-1] != session:
            continue

        now = time.monotonic()
        if now - last_print >= 0.25:
            angles = " | ".join(
                f"{joint} {delta / 100:+.2f}°"
                for channel, (joint, delta) in enumerate(zip(JOINTS, fields[:-1]))
                if valid_mask & (1 << channel)
            )
            missing = ", ".join(
                joint
                for channel, joint in enumerate(JOINTS)
                if not valid_mask & (1 << channel)
            )
            suffix = f" | invalid={missing}" if missing else ""
            print(f"seq={seq} | valid=0x{valid_mask:02X} | {angles}{suffix}")
            last_print = now
