// Leader Arm - ESP-NOW link test: sends FAKE joint angles to the follower.
// No sensors or wiring needed, just the ESP32.
// Message = version 2 frame, 18 bytes (see follower_arm/wire_frame.h).
// Serial monitor (115200): s = pause (HOLD), g = go again, h = home.

#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <math.h>

const uint8_t ESPNOW_CHANNEL = 1;                 // must match the follower
const uint8_t FOLLOWER_MAC[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};  // broadcast
const int SEND_EVERY_MS = 20;                     // 50 frames per second

// Fake motion: each joint swings this many degrees either side of 90.
const float SWING_DEG[6] = {20, 10, 10, 10, 10, 0};   // gripper (last) stays still
const float SWING_PERIOD_S = 4.0;

uint8_t flags = 0x01;                             // 0x01 move, 0x00 hold, 0x02 home
uint16_t seq = 0;
float phase = 0;
unsigned long lastSendMs = 0, lastPrintMs = 0;

void putU16(uint8_t *p, uint16_t v) { p[0] = v & 0xFF; p[1] = v >> 8; }

void sendFrame() {
  uint8_t frame[18];
  frame[0] = 2;                                   // version
  frame[1] = flags;
  putU16(frame + 2, ++seq);
  putU16(frame + 4, (uint16_t)(micros() / 100));
  for (int j = 0; j < 6; j++) {
    float deg = 90.0f + SWING_DEG[j] * sinf(phase);
    putU16(frame + 6 + 2 * j, (uint16_t)(deg * 100.0f + 0.5f));
  }
  esp_now_send(FOLLOWER_MAC, frame, sizeof(frame));
}

void setup() {
  Serial.begin(115200);
  WiFi.mode(WIFI_STA);
  esp_wifi_set_channel(ESPNOW_CHANNEL, WIFI_SECOND_CHAN_NONE);
  if (esp_now_init() != ESP_OK) {
    Serial.println("ESP-NOW init failed");
    while (true) delay(1000);
  }
  esp_now_peer_info_t peer = {};
  memcpy(peer.peer_addr, FOLLOWER_MAC, 6);
  peer.channel = ESPNOW_CHANNEL;
  peer.encrypt = false;
  if (esp_now_add_peer(&peer) != ESP_OK) {
    Serial.println("could not add peer");
    while (true) delay(1000);
  }
  Serial.print("Leader MAC: ");
  Serial.println(WiFi.macAddress());
  Serial.println("Leader sending fake frames");
}

void loop() {
  if (Serial.available()) {
    char c = Serial.read();
    if (c == 's') flags = 0x00;
    if (c == 'g') flags = 0x01;
    if (c == 'h') { flags = 0x02; phase = 0; }
  }

  if (millis() - lastSendMs >= (unsigned long)SEND_EVERY_MS) {
    lastSendMs = millis();
    if (flags == 0x01) phase += TWO_PI * SEND_EVERY_MS / (SWING_PERIOD_S * 1000.0f);
    sendFrame();
  }

  if (millis() - lastPrintMs >= 2000) {
    lastPrintMs = millis();
    Serial.printf("sent seq=%u flags=%u\n", seq, flags);
  }
}
