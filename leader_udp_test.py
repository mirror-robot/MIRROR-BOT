import socket
import struct
import time


# version, flags, sequence, reserved, six uint16 centidegree angles, reserved
MOTION = struct.Struct("<BBHH6HI")
JOINTS = ("Base", "Shoulder", "Elbow", "Forearm", "Wrist", "Gripper")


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

            if sender != leader:
                leader = sender
                print(f"Leader found at {sender[0]}:{sender[1]}")

            now = time.monotonic()
            if now - last_print < 0.25:
                continue

            angles = values[:6]
            text = " | ".join(
                f"{joint} {angle / 100:.2f} deg"
                for joint, angle in zip(JOINTS, angles)
            )
            print(f"seq={sequence} | {text}")
            last_print = now


if __name__ == "__main__":
    main()
