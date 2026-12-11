// Follower Arm - current version: v6 (receive from USB, ESP-NOW or UDP, decode, move servos).
// Same file for every version; the version is tracked by git pushes.
// ESP32 + PCA9685 (I2C) + 6 servos on channels 0..5.
//   motion.h          - limits, ticks, smoothMove, handleMessage, live stream (handleStreamMessage)
//   wire_frame.h      - message decode, v1 17 bytes / v2 18 bytes with flags (shared with the leader)
//   dummy_messages.h  - fake messages for the offline test (LINK_MODE 0)

#include <Wire.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <Adafruit_PWMServoDriver.h>

// Arm calibration: added to every angle before it reaches the servo (degrees).
float OFFSET_BASE     = 60.0;
float OFFSET_SHOULDER = -45.0;
float OFFSET_ELBOW    = -70.0;
float OFFSET_WRIST_P  = -30.0;
float OFFSET_WRIST_R  = 0.0;
float OFFSET_GRIPPER  = 0.0;
#define JOINT_OFFSETS {OFFSET_BASE, OFFSET_SHOULDER, OFFSET_ELBOW, OFFSET_WRIST_P, OFFSET_WRIST_R, OFFSET_GRIPPER}

#include "motion.h"
#include "dummy_messages.h"

// ---------------- Settings (change these) ----------------
#define LINK_MODE 3                      // 0 = dummy, 1 = UDP, 2 = ESP-NOW from leader, 3 = USB from laptop
const uint8_t ESPNOW_CHANNEL = 1;         // must match the leader
#define SERVOS_CONNECTED 1                // 0 = bare ESP32 test, 1 = PCA9685 and servos wired
const int PRINT_RX_EVERY_MS = 200;        // how often to show a received message

const char* WIFI_SSID     = "WE 2026";       // TODO: your Wi-Fi (same network as the Pi)
const char* WIFI_PASSWORD = "P@ssw0rd";   // TODO: do NOT push your real password to git
const int   UDP_PORT      = 5006;                   // the Pi sends to this port (ESP2_PORT in its script)

const int I2C_SDA_PIN  = 21;              // ESP32 default I2C pins
const int I2C_SCL_PIN  = 22;
const int I2C_CLOCK_HZ = 400000;          // fast I2C so each update finishes quickly
const int PAUSE_BETWEEN_MESSAGES_MS = 700;   // dummy test only
const int STATS_EVERY_MS = 2000;          // how often to print the frame counters

// Start position: everything folded (base, shoulder, elbow, wrist, roll, gripper).
// Must match HOME in laptop/mirror_laptop.py. TUNE on the real arm.
const float FOLDED_POSE[NUM_JOINTS] = {90, 45, 170, 170, 90, 60};

Adafruit_PWMServoDriver pwm = Adafruit_PWMServoDriver(0x40);
WiFiUDP udp;

// Hardware hook used by motion.h: set one PCA9685 channel.
void hwWriteTicks(int channel, int ticks) {
#if SERVOS_CONNECTED
  pwm.setPWM(channel, 0, ticks);
#endif
}

// Hardware hook used by motion.h: wait.
void hwDelay(int ms) {
  delay(ms);
}

// ---------------- Wi-Fi ----------------

// Connect to Wi-Fi and print the IP (the Pi must send to THIS address).
void connectWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);                   // modem sleep adds tens of ms of delay
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("Connecting to Wi-Fi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(300);
    Serial.print(".");
  }
  Serial.println();
  Serial.print("Follower IP: ");
  Serial.println(WiFi.localIP());
  Serial.print("Listening for UDP on port ");
  Serial.println(UDP_PORT);
}

// ---------------- ESP-NOW ----------------
// The callback runs in the Wi-Fi task, so it only copies the newest message;
// loop() decodes it.
portMUX_TYPE rxMux = portMUX_INITIALIZER_UNLOCKED;
uint8_t rxBuf[32];
volatile size_t rxLen = 0;                // 0 = nothing waiting

#if ESP_ARDUINO_VERSION_MAJOR >= 3
void onEspNow(const esp_now_recv_info_t* info, const uint8_t* data, int len) {
#else
void onEspNow(const uint8_t* mac, const uint8_t* data, int len) {
#endif
  if (len <= 0 || len > (int)sizeof(rxBuf)) return;
  portENTER_CRITICAL(&rxMux);
  memcpy(rxBuf, data, len);
  rxLen = len;
  portEXIT_CRITICAL(&rxMux);
}

void startEspNow() {
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  esp_wifi_set_channel(ESPNOW_CHANNEL, WIFI_SECOND_CHAN_NONE);
  if (esp_now_init() != ESP_OK) {
    Serial.println("ESP-NOW init failed");
    while (true) delay(1000);
  }
  esp_now_register_recv_cb(onEspNow);
  Serial.println("Waiting for ESP-NOW frames");
}

// ---------------- Setup ----------------
void setup() {
  Serial.begin(115200);
#if SERVOS_CONNECTED
  Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);
  Wire.setClock(I2C_CLOCK_HZ);
  pwm.begin();
  pwm.setPWMFreq(PWM_FREQ_HZ);
  delay(10);
#endif

  for (int j = 0; j < NUM_JOINTS; j++) {  // one servo at a time into the folded pose
    writeAngle(j, FOLDED_POSE[j]);
    delay(STARTUP_DELAY_MS);
  }
  streamHold();                           // stream target = where the servos are now

#if LINK_MODE == 1
  connectWifi();
  udp.begin(UDP_PORT);
#elif LINK_MODE == 2
  startEspNow();
#endif
}

