// AccessoryV1: the second ESP. Two servos on a PCA9685 (channels 0 and 1), two modes sent by the Raspberry Pi.
// The Pi is the TCP SERVER (192.168.1.11:5005, raspi_accessory.py / the ROS 2 accessory_node); this ESP connects
// OUT to it, so nobody needs to know this ESP's address. Pi -> ESP: "1\n" or "2\n". ESP -> Pi: "OK MODE n\n".
// Fill in WIFI_SSID / WIFI_PASSWORD below (they are not stored in the repo).
#include <WiFi.h>
#include <Wire.h>
#include <Adafruit_PWMServoDriver.h>

const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// ---- network profile: home router (DHCP, Pi at 192.168.1.11) OR ANY phone hotspot (iPhone, Samsung, ...).
// The board joins with DHCP first. If the gateway is NOT the home router's, it is a hotspot: the board keeps the
// gateway's first three numbers and takes the fixed last number below (Pi is always .11), so the same firmware works
// on 172.20.10.x, 192.168.43.x or whatever the phone picks. Same Wi-Fi name and password everywhere.
const IPAddress ROUTER_GATEWAY(192, 168, 1, 1);
const IPAddress ROUTER_PI_IP(192, 168, 1, 11);
constexpr uint8_t PI_LAST = 11;
constexpr uint8_t SELF_LAST = 13;
IPAddress hotspotGateway(0, 0, 0, 0);
IPAddress hotspotMask(255, 255, 255, 0);
IPAddress PI_IP = ROUTER_PI_IP;
bool staticApplied = false;
bool profileDone = false;
unsigned long lostSinceMs = 0;

// Call while Wi-Fi is down. After 20 s without Wi-Fi on a fixed address, go back to DHCP (we may be back on the router).
void noteNetworkLost() {
  profileDone = false;
  if (lostSinceMs == 0) lostSinceMs = millis();
  if (staticApplied && millis() - lostSinceMs > 20000) {
    WiFi.disconnect();
    WiFi.config(IPAddress(0, 0, 0, 0), IPAddress(0, 0, 0, 0), IPAddress(0, 0, 0, 0));
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    staticApplied = false;
    lostSinceMs = millis();
  }
}

// Call while Wi-Fi is up. Returns false while it is reconnecting with the fixed address.
bool settleNetworkProfile() {
  lostSinceMs = 0;
  if (profileDone) return true;
  const IPAddress gw = WiFi.gatewayIP();
  if (!staticApplied && gw != ROUTER_GATEWAY && gw[0] != 0 && gw[3] == 1) {
    hotspotGateway = gw;
    hotspotMask = WiFi.subnetMask();
    if (hotspotMask[0] == 0) hotspotMask = IPAddress(255, 255, 255, 0);
    PI_IP = IPAddress(gw[0], gw[1], gw[2], PI_LAST);
    const IPAddress self(gw[0], gw[1], gw[2], SELF_LAST);
    if (WiFi.localIP() != self) {
      WiFi.disconnect();
      WiFi.config(self, hotspotGateway, hotspotMask);
      WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
      staticApplied = true;
      return false;
    }
  } else if (staticApplied) {
    PI_IP = IPAddress(hotspotGateway[0], hotspotGateway[1], hotspotGateway[2], PI_LAST);
  } else {
    PI_IP = ROUTER_PI_IP;
  }
  profileDone = true;
  return true;
}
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

int currentAngle0 = 30;
int currentAngle1 = 150;

// "M 90 45" moves motor 0 to 90 and motor 1 to 45 degrees; "-" keeps a motor where it is. Replies "OK MOVE a b".
void handleMove(const String& line) {
  String a = line.substring(2);
  a.trim();
  int space = a.indexOf(' ');
  if (space < 0) return;
  String first = a.substring(0, space);
  String second = a.substring(space + 1);
  second.trim();
  if (first != "-") {
    currentAngle0 = constrain(first.toInt(), 0, 180);
    setServoAngle(CH_MOTOR_0, currentAngle0);
  }
  if (second != "-") {
    currentAngle1 = constrain(second.toInt(), 0, 180);
    setServoAngle(CH_MOTOR_1, currentAngle1);
  }
  Serial.printf("Move %d %d\n", currentAngle0, currentAngle1);
  client.printf("OK MOVE %d %d\n", currentAngle0, currentAngle1);
}

bool applyMode(int mode) {
  if (mode == 1) {
    currentAngle0 = MODE_1.ch0;
    currentAngle1 = MODE_1.ch1;
    setServoAngle(CH_MOTOR_0, MODE_1.ch0);
    setServoAngle(CH_MOTOR_1, MODE_1.ch1);
    Serial.println("Mode 1 (CH1 up)");
    return true;
  }
  if (mode == 2) {
    currentAngle0 = MODE_2.ch0;
    currentAngle1 = MODE_2.ch1;
    setServoAngle(CH_MOTOR_0, MODE_2.ch0);
    setServoAngle(CH_MOTOR_1, MODE_2.ch1);
    Serial.println("Mode 2");
    return true;
  }
  return false;
}

// true when Wi-Fi is up and the network profile (router / hotspot) is settled
bool ensureWiFi() {
  if (WiFi.status() == WL_CONNECTED) {
    return settleNetworkProfile();
  }
  noteNetworkLost();
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("Connecting WiFi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
    noteNetworkLost();
  }
  Serial.printf("\nWiFi OK, ESP IP: %s\n", WiFi.localIP().toString().c_str());
  return false;                                           // the next loop settles the profile
}

void ensurePiConnection() {
  if (client.connected()) return;
  client.stop();
  Serial.printf("Connecting to Pi %s:%u...\n", PI_IP.toString().c_str(), PI_PORT);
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
  if (!ensureWiFi()) {
    delay(100);
    return;
  }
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
      } else if (line.startsWith("M ")) {
        handleMove(line);
      }
      line = "";
    } else {
      line += c;
    }
  }
  delay(5);
}
