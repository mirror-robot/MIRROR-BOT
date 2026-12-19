#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <Adafruit_PWMServoDriver.h>

constexpr char WIFI_SSID[] = "WE 2026";
constexpr char WIFI_PASSWORD[] = "P@ssw0rd";

// Change these only if the follower ESP32 is wired differently.
constexpr int SDA_PIN = 21;
constexpr int SCL_PIN = 22;
constexpr uint32_t I2C_HZ = 100000;

// ---- network profile: home router (DHCP, Pi at 192.168.1.11) OR ANY phone hotspot (iPhone, Samsung, ...).
// The board joins with DHCP first. If the gateway is NOT the home router's, it is a hotspot: the board keeps the
// gateway's first three numbers and takes the fixed last number below (Pi is always .11), so the same firmware works
// on 172.20.10.x, 192.168.43.x or whatever the phone picks. Same Wi-Fi name and password everywhere.
const IPAddress ROUTER_GATEWAY(192, 168, 1, 1);
const IPAddress ROUTER_PI_IP(192, 168, 1, 11);
constexpr uint8_t PI_LAST = 11;
constexpr uint8_t SELF_LAST = 9;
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
constexpr uint16_t FOLLOWER_PORT = 5007;
constexpr uint8_t PCA9685_ADDR = 0x40;
constexpr uint8_t VERSION = 0x03;
constexpr uint8_t MOTION = 0x01;
constexpr size_t JOINT_COUNT = 6;
constexpr uint32_t PACKET_TIMEOUT_MS = 500;
// After this much silence the Follower forgets the last sequence number, so a sender that restarted
// (Leader reset, new repeat run, Pi server restart) is heard again without restarting the Follower.
constexpr uint32_t SEQUENCE_FORGET_MS = 2000;

// MG995R servos are driven at 50 Hz. These are the calibrated pulse values
// for the current follower home pose. Verify the mechanical safe range before
// operating the assembled arm.
constexpr uint16_t SERVO_MIN_US = 500;
constexpr uint16_t SERVO_MAX_US = 3000;
constexpr uint16_t SERVO_PERIOD_US = 20000;
constexpr float PULSE_US_PER_DEGREE = 2000.0f / 180.0f;

const char *const JOINT_NAMES[JOINT_COUNT] = {
    "Base", "Shoulder", "Elbow", "Forearm", "Wrist", "Gripper"};

// Follower home pulse widths, in microseconds, for PCA9685 channels 0..5.
// These are the latest calibration values supplied for the assembly.
const uint16_t HOME_PULSE_US[JOINT_COUNT] = {
    1998, 2471, 2780, 2780, 1358, 1667};

// Set an entry to -1 when that follower joint moves opposite to the Leader.
// Elbow and Forearm are mechanically reversed on the follower arm.
const int8_t DIRECTION[JOINT_COUNT] = {1, 1, -1, -1, 1, 1};

// Conservative software limits. Refine these after mechanical testing.
const float MIN_ANGLE_DEG[JOINT_COUNT] = {0, 0, 0, 0, 0, 0};
const float MAX_ANGLE_DEG[JOINT_COUNT] = {180, 180, 180, 180, 180, 180};

Adafruit_PWMServoDriver pwm(PCA9685_ADDR);
WiFiUDP udp;
bool udpReady = false;
bool pcaReady = false;
bool haveSequence = false;
uint32_t lastPacketMs = 0;
uint16_t lastSequence = 0;
int16_t deltas[JOINT_COUNT] = {};
float commandedAngles[JOINT_COUNT] = {};

uint16_t get16(const uint8_t *in) {
  return uint16_t(in[0]) | (uint16_t(in[1]) << 8);
}

int16_t getSigned16(const uint8_t *in) {
  return int16_t(get16(in));
}

bool packetIsValid(const uint8_t *packet, size_t length) {
  return length == 22 && packet[0] == VERSION && packet[1] == MOTION;
}

bool isNewerSequence(uint16_t sequence) {
  if (!haveSequence) return true;
  return int16_t(sequence - lastSequence) > 0;
}

uint16_t pulseTicksFromMicroseconds(float pulseUs) {
  pulseUs = constrain(pulseUs, float(SERVO_MIN_US), float(SERVO_MAX_US));
  return uint16_t((pulseUs * 4096.0f) / SERVO_PERIOD_US + 0.5f);
}

