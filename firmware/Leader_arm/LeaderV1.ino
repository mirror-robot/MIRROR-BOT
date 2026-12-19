#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <WiFiUdp.h>

constexpr char WIFI_SSID[] = "WE 2026";
constexpr char WIFI_PASSWORD[] = "P@ssw0rd";

// Matches the working I2C diagnostic sketch.
constexpr int SDA_PIN = 22;
constexpr int SCL_PIN = 21;
constexpr uint32_t I2C_HZ = 100000;

constexpr uint16_t PI_PORT = 5005;
constexpr uint16_t LEADER_PORT = 5006;
constexpr uint8_t MUX_ADDR = 0x70;
constexpr uint8_t SENSOR_ADDR = 0x36;
constexpr uint8_t ANGLE_REGISTER = 0x0C;
constexpr uint8_t VERSION = 0x03;
constexpr uint8_t MOTION = 0x01;
constexpr size_t JOINT_COUNT = 6;

WiFiUDP udp;
bool udpReady = false;
uint16_t sequence = 0;
uint16_t lastAngles[JOINT_COUNT] = {};
uint16_t referenceAngles[JOINT_COUNT] = {};
bool haveAngle[JOINT_COUNT] = {};
bool referenceCaptured[JOINT_COUNT] = {};

// ---- network profile: home router (DHCP, Pi at 192.168.1.11) OR iPhone hotspot (fixed address, Pi at 172.20.10.11).
// The board joins with DHCP first. If the gateway is the iPhone's (172.20.10.1) it switches to its fixed hotspot
// address; otherwise nothing changes. Same Wi-Fi name and password on both networks.
const IPAddress ROUTER_PI_IP(192, 168, 1, 11);
const IPAddress HOTSPOT_PI_IP(172, 20, 10, 11);
const IPAddress HOTSPOT_GATEWAY(172, 20, 10, 1);
const IPAddress HOTSPOT_MASK(255, 255, 255, 240);
const IPAddress HOTSPOT_SELF(172, 20, 10, 10);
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
  if (!staticApplied && WiFi.gatewayIP() == HOTSPOT_GATEWAY) {
    PI_IP = HOTSPOT_PI_IP;
    if (WiFi.localIP() != HOTSPOT_SELF) {
      WiFi.disconnect();
      WiFi.config(HOTSPOT_SELF, HOTSPOT_GATEWAY, HOTSPOT_MASK);
      WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
      staticApplied = true;
      return false;
    }
  } else if (staticApplied) {
    PI_IP = HOTSPOT_PI_IP;
  } else {
    PI_IP = ROUTER_PI_IP;
  }
  profileDone = true;
  return true;
}

void put16(uint8_t *out, uint16_t value) {
  out[0] = uint8_t(value);
  out[1] = uint8_t(value >> 8);
}

bool selectChannel(uint8_t channel) {
  Wire.beginTransmission(MUX_ADDR);
  Wire.write(uint8_t(1U << channel));
  return Wire.endTransmission() == 0;
}

bool readRawAngle(uint8_t channel, uint16_t &centidegrees) {
  if (!selectChannel(channel)) return false;

  Wire.beginTransmission(SENSOR_ADDR);
  Wire.write(ANGLE_REGISTER);
  if (Wire.endTransmission(false) != 0) return false;

  if (Wire.requestFrom(SENSOR_ADDR, uint8_t(2)) != 2) {
    while (Wire.available()) Wire.read();
    return false;
  }

  const uint8_t high = uint8_t(Wire.read());
  const uint8_t low = uint8_t(Wire.read());
  const uint16_t raw = uint16_t(((high & 0x0F) << 8) | low);
  centidegrees = uint16_t((raw * 36000UL + 2048) / 4096);
  return true;
}

int16_t signedDelta(uint16_t current, uint16_t reference) {
  int32_t delta = int32_t(current) - int32_t(reference);
  if (delta >= 18000) delta -= 36000;
  if (delta < -18000) delta += 36000;
  return int16_t(delta);
}

bool sendDeltas(const int16_t deltas[JOINT_COUNT]) {
  // 22 bytes: version, flags, sequence, reserved,
  // six signed int16 deltas, reserved session.
  uint8_t packet[22] = {VERSION, MOTION};
  put16(packet + 2, sequence);
  put16(packet + 4, 0);

  for (size_t i = 0; i < JOINT_COUNT; ++i) {
    put16(packet + 6 + 2 * i, uint16_t(deltas[i]));
  }

  put16(packet + 18, 0);
  put16(packet + 20, 0);

  if (!udp.beginPacket(PI_IP, PI_PORT)) return false;
  if (udp.write(packet, sizeof(packet)) != sizeof(packet)) return false;
  return udp.endPacket() == 1;
}

void setup() {
  Serial.begin(115200);
  Wire.begin(SDA_PIN, SCL_PIN, I2C_HZ);

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    noteNetworkLost();
    if (udpReady) udp.stop();
    udpReady = false;
    delay(100);
    return;
  }

  if (!settleNetworkProfile()) {
    delay(100);
    return;
  }

  if (!udpReady) {
    udpReady = udp.begin(LEADER_PORT) == 1;
    if (!udpReady) {
      delay(100);
      return;
    }

    Serial.print("Leader IP ");
    Serial.println(WiFi.localIP());
    Serial.println("Raw calibrated delta streaming started");
  }

  uint16_t angles[JOINT_COUNT] = {};
  for (uint8_t channel = 0; channel < JOINT_COUNT; ++channel) {
    uint16_t measured = 0;

    // No magnet/status validation. A failed I2C read keeps the last value.
    if (readRawAngle(channel, measured)) {
      lastAngles[channel] = measured;
      haveAngle[channel] = true;

      // Put the leader in the desired reference pose before reset/power-up.
      if (!referenceCaptured[channel]) {
        referenceAngles[channel] = measured;
        referenceCaptured[channel] = true;
      }
    }

    angles[channel] = haveAngle[channel] ? lastAngles[channel] : 0;
  }

  int16_t deltas[JOINT_COUNT] = {};
  for (size_t i = 0; i < JOINT_COUNT; ++i) {
    deltas[i] = referenceCaptured[i]
                    ? signedDelta(angles[i], referenceAngles[i])
                    : 0;
  }

  if (sendDeltas(deltas)) ++sequence;
  delay(50);
}