#if LINK_MODE != 0

// ---------------- Live mode ----------------
wire::State rxState;                      // sequence tracking
unsigned long lastFrameMs = 0;            // when the last VALID frame arrived
unsigned long lastStepMs = 0;             // when streamStep() last ran
unsigned long lastStatsMs = 0;
bool haveFrame = false;                   // got at least one valid frame
bool linkLost = false;                    // watchdog already fired
unsigned long framesOk = 0, framesRejected = 0;

// Show an accepted message, only now and then so the monitor stays readable.
void printFrame(const uint8_t* buf) {
  static unsigned long lastPrintMs = 0;
  if (millis() - lastPrintMs < (unsigned long)PRINT_RX_EVERY_MS) return;
  lastPrintMs = millis();
  int header = (buf[0] == wire::VERSION_1) ? 5 : 6;
  Serial.print("RX seq=");
  Serial.print(rxState.lastSeq);
  Serial.print(" flags=");
  Serial.print(header == 6 ? buf[1] : wire::FLAG_ENABLE);
  Serial.print(" angles:");
  for (int j = 0; j < wire::NUM_JOINTS; j++) {
    Serial.print(" ");
    Serial.print(wire::readU16(buf + header + 2 * j) / 100.0f, 1);
  }
  Serial.println();
}

// Decode one message and count it.
void handlePacket(const uint8_t* buf, size_t length) {
  Action action;
  wire::Status status = handleStreamMessage(buf, length, rxState, &action);
  if (status == wire::Status::Ok) {
    framesOk++;
    haveFrame = true;
    linkLost = false;
    lastFrameMs = millis();
    printFrame(buf);
  } else {
    framesRejected++;
    Serial.print("rejected (");
    Serial.print(length);
    Serial.print(" B): ");
    Serial.println(statusName(status));
  }
}

#if LINK_MODE == 3
// Typed commands from the Arduino serial monitor (115200, line ending "New Line"):
//   fold   up   open   close   stop   or  "<joint 0-5> <angle 0-180>"  e.g. 0 120
void runTyped(const char* text) {
  int joint;
  float angle;
  if (strcmp(text, "stop") == 0) {
    streamHold();
  } else if (strcmp(text, "fold") == 0) {
    for (int j = 0; j < NUM_JOINTS; j++) streamTarget[j] = clampAngle(j, FOLDED_POSE[j]);
  } else if (strcmp(text, "up") == 0) {
    for (int j = 0; j < NUM_JOINTS; j++) streamTarget[j] = clampAngle(j, HOME_ANGLE);
  } else if (strcmp(text, "open") == 0) {
    streamTarget[5] = clampAngle(5, 120);
  } else if (strcmp(text, "close") == 0) {
    streamTarget[5] = clampAngle(5, 60);
  } else if (sscanf(text, "%d %f", &joint, &angle) == 2 && joint >= 0 && joint < NUM_JOINTS) {
    streamTarget[joint] = clampAngle(joint, angle);
  } else {
    Serial.println("unknown. Use: fold, up, open, close, stop, or <joint 0-5> <angle>");
    return;
  }
  Serial.print("OK, target:");
  for (int j = 0; j < NUM_JOINTS; j++) {
    Serial.print(" ");
    Serial.print(streamTarget[j], 0);
  }
  Serial.print("  | at servo (with offsets):");
  for (int j = 0; j < NUM_JOINTS; j++) {
    float s = streamTarget[j] + JOINT_OFFSET[j];
    Serial.print(" ");
    Serial.print(s < 0 ? 0 : (s > 180 ? 180 : s), 0);
  }
  Serial.println();
}

// Collect typed characters until Enter.
void typedByte(uint8_t b) {
  static char line[24];
  static size_t n = 0;
  if (b == '\n' || b == '\r') {
    line[n] = 0;
    if (n > 0) runTyped(line);
    n = 0;
  } else if (b >= ' ' && b < 127 && n < sizeof(line) - 1) {
    line[n++] = (char)b;
  }
}

