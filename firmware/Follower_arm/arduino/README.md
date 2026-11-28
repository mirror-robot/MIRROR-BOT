# Arduino IDE version

Sketch: `follower_servo_test/follower_servo_test.ino` (open this file in the Arduino IDE).

The `.h` files in the sketch folder are the **only** copy (the Arduino IDE only finds headers in the sketch folder). Edit them here.

## One-time setup

1. Install the CP210x USB driver (see top-level README / team notes) so a COM port appears.
2. Arduino IDE, File, Preferences, "Additional boards manager URLs":
   `https://espressif.github.io/arduino-esp32/package_esp32_index.json`
3. Tools, Board, Boards Manager: install **esp32 by Espressif Systems**.
4. Sketch, Include Library, Manage Libraries: install
   - **Adafruit PWM Servo Driver Library** (accept "Install all" for Adafruit BusIO)
   - **ArduinoJson** by Benoit Blanchon, version **7.x**

## Upload

- Tools, Board: **ESP32 Dev Module**
- Tools, Port: the CP210x COM port
- Click Upload. If it stalls at "Connecting....", hold the **BOOT** button until it starts.

## Test in the Serial Monitor

Set the monitor to **115200 baud** and line ending **Newline**.

| Type | Expect |
|---|---|
| (press EN) | `PCA9685 OK at 0x40, 50 Hz.` and `...Servo idle until a valid command.` |
| `90` | `ACCEPTED: angle=90.0 pulse=1500us ticks=307` |
| `200` | `REJECTED: angle 200.0 outside [0.0, 180.0]` |
| `{"seq":1,"joint":0,"angle":45}` | `{"seq":1,"status":"accepted",...}` (use a higher `seq` each time) |

Close the Serial Monitor before running `tools/send_angle.py` (one program per port).
