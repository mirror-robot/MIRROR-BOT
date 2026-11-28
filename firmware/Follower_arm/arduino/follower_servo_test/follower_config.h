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
constexpr uint8_t  SERVO_CHANNEL   = 3;      // confirmed on the bench: servo plugged into CH3
constexpr int      SERVO_JOINT     = 0;      // joint index accepted in JSON commands

// MG996R pulse range - PROPOSED generic values, calibrate on the bench
constexpr uint16_t PULSE_MIN_US    = 500;    // pulse at ANGLE_MIN_DEG
constexpr uint16_t PULSE_MAX_US    = 2500;   // pulse at ANGLE_MAX_DEG

// Joint angle limits - TBD, narrow after calibration with horn detached
constexpr float    ANGLE_MIN_DEG   = 0.0f;
constexpr float    ANGLE_MAX_DEG   = 180.0f;

// Six-joint smooth motion (move.h) - PROPOSED
constexpr int      NUM_JOINTS      = 6;
constexpr uint8_t  JOINT_CHANNELS[NUM_JOINTS] = {0, 1, 2, 3, 4, 5};  // PCA9685 channel per joint - TBD, check wiring
constexpr float    HOME_ANGLE_DEG  = 90.0f;  // assumed position at boot; first move eases from here
constexpr uint32_t STREAM_CATCHUP_MS = 10;   // live stream: reach each new target in about one frame period (100 Hz)
constexpr uint32_t FRAME_TIMEOUT_MS = 200;   // no accepted frame for this long -> hold / safe pose

constexpr uint32_t SERIAL_BAUD     = 115200;