// USB packet: AA 55, 18-byte frame, XOR checksum of the frame. The two start
// bytes let us find the next packet again if any byte is lost.
void readUsb() {
  static uint8_t packet[wire::FRAME_BYTES_V2 + 1];
  static size_t count = 0;
  static int sync = 0;
  while (Serial.available() > 0) {
    uint8_t b = (uint8_t)Serial.read();
    if (sync < 2) {
      if (sync == 0 && b == 0xAA) sync = 1;
      else if (sync == 1 && b == 0x55) { sync = 2; count = 0; }
      else {
        sync = (b == 0xAA) ? 1 : 0;
        if (sync == 0) typedByte(b);
      }
      continue;
    }
    packet[count++] = b;
    if (count < sizeof(packet)) continue;
    sync = 0;
    uint8_t check = 0;
    for (size_t i = 0; i < wire::FRAME_BYTES_V2; i++) check ^= packet[i];
    if (check == packet[wire::FRAME_BYTES_V2]) handlePacket(packet, wire::FRAME_BYTES_V2);
    else framesRejected++;
  }
}
#endif

// Read every waiting message. Each valid one just updates the targets, so the
// newest frame wins and nothing is queued.
void receivePackets() {
#if LINK_MODE == 1
  uint8_t buf[32];
  int size;
  while ((size = udp.parsePacket()) > 0) {
    int got = udp.read(buf, sizeof(buf));
    // If the datagram was bigger than our buffer, report the real size so it is rejected.
    size_t length = (size > (int)sizeof(buf)) ? (size_t)size : (size_t)got;
    handlePacket(buf, length);
  }
#elif LINK_MODE == 2
  uint8_t buf[32];
  size_t length;
  portENTER_CRITICAL(&rxMux);
  length = rxLen;
  memcpy(buf, rxBuf, length);
  rxLen = 0;
  portEXIT_CRITICAL(&rxMux);
  if (length > 0) handlePacket(buf, length);
#else
  readUsb();
#endif
}

// Every STREAM_STEP_MS, walk the servos one small step toward the targets.
void stepServos() {
  unsigned long now = millis();
  if (now - lastStepMs >= (unsigned long)STREAM_STEP_MS) {
    lastStepMs = now;
    streamStep(STREAM_STEP_MS);
  }
}

// If no valid frame for a while, freeze the arm where it is.
void watchdog() {
  if (haveFrame && !linkLost && wire::frameExpired(millis(), lastFrameMs, FRAME_TIMEOUT_MS)) {
    linkLost = true;
    streamHold();
    rxState = wire::State();              // a restarted sender begins at seq 1 again
    Serial.println("no frames for a while: HOLDING position");
  }
}

// Print the counters now and then.
void printStats() {
  if (millis() - lastStatsMs >= (unsigned long)STATS_EVERY_MS) {
    lastStatsMs = millis();
    Serial.print("frames ok=");
    Serial.print(framesOk);
    Serial.print(" rejected=");
    Serial.println(framesRejected);
  }
}

void loop() {
  receivePackets();
  stepServos();
  watchdog();
  printStats();
}

#else

// ---------------- Offline dummy-message test (LINK_MODE 0) ----------------

// "Receive" one message: print its name, decode it, print the result, pause.
void receive(const char* name, const uint8_t* bytes, size_t length, wire::State& state) {
  Serial.print(name);
  Serial.print(" -> ");
  Action action;
  wire::Status status = handleMessage(bytes, length, state, &action);
  Serial.print(statusName(status));
  Serial.print(" | ");
  Serial.println(actionName(action));
  delay(PAUSE_BETWEEN_MESSAGES_MS);
}

void loop() {
  wire::State state;      // fresh sequence tracking every cycle (so seq 1 is accepted again)

  receive("HOME v1     (seq 1)", MSG_HOME_V1,      sizeof(MSG_HOME_V1),      state);
  receive("POSE        (seq 2)", MSG_POSE,         sizeof(MSG_POSE),         state);
  receive("HOLD        (seq 3)", MSG_HOLD,         sizeof(MSG_HOLD),         state);

  receive("STALE       (seq 2)", MSG_STALE,        sizeof(MSG_STALE),        state);
  receive("OUT OF RANGE(seq 4)", MSG_OUT_OF_RANGE, sizeof(MSG_OUT_OF_RANGE), state);
  receive("TOO SHORT   (17 B) ", MSG_TOO_SHORT,    sizeof(MSG_TOO_SHORT),    state);
  receive("BAD VERSION (v3)   ", MSG_BAD_VERSION,  sizeof(MSG_BAD_VERSION),  state);
  receive("BAD FLAGS   (0x80) ", MSG_BAD_FLAGS,    sizeof(MSG_BAD_FLAGS),    state);

  receive("HOME CMD    (seq 4)", MSG_HOME_CMD,     sizeof(MSG_HOME_CMD),     state);

  Serial.println("--- cycle done ---");
}

#endif
