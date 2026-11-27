// Follower Arm - one-servo bench test.
// Type a target angle in the serial monitor. It is checked against the
// configured limits and only then sent to the PCA9685. No PWM is written
// until the first valid command, so the servo is not driven at boot.

#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_PWMServoDriver.h>
#include <math.h>
#include <stdlib.h>
#include "follower_config.h"

static Adafruit_PWMServoDriver pwm(PCA9685_ADDR);
static String line;
static bool pcaReady = false;

static uint16_t angleToPulseUs(float angle) {
  float t = (angle - ANGLE_MIN_DEG) / (ANGLE_MAX_DEG - ANGLE_MIN_DEG);
  return (uint16_t)lroundf(PULSE_MIN_US + t * (PULSE_MAX_US - PULSE_MIN_US));
}

static uint16_t pulseUsToTicks(uint16_t us) {
  // 12-bit counter, one period = 1e6 / freq microseconds
  return (uint16_t)lroundf(us * 4096.0f * PWM_FREQ_HZ / 1000000.0f);
}

static void printHelp() {
  Serial.printf("Type a target angle in degrees, e.g. 90 (limits %.1f to %.1f). 'help' shows this.\n",
                ANGLE_MIN_DEG, ANGLE_MAX_DEG);
}

static void handleCommand(String cmd) {
  cmd.trim();
  if (cmd.length() == 0) return;
  if (cmd.equalsIgnoreCase("help")) { printHelp(); return; }

  // accept "90" or "a 90"
  if (cmd.length() > 1 && (cmd[0] == 'a' || cmd[0] == 'A') && isspace((unsigned char)cmd[1])) {
    cmd = cmd.substring(1);
    cmd.trim();
  }

  char *end = nullptr;
  float angle = strtof(cmd.c_str(), &end);
  if (end == cmd.c_str() || *end != '\0' || isnan(angle) || isinf(angle)) {
    Serial.printf("REJECTED: '%s' is not a number\n", cmd.c_str());
    return;
  }
  if (angle < ANGLE_MIN_DEG || angle > ANGLE_MAX_DEG) {
    Serial.printf("REJECTED: angle %.1f outside [%.1f, %.1f]\n", angle, ANGLE_MIN_DEG, ANGLE_MAX_DEG);
    return;
  }

  if (!pcaReady) {
    Serial.println("REJECTED: PCA9685 not initialised (check wiring, then reset the board)");
    return;
  }

  uint16_t us = angleToPulseUs(angle);
  uint16_t ticks = pulseUsToTicks(us);
  pwm.setPWM(SERVO_CHANNEL, 0, ticks);
  Serial.printf("ACCEPTED: angle=%.1f pulse=%uus ticks=%u\n", angle, us, ticks);
}

void setup() {
  Serial.begin(SERIAL_BAUD);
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
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      handleCommand(line);
      line = "";
    } else if (line.length() < 32) {
      line += c;
    }
  }
}
