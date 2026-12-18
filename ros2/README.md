# ROS 2 on the Raspberry Pi

The package `mirror_pi` runs the existing Pi code as ROS 2 nodes and adds the second ESP (accessory).
The plain-Python code in the repo root (`raspi_xo_server.py`, `leader_udp_test.py`, `raspi_accessory.py`) is reused, not
copied, and it still runs without ROS. **This package has not been run on a real ROS 2 install yet**: the logic is tested
with a fake `rclpy` (`tests/test_ros_nodes_stub.py`), the ROS wiring itself needs the check at the bottom.

## Nodes (namespace `mirror`)

| Node | Does | Topics |
|---|---|---|
| `arm` | XO moves, model, Mirror / Learn / Repeat, and the TCP bridge on port 5050 (the laptop panel and `xo_game.py` keep working) | `arm/command` (String in), `arm/reply`, `arm/status` (JSON), `arm/deltas` (Int16MultiArray), `accessory/mode` (Int32 out) |
| `accessory` | TCP server on 5005 for the second ESP; the ESP connects to the Pi | `accessory/mode` (Int32 in: 1 or 2), `accessory/status` (JSON) |

`arm/command` takes the same words as the TCP server: `HOME`, `MID`, `PICK`, `PLAY 4`, `DANCE`, `PLAYAI XO..X....`,
`MODE MIRROR`, `MODE LEARN wave`, `MODE REPEAT wave`, `MODE MANUAL`, `STOP`, and `ACC 1` / `ACC 2` for the second ESP.

## Install (Ubuntu 24.04 + Jazzy; on Ubuntu 22.04 use `humble` in the names)
ROS 2 binary packages are built for Ubuntu, not for Raspberry Pi OS. If the Pi runs Raspberry Pi OS, flash Ubuntu 24.04
(or 22.04) first, or tell me and we pick another way.
```
sudo apt install ros-jazzy-ros-base python3-colcon-common-extensions
source /opt/ros/jazzy/setup.bash
cd ~/Mirror_robot/MIRROR-BOT/ros2
colcon build --symlink-install        # --symlink-install lets the nodes find raspi_xo_server.py in the repo
source install/setup.bash
```
Without `--symlink-install`: `export MIRROR_REPO=~/Mirror_robot/MIRROR-BOT`.

## Run
```
ros2 launch mirror_pi mirror.launch.py              # add dry:=true to send no packets to the Follower
```
Do not run `python3 raspi_xo_server.py` at the same time: the `arm` node already listens on 5050.

## Check (do these once, in order)
```
ros2 node list                                       # /mirror/arm and /mirror/accessory
ros2 topic echo /mirror/arm/status --once            # JSON with mode "manual"
ros2 topic pub --once /mirror/arm/command std_msgs/msg/String "{data: 'HOME'}"
ros2 topic echo /mirror/arm/reply --once             # OK xo_home
ros2 topic pub --once /mirror/accessory/mode std_msgs/msg/Int32 "{data: 2}"
ros2 topic echo /mirror/accessory/status --once      # clients: [the ESP's address], confirmed: 2
```
From the laptop everything still works the old way: `python xo_pi_client.py check`, the control panel (it has an
Accessory card), `python xo_game.py --pi`.

## The second ESP
Sketch: `firmware/Accessory_esp/AccessoryV1/AccessoryV1.ino`. Enter the Wi-Fi name and password at the top (they are not
stored in the repo), then flash it. It connects to the Pi at 192.168.1.11:5005, applies mode 1 or 2 and answers `OK MODE n`.
Its PCA9685 uses oscillator 27000000 as in the original sketch; if its angles are off compared with the Follower's board,
that value is the first thing to tune.
