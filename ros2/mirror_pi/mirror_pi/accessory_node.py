"""ROS 2 node for the second ESP (two servos on a PCA9685, modes 1 and 2).

The Pi is the TCP server (port 5005); the ESP connects out to it, so the ESP's own address is not needed.

    accessory/mode    std_msgs/Int32   in   1 or 2: pushed to every connected ESP (and again whenever one connects)
    accessory/status  std_msgs/String  out  JSON once a second: wanted mode, mode the ESP confirmed, connected ESPs
"""
import json

import rclpy
from rclpy.node import Node
from std_msgs.msg import Int32, String

from mirror_pi import repo

repo.add_to_path()
import raspi_accessory  # noqa: E402


class AccessoryNode(Node):
    def __init__(self):
        super().__init__("accessory")
        self.declare_parameter("host", "0.0.0.0")
        self.declare_parameter("port", raspi_accessory.PORT)
        self.server = raspi_accessory.AccessoryServer(self.get_parameter("host").value,
                                                      self.get_parameter("port").value).start()
        self.create_subscription(Int32, "accessory/mode", self._on_mode, 10)
        self.status_pub = self.create_publisher(String, "accessory/status", 10)
        self.create_timer(1.0, self._publish_status)
        self.get_logger().info(f"accessory node: ESP connects to TCP {self.server.port}")

    def _on_mode(self, msg):
        try:
            sent = self.server.set_mode(msg.data)
            self.get_logger().info(f"mode {msg.data} sent to {sent} ESP(s)")
        except ValueError as error:
            self.get_logger().warning(str(error))

    def _publish_status(self):
        self.status_pub.publish(String(data=json.dumps(self.server.status())))


def main(args=None):
    rclpy.init(args=args)
    node = AccessoryNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.server.stop()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
