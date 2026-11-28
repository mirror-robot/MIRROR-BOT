#!/usr/bin/env python3
"""Send JSON angle commands to the Follower Arm ESP32 over USB serial.

Usage:
  python tools/send_angle.py COM5 90          # send one angle
  python tools/send_angle.py COM5 0 90 180    # send several, 1 s apart
  python tools/send_angle.py COM5             # interactive: type angles, q to quit

Close the Arduino IDE serial monitor first: only one program can hold the port.
Requires pyserial (pip install pyserial).
"""
import json
import sys
import time

import serial


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    port, angles = sys.argv[1], sys.argv[2:]

    ser = serial.Serial(port, 115200, timeout=0.2)
    time.sleep(2.0)            # opening the port resets most ESP32 boards
    ser.reset_input_buffer()

    # millisecond clock start keeps seq increasing across runs (ESP32 rejects old seq)
    seq = int(time.time() * 1000)

    def send(angle):
        nonlocal seq
        seq += 1
        msg = {"seq": seq, "joint": 0, "angle": float(angle)}
        ser.write((json.dumps(msg) + "\n").encode())
        print(f"> {json.dumps(msg)}")
        deadline = time.time() + 1.5
        while time.time() < deadline:
            raw = ser.readline().decode(errors="replace").strip()
            if raw.startswith("{"):
                print(f"< {raw}")
                return
        print("< (no reply within 1.5 s)")

    if angles:
        for a in angles:
            send(a)
            time.sleep(1.0)
    else:
        while True:
            text = input("angle (q to quit): ").strip()
            if text.lower() in ("q", "quit", "exit"):
                break
            try:
                send(float(text))
            except ValueError:
                print("not a number")
    ser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
