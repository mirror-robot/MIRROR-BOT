import json
import tempfile
import unittest
from pathlib import Path

import leader_udp_test as controller


class PacketTests(unittest.TestCase):
    def test_packet_round_trip_preserves_signed_deltas(self):
        deltas = (123, -456, 0, -32768, 32767, 42)

        packet = controller.build_motion_packet(65535, deltas)
        decoded = controller.decode_motion_packet(
            packet, sender=controller.LEADER_ENDPOINT
        )

        self.assertEqual(decoded.sequence, 65535)
        self.assertEqual(decoded.deltas, deltas)

    def test_invalid_packet_is_rejected(self):
        packet = controller.build_motion_packet(1, (0,) * 6)

        self.assertIsNone(
            controller.decode_motion_packet(packet[:-1], controller.LEADER_ENDPOINT)
        )
        self.assertIsNone(
            controller.decode_motion_packet(
                bytes([99]) + packet[1:], controller.LEADER_ENDPOINT
            )
        )
        invalid_flags = bytearray(packet)
        invalid_flags[1] = 0
        self.assertIsNone(
            controller.decode_motion_packet(bytes(invalid_flags), controller.LEADER_ENDPOINT)
        )
        self.assertIsNone(
            controller.decode_motion_packet(packet, ("192.168.1.20", 5006))
        )

    def test_sequence_generator_wraps_at_sixteen_bits(self):
        generator = controller.SequenceGenerator(65535)

        self.assertEqual(generator.next(), 65535)
        self.assertEqual(generator.next(), 0)
        self.assertEqual(generator.next(), 1)


class MotionFileTests(unittest.TestCase):
    def test_pulse_targets_convert_to_signed_deltas(self):
        pulses = [1912, 882, 1620, 852, 1297, 1107]

        self.assertEqual(
            controller.pulse_targets_to_deltas(pulses),
            (-2508, -15101, 11909, 18125, -1725, -6044),
        )

    def test_pulse_calibrated_file_uses_pulses_over_stale_deltas(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "calibrated.json"
            path.write_text(
                json.dumps(
                    {
                        "format": 1,
                        "joints": list(controller.JOINTS),
                        "source_pulses_us": [1912, 882, 1620, 852, 1297, 1107],
                        "samples": [{"t_ms": 0, "deltas": [0] * 6}],
                    }
                ),
                encoding="utf-8",
            )

            loaded = controller.load_motion(path)

        self.assertEqual(loaded[0]["deltas"], [-2508, -15101, 11909, 18125, -1725, -6044])

    def test_motion_file_round_trip_preserves_timing_and_negative_values(self):
        samples = [
            {"t_ms": 0, "deltas": [0, -10, 20, -30, 40, -50]},
            {"t_ms": 125, "deltas": [1, -11, 21, -31, 41, -51]},
        ]

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "wave.json"
            controller.save_motion(path, samples)

            loaded = controller.load_motion(path)

        self.assertEqual(loaded, samples)

    def test_invalid_motion_samples_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.json"
            path.write_text(
                json.dumps(
                    {
                        "format": 1,
                        "joints": list(controller.JOINTS),
                        "samples": [
                            {"t_ms": 10, "deltas": [0, 1, 2, 3, 4, 5]},
                            {"t_ms": 5, "deltas": [0, 1, 2, 3, 4]},
                        ],
                    }
                ),
                encoding="utf-8",
            )

            with self.assertRaises(ValueError):
                controller.load_motion(path)


if __name__ == "__main__":
    unittest.main()
