#!/usr/bin/env python3
"""TCP server for the second ESP (the two-servo accessory on a PCA9685).

The Pi is the SERVER (192.168.1.11, port 5005 TCP). The ESP knows the Pi's address and connects out to it,
so the Pi never needs the ESP's address. Protocol, one text line each way:

    Pi  -> ESP   "1\\n" or "2\\n"        the mode to apply (sent to every connected ESP, and again on connect)
    Pi  -> ESP   "M 90 45\\n"           move motor 0 and motor 1 to those angles (0-180); "-" keeps a motor where it is
    ESP -> Pi    "OK MODE 1\\n" / "OK MODE 2\\n" / "OK MOVE 90 45\\n"

Used by raspi_xo_server.py (--accessory-port) and by the ROS 2 accessory_node. Plain Python, no ROS needed.
(TCP 5005 does not clash with the Leader's UDP 5005: they are different protocols.)
"""
import socket
import threading
import time

PORT = 5005
MODES = (1, 2)


class AccessoryServer:
    def __init__(self, host="0.0.0.0", port=PORT):
        self.host, self.port = host, port
        self.mode = 1                                   # sent to an ESP as soon as it connects
        self.line = "1"                                 # the last command line (mode or move): what a new ESP is told
        self.angles = [None, None]                      # the last angles the Pi asked for (None = never)
        self.confirmed_angles = None                    # the last "OK MOVE a b" an ESP answered
        self.confirmed = None                           # the last "OK MODE n" an ESP answered
        self.last_reply, self.last_reply_t = "", 0.0
        self.clients = {}                               # socket -> ip
        self.lock = threading.Lock()
        self.sock = None
        self.stopping = threading.Event()

    # ------------------------------------------------------------------ lifecycle
    def start(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((self.host, self.port))
        self.sock.listen()
        self.sock.settimeout(0.5)
        self.port = self.sock.getsockname()[1]          # the real port when 0 was asked
        threading.Thread(target=self._accept, daemon=True).start()
        return self

    def stop(self):
        self.stopping.set()
        with self.lock:
            for conn in list(self.clients):
                self._drop(conn)
        if self.sock:
            self.sock.close()

    # ------------------------------------------------------------------ the ESP side
    def _accept(self):
        while not self.stopping.is_set():
            try:
                conn, addr = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            conn.settimeout(2.0)
            with self.lock:
                self.clients[conn] = addr[0]
                self._send_line(conn, self.line)
            threading.Thread(target=self._read, args=(conn,), daemon=True).start()

    def _read(self, conn):
        buffer = b""
        while not self.stopping.is_set():
            try:
                chunk = conn.recv(256)
            except socket.timeout:
                continue
            except OSError:
                break
            if not chunk:
                break
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                text = line.decode("ascii", "ignore").strip()
                if text.startswith("OK MOVE"):
                    with self.lock:
                        self.last_reply, self.last_reply_t = text, time.monotonic()
                        try:
                            self.confirmed_angles = [int(x) for x in text.split()[2:4]]
                        except ValueError:
                            pass
                elif text.startswith("OK MODE"):
                    with self.lock:
                        self.last_reply, self.last_reply_t = text, time.monotonic()
                        try:
                            self.confirmed = int(text.split()[-1])
                        except ValueError:
                            pass
        with self.lock:
            self._drop(conn)

    def _send_line(self, conn, line):
        try:
            conn.sendall(f"{line}\n".encode("ascii"))
            return True
        except OSError:
            self._drop(conn)
            return False

    def _send(self, conn, mode):
        return self._send_line(conn, str(mode))

    def _drop(self, conn):
        self.clients.pop(conn, None)
        try:
            conn.close()
        except OSError:
            pass

    # ------------------------------------------------------------------ the Pi side
    def set_mode(self, mode):
        """Remember `mode` and push it to every connected ESP. Returns how many ESPs it was sent to."""
        mode = int(mode)
        if mode not in MODES:
            raise ValueError("accessory mode must be 1 or 2")
        with self.lock:
            self.mode = mode
            self.line = str(mode)
            return sum(1 for conn in list(self.clients) if self._send(conn, mode))

    def set_angles(self, motor0=None, motor1=None):
        """Move the two accessory servos (degrees 0-180, None keeps a motor). Returns how many ESPs it was sent to."""
        values = []
        for value in (motor0, motor1):
            if value is None:
                values.append(None)
                continue
            value = float(value)
            if not 0.0 <= value <= 180.0:
                raise ValueError("accessory angles must be between 0 and 180 degrees")
            values.append(round(value))
        if values == [None, None]:
            raise ValueError("give at least one angle")
        with self.lock:
            for i, value in enumerate(values):
                if value is not None:
                    self.angles[i] = value
            line = "M " + " ".join("-" if v is None else str(v) for v in values)
            self.line = "M " + " ".join("-" if v is None else str(v) for v in self.angles)   # a new ESP gets both
            return sum(1 for conn in list(self.clients) if self._send_line(conn, line))

    def status(self):
        with self.lock:
            age = round(time.monotonic() - self.last_reply_t, 1) if self.last_reply_t else None
            return {"mode": self.mode, "confirmed": self.confirmed, "angles": list(self.angles),
                    "confirmed_angles": self.confirmed_angles, "clients": sorted(self.clients.values()),
                    "last_reply": self.last_reply, "reply_age_s": age, "port": self.port}


if __name__ == "__main__":
    server = AccessoryServer().start()
    print(f"Accessory server on TCP {server.port}. Type 1 or 2 to send a mode, q to quit.")
    try:
        while True:
            text = input("> ").strip()
            if text == "q":
                break
            if text in ("1", "2"):
                print("sent to", server.set_mode(text), "ESP(s)", server.status())
    finally:
        server.stop()