void writeServoPulse(uint8_t channel, float pulseUs) {
  if (!pcaReady) return;

  pulseUs = constrain(pulseUs, float(SERVO_MIN_US), float(SERVO_MAX_US));
  commandedAngles[channel] =
      (pulseUs - SERVO_MIN_US) * 180.0f / (SERVO_MAX_US - SERVO_MIN_US);
  pwm.writeMicroseconds(channel, (uint16_t)(pulseUs + 0.5f));   // identical path to xo_squares.ino
}

void moveToHome() {
  for (uint8_t channel = 0; channel < JOINT_COUNT; ++channel) {
    writeServoPulse(channel, HOME_PULSE_US[channel]);
  }
}

void printTargets() {
  Serial.printf("seq=%u", unsigned(lastSequence));
  for (size_t i = 0; i < JOINT_COUNT; ++i) {
    const float targetPulse = HOME_PULSE_US[i] +
                              DIRECTION[i] * (deltas[i] / 100.0f) *
                                  PULSE_US_PER_DEGREE;
    Serial.printf(" | %s delta=%+0.2f target=%0.0f us", JOINT_NAMES[i],
                  deltas[i] / 100.0f, targetPulse);
  }
  Serial.println();
}

void stopFollowerSafely() {
  // Hold the last servo targets while communication is lost.
  // No new motion is applied until a fresh packet arrives.
}

void applyFollowerTargets() {
  for (uint8_t channel = 0; channel < JOINT_COUNT; ++channel) {
    const float deltaDegrees = deltas[channel] / 100.0f;
    const float targetPulse = HOME_PULSE_US[channel] +
                              DIRECTION[channel] * deltaDegrees *
                                  PULSE_US_PER_DEGREE;
    writeServoPulse(channel, targetPulse);
  }
}

void setup() {
  Serial.begin(115200);
  Wire.begin(SDA_PIN, SCL_PIN, I2C_HZ);

  pcaReady = pwm.begin();
  // Some PCA9685 library versions call Wire.begin() internally. Restore the
  // explicitly selected ESP32 pins before using the controller.
  Wire.begin(SDA_PIN, SCL_PIN, I2C_HZ);
  if (!pcaReady) {
    Serial.println("PCA9685 not found; motors disabled");
  } else {
    // Same oscillator setting as the X-O sketch (xo_squares.ino). The X-O poses were calibrated with it and
    // with pwm.writeMicroseconds(), so the Follower must drive the servos the same way.
    pwm.setOscillatorFrequency(31690000);
    pwm.setPWMFreq(50);
    delay(10);
    moveToHome();
    Serial.println("PCA9685 ready; follower moved to home angles");
  }

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    noteNetworkLost();
    if (udpReady) udp.stop();
    udpReady = false;
    stopFollowerSafely();
    delay(100);
    return;
  }

  if (!settleNetworkProfile()) {
    delay(100);
    return;
  }

  if (!udpReady) {
    udpReady = udp.begin(FOLLOWER_PORT) == 1;
    if (!udpReady) {
      delay(100);
      return;
    }

    Serial.print("Follower IP ");
    Serial.println(WiFi.localIP());
    Serial.println("Waiting for Raspberry Pi motion packets");
  }

  const int packetLength = udp.parsePacket();
  if (packetLength > 0) {
    uint8_t packet[22] = {};
    const int received = udp.read(packet, sizeof(packet));
    const IPAddress sender = udp.remoteIP();

    while (udp.available()) udp.read();

    if (sender == PI_IP && received == sizeof(packet) &&
        packetIsValid(packet, sizeof(packet))) {
      const uint16_t sequence = get16(packet + 2);
      if (isNewerSequence(sequence)) {
        lastSequence = sequence;
        haveSequence = true;

        for (size_t i = 0; i < JOINT_COUNT; ++i) {
          deltas[i] = getSigned16(packet + 6 + 2 * i);
        }

        lastPacketMs = millis();
        applyFollowerTargets();
        printTargets();
      }
    }
  }

  if (lastPacketMs == 0 || millis() - lastPacketMs > PACKET_TIMEOUT_MS) {
    stopFollowerSafely();
  }

  if (haveSequence && millis() - lastPacketMs > SEQUENCE_FORGET_MS) {
    haveSequence = false;
    Serial.println("No packets for 2 s: sequence forgotten, the next sender is accepted");
  }

  delay(2);
}
