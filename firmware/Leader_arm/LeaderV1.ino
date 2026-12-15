#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <esp_timer.h>

constexpr char WIFI_SSID[] = "WE 2026";
constexpr char WIFI_PASSWORD[] = "P@ssw0rd";

const IPAddress PI_IP(192, 168, 1, 9);
constexpr uint16_t PI_PORT = 5005;
constexpr uint16_t LEADER_PORT = 5006;
constexpr uint8_t MUX_ADDR = 0x70;
constexpr uint8_t AS5600_ADDR = 0x36;

constexpr uint8_t VERSION = 0x03;
constexpr uint8_t ENABLE = 0x01;
constexpr uint8_t START_SYNC = 0x11;
constexpr uint8_t SYNC_ACK = 0x12;
constexpr uint8_t HELLO = 0x13;
constexpr size_t JOINT_COUNT = 6;

// Bench bring-up: CH1 and CH4 are intentionally disconnected.
// The reserved uint16 field in each motion packet carries this validity mask.
constexpr uint8_t REQUIRED_SENSOR_MASK =
    (1U << 0) | (1U << 2) | (1U << 3) | (1U << 5);

WiFiUDP udp;
bool udpReady = false;
uint32_t activeSession = 0;
uint32_t pendingSession = 0;
uint16_t sequence = 0;
uint16_t zero[JOINT_COUNT] = {};

void put16(uint8_t *out, uint16_t value) {
  out[0] = uint8_t(value);
  out[1] = uint8_t(value >> 8);
}

void put32(uint8_t *out, uint32_t value) {
  put16(out, uint16_t(value));
  put16(out + 2, uint16_t(value >> 16));
}

uint32_t get32(const uint8_t *in) {
  return uint32_t(in[0]) | (uint32_t(in[1]) << 8) |
         (uint32_t(in[2]) << 16) | (uint32_t(in[3]) << 24);
}

bool sendPacket(const uint8_t *packet, size_t size) {
  if (!udp.beginPacket(PI_IP, PI_PORT)) return false;
  if (udp.write(packet, size) != size) return false;
  return udp.endPacket() == 1;
}

void sendControl(uint8_t type, uint32_t session) {
  uint8_t packet[6] = {VERSION, type};
  put32(packet + 2, session);
  sendPacket(packet, sizeof(packet));
}

bool readRegister(uint8_t reg, uint8_t *out, size_t count) {
  Wire.beginTransmission(AS5600_ADDR);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(AS5600_ADDR, count) != count) return false;

  for (size_t i = 0; i < count; ++i) out[i] = uint8_t(Wire.read());
  return true;
}

enum class JointReadError : uint8_t {
  None,
  MuxSelect,
  AngleRegister,
  StatusRegister,
  MagnetStatus,
};

const char *jointReadErrorName(JointReadError error) {
  switch (error) {
    case JointReadError::None: return "ok";
    case JointReadError::MuxSelect: return "mux-select";
    case JointReadError::AngleRegister: return "angle-i2c";
    case JointReadError::StatusRegister: return "status-i2c";
    case JointReadError::MagnetStatus: return "magnet-status";
  }
  return "unknown";
}

JointReadError readJoint(uint8_t channel, uint16_t &angle, uint8_t &status) {
  Wire.beginTransmission(MUX_ADDR);
  Wire.write(uint8_t(1U << channel));
  if (Wire.endTransmission() != 0) return JointReadError::MuxSelect;

  uint8_t rawBytes[2];
  if (!readRegister(0x0C, rawBytes, sizeof(rawBytes))) {
    return JointReadError::AngleRegister;
  }
  if (!readRegister(0x0B, &status, 1)) {
    return JointReadError::StatusRegister;
  }

  // Require magnet detected, with neither field-strength warning set.
  if ((status & 0x38) != 0x20) return JointReadError::MagnetStatus;

  const uint16_t raw = ((rawBytes[0] & 0x0F) << 8) | rawBytes[1];
  angle = uint16_t((raw * 36000UL + 2048) / 4096);
  return JointReadError::None;
}

int16_t signedDelta(uint16_t current, uint16_t reference) {
  int32_t delta = int32_t(current) - reference;
  if (delta >= 18000) delta -= 36000;
  if (delta < -18000) delta += 36000;
  return int16_t(delta);
}

void setup() {
  Serial.begin(115200);
  Wire.begin(21, 22, 100000);

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
}

void loop() {
  static uint32_t lastHelloMs = 0;
  static uint32_t lastScanMs = 0;
  static uint32_t lastReportMs = 0;
  const uint32_t now = millis();

  if (WiFi.status() != WL_CONNECTED) {
    if (udpReady) udp.stop();
    udpReady = false;
    activeSession = 0;
    pendingSession = 0;
    delay(10);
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
  }

  if (now - lastHelloMs >= 1000) {
    lastHelloMs = now;
    sendControl(HELLO, 0);
  }

  const int length = udp.parsePacket();
  if (length > 0) {
    const bool fromPi = udp.remoteIP() == PI_IP && udp.remotePort() == PI_PORT;
    uint8_t command[6];
    const int received = udp.read(command, sizeof(command));
    while (udp.available()) udp.read();

    if (fromPi && length == 6 && received == 6 &&
        command[0] == VERSION && command[1] == START_SYNC) {
      const uint32_t requested = get32(command + 2);

      if (requested != 0 && requested == activeSession) {
        sendControl(SYNC_ACK, activeSession);
      } else if (requested != 0 && activeSession == 0) {
        pendingSession = requested;
      }
    }
  }

  if (now - lastScanMs < 20) {
    delay(1);
    return;
  }
  lastScanMs = now;

  const bool report = now - lastReportMs >= 1000;
  if (report) lastReportMs = now;

  uint16_t angles[JOINT_COUNT] = {};
  uint8_t validMask = 0;
  bool requiredSensorsValid = true;
  for (uint8_t channel = 0; channel < JOINT_COUNT; ++channel) {
    uint8_t status = 0;
    const JointReadError error = readJoint(channel, angles[channel], status);
    if (error == JointReadError::None) {
      validMask |= uint8_t(1U << channel);
    } else {
      if ((REQUIRED_SENSOR_MASK & (1U << channel)) != 0) {
        requiredSensorsValid = false;
      }
      if (report) {
        Serial.printf("CH%u invalid: %s (status=0x%02X)\n",
                      unsigned(channel), jointReadErrorName(error), status);
      }
    }
  }

  if (!requiredSensorsValid) {
    // Only the explicitly disconnected bench channels may be invalid.
    pendingSession = 0;
    return;
  }

  if (pendingSession != 0) {
    memcpy(zero, angles, sizeof(zero));
    activeSession = pendingSession;
    pendingSession = 0;
    sequence = 0;
    sendControl(SYNC_ACK, activeSession);
    Serial.println("Reference pose captured");
  }

  if (activeSession == 0) return;

  uint8_t packet[22] = {VERSION, ENABLE};
  put16(packet + 2, sequence);
  put16(packet + 4, validMask);

  for (size_t i = 0; i < JOINT_COUNT; ++i) {
    put16(packet + 6 + 2 * i, uint16_t(signedDelta(angles[i], zero[i])));
  }

  put32(packet + 18, activeSession);
  if (sendPacket(packet, sizeof(packet))) ++sequence;
}
