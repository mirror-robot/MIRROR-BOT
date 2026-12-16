import socket
import struct
import time


# version, flags, sequence, reserved, six int16 centidegree deltas, reserved
MOTION = struct.Struct("<BBHH6hI")
JOINTS = ("Base", "Shoulder", "Elbow", "Forearm", "Wrist", "Gripper")
FOLLOWER = ("192.168.1.9", 5007)


def main() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("0.0.0.0", 5005))
        print("Waiting for raw angles from the Leader ESP32 on UDP port 5005...")

        leader = None
        last_print = 0.0

        while True:
            packet, sender = sock.recvfrom(256)
            if len(packet) != MOTION.size:
                continue

            version, flags, sequence, _reserved, *values = MOTION.unpack(packet)
            if version != 3 or flags != 1:
                continue

            # Forward the validated motion packet unchanged to the follower.
            sock.sendto(packet, FOLLOWER)

            if sender != leader:
                leader = sender
                print(f"Leader found at {sender[0]}:{sender[1]}")
                print(f"Forwarding motion packets to {FOLLOWER[0]}:{FOLLOWER[1]}")

            now = time.monotonic()
            if now - last_print < 0.25:
                continue

            deltas = values[:6]
            text = " | ".join(
                f"{joint} {delta / 100:+.2f} deg"
                for joint, delta in zip(JOINTS, deltas)
            )
            print(f"seq={sequence} | {text}")
            last_print = now


if __name__ == "__main__":
    main()
