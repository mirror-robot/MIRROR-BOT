#pragma once
// Follower Arm - one-servo bench test configuration.
// Every value below is PROPOSED / TBD: nothing is documented in the repo yet.
// Confirm against the real wiring and calibrate before relying on it.

#include <stdint.h>

// I2C (ESP32 DevKit default pins) - PROPOSED
constexpr int      I2C_SDA_PIN     = 21;
constexpr int      I2C_SCL_PIN     = 22;
constexpr uint32_t I2C_CLOCK_HZ    = 400000;

// PCA9685 - PROPOSED
constexpr uint8_t  PCA9685_ADDR    = 0x40;   // check A0-A5 jumpers
constexpr float    PWM_FREQ_HZ     = 50.0f;  // standard analog-servo rate

// Servo under test - PROPOSED
constexpr uint8_t  SERVO_CHANNEL   = 0;

// MG996R pulse range - PROPOSED generic values, calibrate on the bench
constexpr uint16_t PULSE_MIN_US    = 500;    // pulse at ANGLE_MIN_DEG
constexpr uint16_t PULSE_MAX_US    = 2500;   // pulse at ANGLE_MAX_DEG

// Joint angle limits - TBD, narrow after calibration with horn detached
constexpr float    ANGLE_MIN_DEG   = 0.0f;
constexpr float    ANGLE_MAX_DEG   = 180.0f;

constexpr uint32_t SERIAL_BAUD     = 115200;
