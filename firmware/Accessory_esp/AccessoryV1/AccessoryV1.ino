// AccessoryV1: the second ESP. Two servos on a PCA9685 (channels 0 and 1), two modes sent by the Raspberry Pi.
// The Pi is the TCP SERVER (192.168.1.11:5005, raspi_accessory.py / the ROS 2 accessory_node); this ESP connects
// OUT to it, so nobody needs to know this ESP's address. Pi -> ESP: "1\n" or "2\n". ESP -> Pi: "OK MODE n\n".
// Fill in WIFI_SSID / WIFI_PASSWORD below (they are not stored in the repo).
#include <WiFi.h>
#include <Wire.h>
#include <Adafruit_PWMServoDriver.h>

const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

const char* PI_IP = "192.168.1.11";
const uint16_t PI_PORT = 5005;

WiFiClient client;
Adafruit_PWMServoDriver pwm = Adafruit_PWMServoDriver(0x40);

const uint16_t SERVO_MIN_US = 500;   // ~0 degrees
const uint16_t SERVO_MAX_US = 2500;  // ~180 degrees
const float PWM_FREQ_HZ = 50.0;

const uint8_t CH_MOTOR_0 = 0;
const uint8_t CH_MOTOR_1 = 1;

struct ModeAngles {
  float ch0;
  float ch1;
};

// CH1 is higher (upwards) in MODE_1 than in MODE_2
const ModeAngles MODE_1 = {30.0, 150.0};
const ModeAngles MODE_2 = {150.0, 45.0};

uint16_t angleToTicks(float angle) {
  angle = constrain(angle, 0.0, 180.0);
  float pulseUs = SERVO_MIN_US + (angle / 180.0) * (SERVO_MAX_US - SERVO_MIN_US);
  float periodUs = 1000000.0 / PWM_FREQ_HZ;
  return static_cast<uint16_t>((pulseUs / periodUs) * 4096.0);
}

void setServoAngle(uint8_t channel, float angle) {
  pwm.setPWM(channel, 0, angleToTicks(angle));
}

bool applyMode(int mode) {
  if (mode == 1) {
    setServoAngle(CH_MOTOR_0, MODE_1.ch0);
    setServoAngle(CH_MOTOR_1, MODE_1.ch1);
    Serial.println("Mode 1 (CH1 up)");
    return true;
  }
  if (mode == 2) {
    setServoAngle(CH_MOTOR_0, MODE_2.ch0);
    setServoAngle(CH_MOTOR_1, MODE_2.ch1);
    Serial.println("Mode 2");
    return true;
  }
  return false;
}

void ensureWiFi() {
  if (WiFi.status() == WL_CONNECTED) return;
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("Connecting WiFi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.printf("\nWiFi OK, ESP IP: %s\n", WiFi.localIP().toString().c_str());
}

void ensurePiConnection() {
  if (client.connected()) return;
  client.stop();
  Serial.printf("Connecting to Pi %s:%u...\n", PI_IP, PI_PORT);
  if (client.connect(PI_IP, PI_PORT)) {
    Serial.println("Connected to Pi");
  } else {
    delay(2000);
  }
}

void setup() {
  Serial.begin(115200);
  Wire.begin();  // ESP32 default: SDA=21, SCL=22

  pwm.begin();
  pwm.setOscillatorFrequency(27000000);
  pwm.setPWMFreq(PWM_FREQ_HZ);
  delay(10);
  applyMode(1);

  ensureWiFi();
}

void loop() {
  ensureWiFi();
  ensurePiConnection();

  static String line = "";
  while (client.connected() && client.available()) {
    char c = client.read();
    if (c == '\n' || c == '\r') {
      line.trim();
      if (line == "1" || line == "MODE1") {
        applyMode(1);
        client.println("OK MODE 1");
      } else if (line == "2" || line == "MODE2") {
        applyMode(2);
        client.println("OK MODE 2");
      }
      line = "";
    } else {
      line += c;
    }
  }
  delay(5);
}
