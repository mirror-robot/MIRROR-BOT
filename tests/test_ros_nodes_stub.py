"""The ROS 2 nodes with a FAKE rclpy (ROS is not installed on a laptop): checks the wiring, not ROS itself.
Real ROS 2 is checked on the Pi with the steps in ros2/README.md."""
import json
import sys
import time
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ros2" / "mirror_pi"))


class FakeNode:
    def __init__(self, name):
        self.params, self.subs, self.pubs, self.timers = {}, {}, {}, []

    def declare_parameter(self, name, default):
        self.params[name] = default

    def get_parameter(self, name):
        return types.SimpleNamespace(value=self.params[name])

    def get_logger(self):
        return types.SimpleNamespace(info=lambda *a: None, warning=lambda *a: None)

    def create_publisher(self, kind, topic, depth):
        pub = types.SimpleNamespace(topic=topic, sent=[], publish=lambda m, _s=None: None)
        pub.publish = lambda m, _p=pub: _p.sent.append(m)
        self.pubs[topic] = pub
        return pub

    def create_subscription(self, kind, topic, callback, depth):
        self.subs[topic] = callback

    def create_timer(self, period, callback):
        self.timers.append(callback)


class Msg:
    def __init__(self, data=None):
        self.data = data


def install_fakes():
    rclpy = types.ModuleType("rclpy")
    node = types.ModuleType("rclpy.node")
    node.Node = FakeNode
    std = types.ModuleType("std_msgs")
    msg = types.ModuleType("std_msgs.msg")
    msg.String = msg.Int32 = msg.Int16MultiArray = Msg
    sys.modules.update({"rclpy": rclpy, "rclpy.node": node, "std_msgs": std, "std_msgs.msg": msg})


install_fakes()
from mirror_pi import accessory_node, arm_node  # noqa: E402


def wait_for(condition, seconds=3.0):
    end = time.time() + seconds
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.02)
    return False


class ArmNodeTest(unittest.TestCase):
    def setUp(self):
        orig = arm_node.ArmNode.__init__

        def patched(node):
            FakeNode.__init__(node, "arm")
            node.declare_parameter = lambda n, d, _o=node.declare_parameter: _o(n, {"bridge_port": 0, "dry": True,
                                                                                   "leader_port": 0}.get(n, d))
            orig(node)
        self.orig = orig
        arm_node.ArmNode.__init__ = patched
        self.node = arm_node.ArmNode()

    def tearDown(self):
        self.node.close()
        arm_node.ArmNode.__init__ = self.orig

    def test_command_topic_runs_the_command_and_publishes_the_reply(self):
        self.node.subs["arm/command"](Msg("HOME"))
        replies = self.node.pubs["arm/reply"].sent
        self.assertTrue(wait_for(lambda: replies))
        self.assertEqual(replies[0].data, "OK xo_home")

    def test_acc_command_publishes_the_accessory_mode(self):
        self.node.subs["arm/command"](Msg("ACC 2"))
        self.assertTrue(wait_for(lambda: self.node.pubs["arm/reply"].sent))
        self.assertEqual(self.node.pubs["accessory/mode"].sent[0].data, 2)
        self.assertTrue(self.node.pubs["arm/reply"].sent[0].data.startswith("OK ACC 2"))

    def test_status_is_json_and_deltas_have_six_values(self):
        self.node.subs["accessory/status"](Msg(json.dumps({"mode": 2, "clients": ["1.2.3.4"]})))
        self.node.timers[0]()
        status = json.loads(self.node.pubs["arm/status"].sent[-1].data)
        self.assertEqual(status["mode"], "manual")
        self.assertEqual(status["accessory"]["clients"], ["1.2.3.4"])
        self.assertEqual(len(self.node.pubs["arm/deltas"].sent[-1].data), 6)


class AccessoryNodeTest(unittest.TestCase):
    def test_mode_topic_reaches_the_server_and_status_is_published(self):
        orig = accessory_node.AccessoryNode.__init__

        def patched(node):
            FakeNode.__init__(node, "accessory")
            node.declare_parameter = lambda n, d, _o=node.declare_parameter: _o(n, {"host": "127.0.0.1", "port": 0}.get(n, d))
            orig(node)
        accessory_node.AccessoryNode.__init__ = patched
        try:
            node = accessory_node.AccessoryNode()
            node.subs["accessory/mode"](Msg(2))
            self.assertEqual(node.server.status()["mode"], 2)
            node.subs["accessory/mode"](Msg(9))                 # refused, the old mode stays
            self.assertEqual(node.server.status()["mode"], 2)
            node.timers[0]()
            self.assertEqual(json.loads(node.pubs["accessory/status"].sent[-1].data)["mode"], 2)
            node.server.stop()
        finally:
            accessory_node.AccessoryNode.__init__ = orig


if __name__ == "__main__":
    unittest.main()
