#pragma once
// Pure servo command logic: no Arduino or hardware calls, so it can be
// unit-tested on a PC (see test/test_servo_logic).

#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include <math.h>

namespace servo {

enum class ParseStatus { Ok, NotANumber, OutOfRange };

struct ParseResult {
  ParseStatus status;
  float angle;  // valid only when status == Ok, or OutOfRange (the parsed value)
};

// Parse "90", " 90 " or "a 90" and check it against [minDeg, maxDeg].
// Out-of-range angles are rejected, never clamped.
inline ParseResult parseAngle(const char *text, float minDeg, float maxDeg) {
  if (text == nullptr) return {ParseStatus::NotANumber, 0.0f};

  while (isspace((unsigned char)*text)) text++;
  if ((text[0] == 'a' || text[0] == 'A') && isspace((unsigned char)text[1])) text++;
  while (isspace((unsigned char)*text)) text++;
  if (*text == '\0') return {ParseStatus::NotANumber, 0.0f};

  char *end = nullptr;
  float angle = strtof(text, &end);
  if (end == text) return {ParseStatus::NotANumber, 0.0f};
  while (isspace((unsigned char)*end)) end++;
  if (*end != '\0' || isnan(angle) || isinf(angle)) return {ParseStatus::NotANumber, 0.0f};

  if (angle < minDeg || angle > maxDeg) return {ParseStatus::OutOfRange, angle};
  return {ParseStatus::Ok, angle};
}

// Linear map: minDeg -> minUs, maxDeg -> maxUs.
inline uint16_t angleToPulseUs(float angle, float minDeg, float maxDeg,
                               uint16_t minUs, uint16_t maxUs) {
  float t = (angle - minDeg) / (maxDeg - minDeg);
  return (uint16_t)lroundf(minUs + t * ((float)maxUs - (float)minUs));
}

// 12-bit PCA9685 counter; one period = 1e6 / freqHz microseconds.
inline uint16_t pulseUsToTicks(uint16_t us, float freqHz) {
  return (uint16_t)lroundf(us * 4096.0f * freqHz / 1000000.0f);
}

}  // namespace servo
