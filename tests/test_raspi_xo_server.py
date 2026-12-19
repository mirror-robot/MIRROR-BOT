import socket
import sys
import threading
import time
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

    def test_gestures_move_and_come_back_home(self):
        self.ask("HOME")
        self.drain()
        for name, joint in (("wave", 4), ("nod", 3), ("shake", 0), ("bow", 2), ("shrug", 1), ("excited", 0), ("fistbump", 2)):
            self.assertEqual(self.ask("GESTURE " + name), f"OK {name} done")
            packets = self.drain()
            values = {self.deltas_of(p)[joint] for p in packets}
            self.assertGreater(max(values) - min(values), 300, name)
            self.assertEqual(list(self.deltas_of(packets[-1])), self.arm.target("xo_home"), name)

    def test_unknown_gesture_and_straight_without_a_saved_pose(self):
        self.assertTrue(self.ask("GESTURE moonwalk").startswith("ERR"))
        import tempfile
        old = self.arm.motions_dir
        self.arm.motions_dir = Path(tempfile.mkdtemp())
        try:
            self.assertIn("POSE SAVE straight", self.ask("GESTURE straight"))
            self.arm.deltas = [100, 200, 300, 400, 500, 600]
            self.assertEqual(self.ask("POSE SAVE straight"), "OK pose straight saved")
            self.arm.deltas = [0] * 6
            self.assertEqual(self.ask("GESTURE straight"), "OK straight done")
            self.assertEqual(self.arm.deltas, [100, 200, 300, 400, 500, 600])
        finally:
            self.arm.motions_dir = old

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


class ModesTest(unittest.TestCase):
    """MODE MIRROR / LEARN / REPEAT: one mode at a time, one packet counter, no stale packets."""

    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "xo_home.json").write_text((ROOT / "motions" / "xo_home.json").read_text())
        self.sink = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sink.bind(("127.0.0.1", 0))
        self.sink.settimeout(0.3)
        self.arm = S.Arm(("127.0.0.1", self.sink.getsockname()[1]), speed_dps=5000.0, motions_dir=self.tmp)
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.bind(("127.0.0.1", 0))
        self.leader_port = probe.getsockname()[1]
        probe.close()
        self.modes = S.Modes(self.arm, leader_port=self.leader_port, leader_ip=None)
        self.leader = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def tearDown(self):
        self.modes.set("manual")
        self.leader.close()
        self.sink.close()

    def send_leader(self, seq, deltas):
        self.leader.sendto(L.build_motion_packet(seq, deltas), ("127.0.0.1", self.leader_port))

    def drain(self):
        out = []
        try:
            while True:
                out.append(L.decode_motion_packet(self.sink.recv(64)))
        except socket.timeout:
            return out

    def wait_for(self, condition, seconds=3.0):
        end = time.time() + seconds
        while time.time() < end:
            if condition():
                return True
            time.sleep(0.02)
        return False

    def test_mirror_restamps_and_drops_late_packets(self):
        self.modes.set("mirror")
        self.send_leader(100, [100, 0, 0, 0, 0, 0])               # first: the arm glides there
        self.assertTrue(self.wait_for(lambda: self.arm.deltas == [100, 0, 0, 0, 0, 0]))
        self.drain()
        self.send_leader(101, [200, 0, 0, 0, 0, 0])
        self.send_leader(99, [999, 0, 0, 0, 0, 0])                # late: older than 101
        self.send_leader(102, [300, 0, 0, 0, 0, 0])
        self.assertTrue(self.wait_for(lambda: self.arm.deltas[0] == 300))
        got = self.drain()
        self.assertEqual([p.deltas[0] for p in got], [200, 300])
        self.assertEqual(got[1].sequence - got[0].sequence, 1)    # the Pi's own counter, not the Leader's

    def test_mirror_reverses_only_the_forearm(self):
        self.modes.set("mirror")
        self.send_leader(1, [0, 0, 0, 0, 0, 0])
        self.assertTrue(self.wait_for(lambda: self.arm.pose == "leader"))
        self.drain()
        self.send_leader(2, [10, 20, 30, 40, 50, 60])
        self.assertTrue(self.wait_for(lambda: self.arm.deltas[0] == 10))
        self.assertEqual(self.arm.deltas, [10, 20, -30, 40, 50, 60])

    def test_leader_reset_is_heard_after_silence(self):
        S.SILENCE_S, old = 0.3, S.SILENCE_S
        try:
            self.modes.set("mirror")
            self.send_leader(5000, [50, 0, 0, 0, 0, 0])
            self.assertTrue(self.wait_for(lambda: self.arm.deltas[0] == 50))
            time.sleep(0.5)
            self.send_leader(3, [70, 0, 0, 0, 0, 0])               # the Leader restarted from 0
            self.assertTrue(self.wait_for(lambda: self.arm.deltas[0] == 70))
        finally:
            S.SILENCE_S = old

    def test_learn_saves_and_repeat_plays_it_back(self):
        self.modes.set("learn", "t1")
        self.send_leader(1, [10, 0, 0, 0, 0, 0])                   # the first packet makes the arm glide there
        self.assertTrue(self.wait_for(lambda: self.arm.deltas[0] == 10))
        time.sleep(0.5)
        for i, value in enumerate((20, 30)):
            self.send_leader(2 + i, [value, 0, 0, 0, 0, 0])
            time.sleep(0.05)
        self.assertTrue(self.wait_for(lambda: self.arm.deltas[0] == 30))
        self.assertIn("saved 3", self.modes.set("manual"))
        self.assertEqual(len(L.load_motion(self.tmp / "t1.json")), 3)
        self.drain()
        self.modes.set("repeat", "t1")
        self.assertTrue(self.wait_for(lambda: self.modes.mode == "manual"))     # it ends by itself
        self.assertEqual(self.arm.deltas[0], 30)
        self.assertEqual(self.drain()[-1].deltas[0], 30)

    def test_learn_refuses_xo_names_and_bad_names(self):
        with self.assertRaises(ValueError):
            self.modes.set("learn", "xo_home")
        with self.assertRaises(ValueError):
            self.modes.set("learn", "../x")
        with self.assertRaises(ValueError):
            self.modes.set("repeat", "does_not_exist")

    def test_moving_commands_are_refused_outside_manual(self):
        self.modes.set("mirror")
        self.assertTrue(S.handle_line(self.arm, "HOME", self.modes).startswith("ERR mode is mirror"))
        self.assertEqual(S.handle_line(self.arm, "STOP", self.modes), "OK STOPPED")      # STOP ends every mode
        self.assertEqual(self.modes.mode, "manual")
        self.assertEqual(S.handle_line(self.arm, "HOME", self.modes), "OK xo_home")

    def test_busy_leader_port_is_reported(self):
        busy = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        busy.bind(("0.0.0.0", self.leader_port))
        try:
            with self.assertRaises(OSError):
                self.modes.set("mirror")
        finally:
            busy.close()


