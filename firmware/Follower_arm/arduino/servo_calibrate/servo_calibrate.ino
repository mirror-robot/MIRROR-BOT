#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>

constexpr char WIFI_SSID[] = "WE 2026";
constexpr char WIFI_PASSWORD[] = "P@ssw0rd";

// The Raspberry Pi forwards leader deltas to the follower on this port.
const IPAddress PI_IP(192, 168, 1, 11);
constexpr uint16_t FOLLOWER_PORT = 5007;
constexpr uint8_t VERSION = 0x03;
constexpr uint8_t MOTION = 0x01;
constexpr size_t JOINT_COUNT = 6;
constexpr uint32_t PACKET_TIMEOUT_MS = 500;

const char *const JOINT_NAMES[JOINT_COUNT] = {
    "Base", "Shoulder", "Elbow", "Forearm", "Wrist", "Gripper"};

WiFiUDP udp;
bool udpReady = false;
uint32_t lastPacketMs = 0;
uint16_t lastSequence = 0;
int16_t deltas[JOINT_COUNT] = {};

uint16_t get16(const uint8_t *in) {
  return uint16_t(in[0]) | (uint16_t(in[1]) << 8);
}

int16_t getSigned16(const uint8_t *in) {
  return int16_t(get16(in));
}

bool packetIsValid(const uint8_t *packet, size_t length) {
  return length == 22 && packet[0] == VERSION && packet[1] == MOTION;
}

void printTargets() {
  Serial.printf("seq=%u", unsigned(lastSequence));
  for (size_t i = 0; i < JOINT_COUNT; ++i) {
    Serial.printf(" | %s %+0.2f deg", JOINT_NAMES[i], deltas[i] / 100.0f);
  }
  Serial.println();
}

void stopFollowerSafely() {
  // Motor output is intentionally not implemented until the follower
  // actuator type, pins, limits, and offsets are confirmed.
}

void applyFollowerTargets() {
  // TODO: convert deltas[i] plus per-joint offsets into safe motor targets.
  // Do not add motor commands until the follower wiring is confirmed.
}

void setup() {
  Serial.begin(115200);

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
      lastSequence = get16(packet + 2);
      for (size_t i = 0; i < JOINT_COUNT; ++i) {
        deltas[i] = getSigned16(packet + 6 + 2 * i);
      }

      lastPacketMs = millis();
      printTargets();
      applyFollowerTargets();
    }
  }

  if (lastPacketMs == 0 || millis() - lastPacketMs > PACKET_TIMEOUT_MS) {
    stopFollowerSafely();
  }

  delay(2);
}