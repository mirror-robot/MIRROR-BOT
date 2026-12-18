"""ROS 2 node for the arm: the whole raspi_xo_server (XO moves, model, Mirror/Learn/Repeat modes) behind topics.

Topics (node namespace `mirror`, so /mirror/arm/...):
    arm/command  std_msgs/String  in   one command line, same words as the TCP server: HOME, PLAY 4, MODE MIRROR, STOP ...
    arm/reply    std_msgs/String  out  the answer to each command ("OK ..." / "ERR ...")
    arm/status   std_msgs/String  out  JSON once a second (pose, mode, Follower ping, accessory ...)
    arm/deltas   std_msgs/Int16MultiArray out  where the Follower is now (6 joint deltas, centidegrees)
    accessory/mode std_msgs/Int32 out  what ACC 1 / ACC 2 asks of the accessory node

The TCP server on `bridge_port` (5050) keeps running, so the laptop control panel and xo_game.py work unchanged.
"""
import json
import queue
import threading

import rclpy
from rclpy.node import Node
from std_msgs.msg import Int16MultiArray, Int32, String

from mirror_pi import repo

repo.add_to_path()
import raspi_xo_server as S  # noqa: E402


class ArmNode(Node):
    def __init__(self):
        super().__init__("arm")
        self.declare_parameter("follower", "192.168.1.9:5007")
        self.declare_parameter("speed_dps", 60.0)
        self.declare_parameter("bridge_port", 5050)
        self.declare_parameter("leader_port", 5005)
        self.declare_parameter("dry", False)

        host, _, port = self.get_parameter("follower").value.partition(":")
        self.arm = S.Arm((host, int(port or 5007)), dry=self.get_parameter("dry").value,
                         speed_dps=self.get_parameter("speed_dps").value)
        self.modes = S.Modes(self.arm, leader_port=self.get_parameter("leader_port").value)
        self.accessory_status = {}
        self.hooks = {"ACC": self._acc}

        self.reply_pub = self.create_publisher(String, "arm/reply", 10)
        self.status_pub = self.create_publisher(String, "arm/status", 10)
        self.deltas_pub = self.create_publisher(Int16MultiArray, "arm/deltas", 10)
        self.acc_pub = self.create_publisher(Int32, "accessory/mode", 10)
        self.create_subscription(String, "arm/command", self._on_command, 10)
        self.create_subscription(String, "accessory/status", self._on_accessory_status, 10)
        self.create_timer(1.0, self._publish_status)

        self.jobs = queue.Queue()                                   # moves block, so they run one at a time off this thread
        threading.Thread(target=self._worker, daemon=True).start()

        self.bridge = S.Server(("0.0.0.0", self.get_parameter("bridge_port").value), S.Handler)
        self.bridge.arm, self.bridge.modes, self.bridge.hooks = self.arm, self.modes, self.hooks
        threading.Thread(target=self.bridge.serve_forever, daemon=True).start()
        self.get_logger().info(f"arm node ready; TCP bridge on {self.get_parameter('bridge_port').value}")

    # -- ACC <1|2>: ask the accessory node
    def _acc(self, args):
        if not args:
            return "OK " + json.dumps(self.accessory_status)
        mode = int(args[0])
        if mode not in (1, 2):
            return "ERR accessory mode must be 1 or 2"
        self.acc_pub.publish(Int32(data=mode))
        return f"OK ACC {mode} requested"

    def _on_accessory_status(self, msg):
        try:
            self.accessory_status = json.loads(msg.data)
        except ValueError:
            pass

    # -- commands from the topic
    def _on_command(self, msg):
        line = msg.data.strip()
        if line.split()[:1] == ["STOP"]:                            # never wait behind a running move
            self._run(line)
        else:
            self.jobs.put(line)

    def _worker(self):
        while True:
            self._run(self.jobs.get())

    def _run(self, line):
        reply = S.handle_line(self.arm, line, self.modes, self.hooks)
        self.get_logger().info(f"{line!r} -> {reply[:80]}")
        self.reply_pub.publish(String(data=reply))

    def _publish_status(self):
        data = self.arm.status()
        data.update(self.modes.status())
        data["accessory"] = self.accessory_status
        self.status_pub.publish(String(data=json.dumps(data)))
        self.deltas_pub.publish(Int16MultiArray(data=[int(v) for v in self.arm.deltas]))

    def close(self):
        self.modes.set("manual")
        self.bridge.shutdown()
        self.bridge.server_close()


def main(args=None):
    rclpy.init(args=args)
    node = ArmNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.close()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
