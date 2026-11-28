// Follower Arm - one-servo bench test.
// Type a target angle in the serial monitor. It is checked against the
// configured limits and only then sent to the PCA9685. No PWM is written
// until the first valid command, so the servo is not driven at boot.

#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_PWMServoDriver.h>
#include "follower_config.h"
#include "servo_logic.h"
#include "protocol.h"
#include "move.h"

static Adafruit_PWMServoDriver pwm(PCA9685_ADDR);
static String line;
static bool pcaReady = false;

static const proto::Limits kLimits = {ANGLE_MIN_DEG, ANGLE_MAX_DEG, PULSE_MIN_US, PULSE_MAX_US,
                                      PWM_FREQ_HZ, SERVO_JOINT};

// Sends one joint's angle to the PCA9685; called by the Mover only when an angle changes.
static void writeServo(uint8_t channel, float angle, void *) {
  uint16_t us = servo::angleToPulseUs(angle, ANGLE_MIN_DEG, ANGLE_MAX_DEG, PULSE_MIN_US, PULSE_MAX_US);
  pwm.setPWM(channel, 0, servo::pulseUsToTicks(us, PWM_FREQ_HZ));
}

static move::Mover mover(writeServo);

// One line with six angles, "a0,a1,a2,a3,a4,a5" (placeholder for the leader's real
// message format). Every joint gets its new target at the same instant and
// mover.update() in loop() eases them all together.
static void handleAngles(const String &cmd) {
  float target[NUM_JOINTS];
  if (!move::parseAngles(cmd.c_str(), NUM_JOINTS, ANGLE_MIN_DEG, ANGLE_MAX_DEG, target)) {
    Serial.printf("REJECTED: need %d angles in [%.1f, %.1f]\n", NUM_JOINTS, ANGLE_MIN_DEG, ANGLE_MAX_DEG);
    return;
  }
  if (!pcaReady) {
    Serial.println("REJECTED: PCA9685 not initialised (check wiring, then reset the board)");
    return;
  }
  uint32_t now = millis();
  for (int i = 0; i < NUM_JOINTS; i++) mover.moveTo(i, target[i], STREAM_CATCHUP_MS, now, move::Ease::Linear);
  Serial.println("ACCEPTED: 6 targets");
}

static void printHelp() {
  Serial.printf("Six joints: send 'a0,a1,a2,a3,a4,a5' (degrees).\n");
  Serial.printf("Type a target angle in degrees, e.g. 90 (limits %.1f to %.1f). 'help' shows this.\n",
                ANGLE_MIN_DEG, ANGLE_MAX_DEG);
}

static void handleCommand(String cmd) {
  cmd.trim();
  if (cmd.length() == 0) return;
  if (cmd.equalsIgnoreCase("help")) { printHelp(); return; }

  // six comma-separated angles -> smooth simultaneous motion via move.h
  if (cmd.indexOf(',') >= 0) { handleAngles(cmd); return; }

  // JSON command line (see protocol.h): validated, then applied if accepted
  if (cmd[0] == '{') {
    static proto::State protoState;
    char reply[192];
    proto::Outcome o = proto::processLine(cmd.c_str(), protoState, kLimits, pcaReady, reply, sizeof(reply));
    if (o.apply) pwm.setPWM(SERVO_CHANNEL, 0, o.ticks);
    Serial.println(reply);
    return;
  }

  // accepts "90" or "a 90"; parsing and limit check live in servo_logic.h (unit-tested)
  servo::ParseResult r = servo::parseAngle(cmd.c_str(), ANGLE_MIN_DEG, ANGLE_MAX_DEG);
  if (r.status == servo::ParseStatus::NotANumber) {
    Serial.printf("REJECTED: '%s' is not a number\n", cmd.c_str());
    return;
  }
  if (r.status == servo::ParseStatus::OutOfRange) {
    Serial.printf("REJECTED: angle %.1f outside [%.1f, %.1f]\n", r.angle, ANGLE_MIN_DEG, ANGLE_MAX_DEG);
    return;
  }
  float angle = r.angle;

  if (!pcaReady) {
    Serial.println("REJECTED: PCA9685 not initialised (check wiring, then reset the board)");
    return;
  }

  uint16_t us = servo::angleToPulseUs(angle, ANGLE_MIN_DEG, ANGLE_MAX_DEG, PULSE_MIN_US, PULSE_MAX_US);
  uint16_t ticks = servo::pulseUsToTicks(us, PWM_FREQ_HZ);
  pwm.setPWM(SERVO_CHANNEL, 0, ticks);
  Serial.printf("ACCEPTED: angle=%.1f pulse=%uus ticks=%u\n", angle, us, ticks);
}

void setup() {
  Serial.begin(SERIAL_BAUD);
  for (int i = 0; i < NUM_JOINTS; i++) mover.addJoint(JOINT_CHANNELS[i], HOME_ANGLE_DEG);
  delay(300);
  Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);
  Wire.setClock(I2C_CLOCK_HZ);

  // Fail loudly if the PCA9685 does not answer at the configured address.
  Wire.beginTransmission(PCA9685_ADDR);
  if (Wire.endTransmission() != 0) {
    Serial.printf("ERROR: PCA9685 not found at 0x%02X (SDA=%d SCL=%d). Check wiring/address.\n",
                  PCA9685_ADDR, I2C_SDA_PIN, I2C_SCL_PIN);
  } else {
    pwm.begin();
    pwm.setPWMFreq(PWM_FREQ_HZ);
    pcaReady = true;
    Serial.printf("PCA9685 OK at 0x%02X, %.0f Hz.\n", PCA9685_ADDR, PWM_FREQ_HZ);
  }
  Serial.println("Follower single-servo test ready. Servo idle until a valid command.");
  printHelp();
}

void loop() {
  mover.update(millis());  // step all joints; runs every pass so motion stays smooth
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      handleCommand(line);
      line = "";
    } else if (line.length() < 128) {
      line += c;
    }
  }
}
