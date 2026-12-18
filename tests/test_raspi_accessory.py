import json
import socket
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import raspi_accessory as A  # noqa: E402
import raspi_xo_server as S  # noqa: E402


def wait_for(condition, seconds=3.0):
    end = time.time() + seconds
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.02)
    return False


class FakeEsp:
    """What the second ESP does: connect to the Pi, read mode lines, answer OK MODE n."""

    def __init__(self, port):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=3)
        self.buffer = b""

    def read_mode(self):
        while b"\n" not in self.buffer:
            self.buffer += self.sock.recv(64)
        line, self.buffer = self.buffer.split(b"\n", 1)
        return int(line)

    def answer(self, mode):
        self.sock.sendall(f"OK MODE {mode}\n".encode())


class AccessoryTest(unittest.TestCase):
    def setUp(self):
        self.server = A.AccessoryServer("127.0.0.1", 0).start()

    def tearDown(self):
        self.server.stop()

    def test_esp_gets_the_current_mode_when_it_connects(self):
        esp = FakeEsp(self.server.port)
        self.assertEqual(esp.read_mode(), 1)                 # default mode 1
        self.assertTrue(wait_for(lambda: self.server.status()["clients"] == ["127.0.0.1"]))

    def test_set_mode_reaches_the_esp_and_its_answer_is_tracked(self):
        esp = FakeEsp(self.server.port)
        esp.read_mode()
        self.assertEqual(self.server.set_mode(2), 1)
        self.assertEqual(esp.read_mode(), 2)
        esp.answer(2)
        self.assertTrue(wait_for(lambda: self.server.status()["confirmed"] == 2))
        self.assertEqual(self.server.status()["last_reply"], "OK MODE 2")

    def test_a_reconnecting_esp_is_brought_up_to_date(self):
        first = FakeEsp(self.server.port)
        first.read_mode()
        self.server.set_mode(2)
        first.sock.close()
        self.assertTrue(wait_for(lambda: self.server.status()["clients"] == []))
        second = FakeEsp(self.server.port)
        self.assertEqual(second.read_mode(), 2)               # the mode is remembered across reconnects

    def test_mode_with_no_esp_connected_is_kept(self):
        self.assertEqual(self.server.set_mode(2), 0)
        self.assertEqual(self.server.status()["mode"], 2)

    def test_bad_mode_is_refused(self):
        for bad in (0, 3, "x"):
            with self.assertRaises(ValueError):
                self.server.set_mode(bad)

    def test_acc_command_of_the_arm_server(self):
        hook = S.accessory_hook(self.server)
        arm = S.Arm(("127.0.0.1", 9), dry=True, motions_dir=ROOT / "motions")
        esp = FakeEsp(self.server.port)
        esp.read_mode()
        self.assertTrue(wait_for(lambda: self.server.status()["clients"]))
        self.assertEqual(S.handle_line(arm, "ACC 2", hooks={"ACC": hook}), "OK ACC 2 sent to 1 ESP(s)")
        self.assertEqual(esp.read_mode(), 2)
        self.assertEqual(json.loads(S.handle_line(arm, "ACC", hooks={"ACC": hook})[3:])["mode"], 2)
        self.assertTrue(S.handle_line(arm, "ACC 7", hooks={"ACC": hook}).startswith("ERR"))
        self.assertTrue(S.handle_line(arm, "ACC", hooks=None).startswith("ERR unknown"))   # off without --accessory-port


if __name__ == "__main__":
    unittest.main()
