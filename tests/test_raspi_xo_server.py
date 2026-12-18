import socket
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import leader_udp_test as L  # noqa: E402
import raspi_xo_server as S  # noqa: E402
import xo_pi_client as C  # noqa: E402


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sink = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)       # a fake Follower
        cls.sink.bind(("127.0.0.1", 0))
        cls.sink.settimeout(0.2)
        cls.arm = S.Arm(("127.0.0.1", cls.sink.getsockname()[1]), speed_dps=5000.0, motions_dir=ROOT / "motions")
        cls.server = S.Server(("127.0.0.1", 0), S.Handler)
        cls.server.arm = cls.arm
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.sink.close()

    def drain(self):
        packets = []
        try:
            while True:
                packets.append(self.sink.recv(64))
        except socket.timeout:
            return packets

    def ask(self, line):
        return C.ask("127.0.0.1", self.port, line, timeout=30)

    def deltas_of(self, packet):
        return L.decode_motion_packet(packet).deltas

    def test_ping_and_status(self):
        self.assertEqual(self.ask("PING"), "OK PONG")
        reply = self.ask("STATUS")
        self.assertTrue(reply.startswith("OK {"))
        self.assertIn('"follower_ping": true', reply)
        self.assertIn('"missing_motion_files": []', reply)

    def test_square_move_ends_exactly_on_the_calibrated_pose(self):
        self.drain()
        self.assertEqual(self.ask("SQ 4"), "OK xo_square_4")
        packets = self.drain()
        self.assertGreater(len(packets), 3)                     # a glide, not one jump
        expected = self.arm.target("xo_square_4")
        self.assertEqual(list(self.deltas_of(packets[-1])), expected)
        self.assertEqual(self.arm.pose, "xo_square_4")

    def test_next_command_continues_from_where_the_arm_is(self):
        self.ask("HOME")
        self.drain()
        self.ask("PICK")
        first = self.drain()[0]
        home = self.arm.target("xo_home")
        pick = self.arm.target("xo_pick")
        got = list(self.deltas_of(first))
        for g, h, p in zip(got, home, pick):                    # the first step is between home and pick
            self.assertTrue(min(h, p) <= g <= max(h, p))

    def test_play_goes_pick_grip_home_square_release_home(self):
        self.ask("HOME")
        self.drain()
        self.assertEqual(self.ask("PLAY 2"), "OK PLACED 2")
        packets = self.drain()
        last = list(self.deltas_of(packets[-1]))
        self.assertEqual(last, self.arm.target("xo_mid"))
        # the gripper (joint 5) reached the closed value while carrying
        grips = [self.deltas_of(p)[5] for p in packets]
        closed = self.arm.target(S.PICK_NAME, S.GRIP_CLOSED_US)[5]
        self.assertIn(closed, grips)

    def test_dance_sways_and_ends_at_home(self):
        self.ask("HOME")
        self.drain()
        self.assertEqual(self.ask("DANCE"), "OK DANCE done")
        packets = self.drain()
        bases = {self.deltas_of(p)[0] for p in packets}
        self.assertGreater(max(bases) - min(bases), 4000)       # swung left and right
        self.assertEqual(list(self.deltas_of(packets[-1])), self.arm.target("xo_home"))

    def test_model_never_loses_and_takes_a_win(self):
        self.assertEqual(self.ask("AI OO.XX....").split()[1], "2")      # O wins at cell 2
        self.assertEqual(self.ask("AI XX.OO....").split()[1], "5")     # O wins at cell 5 (row 4-5)
        self.assertEqual(self.ask("AI XX.O.....").split()[1], "2")     # must block X
        self.assertTrue(self.ask("AI XOXOXOOXO").startswith("OK NONE"))

    def test_board_to_arm_mapping_matches_the_game(self):
        self.assertEqual([S.arm_square(i) for i in range(9)], [8, 5, 2, 7, 4, 1, 6, 3, 0])

    def test_playai_plays_the_mapped_square(self):
        self.ask("HOME")
        self.drain()
        reply = self.ask("PLAYAI XX.O.....")       # blocks at board cell 2 -> arm square 2 (mirror: (2-2)*3+(2-0)=2)
        self.assertEqual(reply, "OK 2 arm=2")

    def test_bad_input_is_refused(self):
        self.assertTrue(self.ask("SQ 9").startswith("ERR"))
        self.assertTrue(self.ask("SQ x").startswith("ERR"))
        self.assertTrue(self.ask("AI XXX").startswith("ERR"))
        self.assertTrue(self.ask("AI XXXXXXXXX").startswith("ERR"))
        self.assertTrue(self.ask("FLY").startswith("ERR"))
        self.assertTrue(self.ask("SEQ nonexistent").startswith("ERR"))

    def test_stop_aborts_a_long_move(self):
        slow = S.Arm(("127.0.0.1", self.sink.getsockname()[1]), speed_dps=20.0, motions_dir=ROOT / "motions")
        result = []
        thread = threading.Thread(target=lambda: result.append(S.handle_line(slow, "PLAY 0")))
        thread.start()
        threading.Event().wait(0.3)
        self.assertEqual(S.handle_line(slow, "STOP"), "OK STOPPED")
        thread.join(5)
        self.assertEqual(result, ["ERR stopped"])
        self.drain()


if __name__ == "__main__":
    unittest.main()
