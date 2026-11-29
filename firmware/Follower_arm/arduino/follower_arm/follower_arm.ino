// Follower Arm - current version: v2 (wiggle joints in pairs: 0+1, 2+3, 4+5).
// Same file for every version; the version is tracked by git pushes.
// ESP32 + PCA9685 (I2C) + 6 servos on channels 0..5.
// No input of any kind: everything is hardcoded.
// All motion logic (smoothMove, limits, ticks) lives in motion.h.

#include <Wire.h>
#include <Adafruit_PWMServoDriver.h>
#include "motion.h"

const int I2C_SDA_PIN = 21;     // ESP32 default I2C pins
const int I2C_SCL_PIN = 22;
const int I2C_CLOCK_HZ = 400000;   // fast I2C so each update finishes quickly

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

// Move two joints together and report it on Serial.
void wigglePairAndPrint(int jointA, int jointB) {
  Serial.print("joints ");
  Serial.print(jointA);
  Serial.print(" + ");
  Serial.println(jointB);
  wigglePair(jointA, jointB);
}

void loop() {
  wigglePairAndPrint(0, 1);
  wigglePairAndPrint(2, 3);
  wigglePairAndPrint(4, 5);
  Serial.println("--- cycle done ---");
}
