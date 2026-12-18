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

const IPAddress PI_IP(192, 168, 1, 11);
constexpr uint16_t FOLLOWER_PORT = 5007;
constexpr uint8_t PCA9685_ADDR = 0x40;
constexpr uint8_t VERSION = 0x03;
constexpr uint8_t MOTION = 0x01;
constexpr size_t JOINT_COUNT = 6;
constexpr uint32_t PACKET_TIMEOUT_MS = 500;

// MG995R servos are driven at 50 Hz. Confirm the real safe pulse limits on
// the assembled arm before allowing the full 0..180 degree range.
constexpr uint16_t SERVO_MIN_US = 500;
constexpr uint16_t SERVO_MAX_US = 2500;
constexpr uint16_t SERVO_PERIOD_US = 20000;

const char *const JOINT_NAMES[JOINT_COUNT] = {
    "Base", "Shoulder", "Elbow", "Forearm", "Wrist", "Gripper"};

// Follower starting positions, in degrees, for PCA9685 channels 0..5.
// These are the offsets supplied for the current mechanical assembly.
const float HOME_ANGLE_DEG[JOINT_COUNT] = {
    117.0f, 155.0f, 180.0f, 180.0f, 65.0f, 90.0f};

// Set an entry to -1 when that follower joint moves opposite to the Leader.
// Elbow and Forearm are mechanically reversed on the follower arm.
const int8_t DIRECTION[JOINT_COUNT] = {1, -1, -1, -1, 1, 1};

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

uint16_t pulseTicksFromDegrees(float degrees) {
  degrees = constrain(degrees, 0.0f, 180.0f);
  const float pulseUs = SERVO_MIN_US +
                        (degrees / 180.0f) * (SERVO_MAX_US - SERVO_MIN_US);
  return uint16_t((pulseUs * 4096.0f) / SERVO_PERIOD_US + 0.5f);
}

void writeServoAngle(uint8_t channel, float degrees) {
  if (!pcaReady) return;

  degrees = constrain(degrees, MIN_ANGLE_DEG[channel], MAX_ANGLE_DEG[channel]);
  commandedAngles[channel] = degrees;
  pwm.setPWM(channel, 0, pulseTicksFromDegrees(degrees));
}

void moveToHome() {
  for (uint8_t channel = 0; channel < JOINT_COUNT; ++channel) {
    writeServoAngle(channel, HOME_ANGLE_DEG[channel]);
  }
}

void printTargets() {
  Serial.printf("seq=%u", unsigned(lastSequence));
  for (size_t i = 0; i < JOINT_COUNT; ++i) {
    Serial.printf(" | %s delta=%+0.2f target=%0.2f deg", JOINT_NAMES[i],
                  deltas[i] / 100.0f, commandedAngles[i]);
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
    const float target = HOME_ANGLE_DEG[channel] +
                         DIRECTION[channel] * deltaDegrees;
    writeServoAngle(channel, target);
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
    pwm.setOscillatorFrequency(27000000);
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
    if (udpReady) udp.stop();
    udpReady = false;
    stopFollowerSafely();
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

  delay(2);
}