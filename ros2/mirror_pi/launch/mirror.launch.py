from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument("follower", default_value="192.168.1.9:5007"),
        DeclareLaunchArgument("dry", default_value="false", description="true = send no packets to the Follower"),
        Node(package="mirror_pi", executable="arm_node", name="arm", namespace="mirror", output="screen",
             parameters=[{"follower": LaunchConfiguration("follower"), "dry": LaunchConfiguration("dry")}]),
        Node(package="mirror_pi", executable="accessory_node", name="accessory", namespace="mirror", output="screen"),
    ])
