// Follower Arm - current version: v4 (decode dummy messages, with flags, and move the servos).
// Same file for every version; the version is tracked by git pushes.
// ESP32 + PCA9685 (I2C) + 6 servos on channels 0..5.
// No input of any kind: the "received" messages are hardcoded in dummy_messages.h.
//   motion.h          - smoothMove, limits, ticks, handleMessage
//   wire_frame.h      - message decode, v1 17 bytes / v2 18 bytes with flags (shared with the leader)
//   dummy_messages.h  - fake messages: good ones and bad ones

#include <Wire.h>
#include <Adafruit_PWMServoDriver.h>
#include "motion.h"
#include "dummy_messages.h"

const int I2C_SDA_PIN = 21;     // ESP32 default I2C pins
const int I2C_SCL_PIN = 22;
const int I2C_CLOCK_HZ = 400000;   // fast I2C so each update finishes quickly
const int PAUSE_BETWEEN_MESSAGES_MS = 700;

Adafruit_PWMServoDriver pwm = Adafruit_PWMServoDriver(0x40);

// Hardware hook used by motion.h: set one PCA9685 channel.
void hwWriteTicks(int channel, int ticks) {
  pwm.setPWM(channel, 0, ticks);
}

// Hardware hook used by motion.h: wait.
void hwDelay(int ms) {
  delay(ms);
}

void setup() {
  Serial.begin(115200);
  Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);
  Wire.setClock(I2C_CLOCK_HZ);
  pwm.begin();
  pwm.setPWMFreq(PWM_FREQ_HZ);
  delay(10);

  gentleStartup();
}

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

  // Good messages: see the "arm should" notes.
  receive("HOME v1     (seq 1)", MSG_HOME_V1,      sizeof(MSG_HOME_V1),      state);  // all to 90
  receive("POSE        (seq 2)", MSG_POSE,         sizeof(MSG_POSE),         state);  // moves
  receive("HOLD        (seq 3)", MSG_HOLD,         sizeof(MSG_HOLD),         state);  // stays put

  // Bad messages: the arm must NOT move.
  receive("STALE       (seq 2)", MSG_STALE,        sizeof(MSG_STALE),        state);
  receive("OUT OF RANGE(seq 4)", MSG_OUT_OF_RANGE, sizeof(MSG_OUT_OF_RANGE), state);
  receive("TOO SHORT   (17 B) ", MSG_TOO_SHORT,    sizeof(MSG_TOO_SHORT),    state);
  receive("BAD VERSION (v3)   ", MSG_BAD_VERSION,  sizeof(MSG_BAD_VERSION),  state);
  receive("BAD FLAGS   (0x80) ", MSG_BAD_FLAGS,    sizeof(MSG_BAD_FLAGS),    state);

  // Good message: go home.
  receive("HOME CMD    (seq 4)", MSG_HOME_CMD,     sizeof(MSG_HOME_CMD),     state);  // to 90

  Serial.println("--- cycle done ---");
}