if __name__ == "__main__":
    unittest.main()


class LiveModeTest(ModesTest):
    """MODE LIVE + TARGET: clamped, speed-limited, refuses outside LIVE, holds when the laptop goes quiet."""

    def test_target_is_refused_outside_live(self):
        with self.assertRaises(ValueError):
            self.modes.live_command(["0"] * 6)
        self.assertTrue(S.handle_line(self.arm, "TARGET 0 0 0 0 0 0", self.modes).startswith("ERR mode is manual"))

    def test_arm_glides_to_the_target_without_a_jump(self):
        self.arm.speed = 60.0
        self.modes.set("live")
        home = self.arm.target("xo_home")
        self.modes.live_command(["10", "0", "0", "0", "0", "0.5"])
        start = self.arm.deltas[0]
        time.sleep(0.2)
        mid = self.arm.deltas[0]
        self.assertTrue(0 < abs(mid - start) <= 1300)                   # at most ~60 deg/s (1200 per 0.2 s), not a jump
        goal = home[0] + 1000
        self.arm.speed = 5000.0                                          # let it finish quickly for the test
        self.assertTrue(self.wait_for(lambda: self.arm.deltas[0] == goal))
        grip = L.pulse_targets_to_deltas([1998, 2471, 2780, 2780, 1358, round(S.LIVE_GRIP_OPEN_US + 0.5 * (S.GRIP_CLOSED_US - S.LIVE_GRIP_OPEN_US))])[5]
        self.assertTrue(self.wait_for(lambda: self.arm.deltas[5] == grip))

    def test_targets_are_clamped_to_the_limits(self):
        self.modes.set("live")
        target = self.modes.live_command(["999", "-999", "0", "0", "999", "7"])
        home = self.arm.target("xo_home")
        self.assertEqual(target[0], home[0] + round(S.LIVE_LIMIT_DEG[0] * 100))
        self.assertEqual(target[1], home[1] - round(S.LIVE_LIMIT_DEG[1] * 100))
        self.assertEqual(target[4], home[4] + round(S.LIVE_LIMIT_DEG[4] * 100))
        closed = L.pulse_targets_to_deltas([1998, 2471, 2780, 2780, 1358, S.GRIP_CLOSED_US])[5]
        self.assertEqual(target[5], closed)                              # gripper fraction clamps at 1

    def test_bad_target_is_refused_and_stale_targets_send_nothing(self):
        self.modes.set("live")
        for bad in (["1"] * 5, ["x"] * 6, ["nan"] * 6):
            with self.assertRaises(ValueError):
                self.modes.live_command(bad)
        self.arm.speed = 5000.0
        self.modes.live_command(["5", "0", "0", "0", "0", "0"])
        time.sleep(S.LIVE_STALE_S + 0.3)
        self.drain()
        time.sleep(0.3)
        self.assertEqual(self.drain(), [])                               # no fresh TARGET: the Pi sends nothing

    def test_stop_ends_live(self):
        self.modes.set("live")
        self.assertEqual(S.handle_line(self.arm, "STOP", self.modes), "OK STOPPED")
        self.assertEqual(self.modes.mode, "manual")


if __name__ == "__main__":
    unittest.main()
