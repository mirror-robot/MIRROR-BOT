#pragma once
// Smooth multi-joint motion module.
//
// Each joint has its own current angle, target angle and move duration. Calling
// Mover::update(nowMs) from loop() steps every joint a little along a smoothstep
// curve and writes it out one joint after another. The writes alternate between
// motors so quickly that all joints appear to move at the same time, and each one
// eases in and out instead of jumping.
//
// No Arduino or hardware calls here: the caller supplies a WriteFn that sends an
// angle to the real servo, so this can be unit-tested on a PC like servo_logic.h.

#include <stdint.h>
#include <math.h>
#include <stdlib.h>

namespace move {

constexpr int MAX_JOINTS = 6;

// Called when a joint's angle changes. Convert angle -> pulse -> ticks and
// pwm.setPWM(...) here.
using WriteFn = void (*)(uint8_t channel, float angleDeg, void *ctx);

// 0..1 -> 0..1, zero slope at both ends (ease in / ease out).
inline float smoothstep(float t) {
  if (t <= 0.0f) return 0.0f;
  if (t >= 1.0f) return 1.0f;
  return t * t * (3.0f - 2.0f * t);
}

// Parse one line of exactly `n` angles separated by commas and/or spaces,
// e.g. "90,45.5,120,90,0,180". All-or-nothing: returns false (and leaves `out`
// partly written) if the count is wrong, a value is not a number, or any angle
// is outside [minDeg, maxDeg]. Placeholder for the real leader message format.
inline bool parseAngles(const char *text, int n, float minDeg, float maxDeg, float *out) {
  if (text == nullptr) return false;
  int got = 0;
  while (true) {
    while (*text == ' ' || *text == ',' || *text == '\t') text++;
    if (*text == '\0') break;
    if (got >= n) return false;  // too many values
    char *end = nullptr;
    float v = strtof(text, &end);
    if (end == text || isnan(v) || isinf(v) || v < minDeg || v > maxDeg) return false;
    out[got++] = v;
    text = end;
  }
  return got == n;
}

// Easing for a move. Smooth = ease in/out, for discrete moves (go home, demos).
// Linear = constant speed, for the live stream: with a ~10 ms catch-up per frame,
// smoothstep would drop velocity to zero at every frame boundary.
enum class Ease { Smooth, Linear };

class Mover {
 public:
  Mover(WriteFn write, void *ctx = nullptr) : write_(write), ctx_(ctx) {}

  // Register a joint. Returns its index, or -1 if full. The start angle is what
  // the joint is assumed to be at; nothing is written until it is told to move.
  int addJoint(uint8_t channel, float startAngleDeg) {
    if (count_ >= MAX_JOINTS) return -1;
    Joint &j = joints_[count_];
    j.channel = channel;
    j.from = j.to = j.last = startAngleDeg;
    j.startMs = 0;
    j.durationMs = 0;
    j.active = false;
    return count_++;
  }

  // Start moving a joint to targetDeg over durationMs, from wherever it is now.
  // Retargeting mid-move is fine: it restarts from the current position.
  // Limit checking is the caller's job (e.g. servo::parseAngle) - not done here.
  bool moveTo(int joint, float targetDeg, uint32_t durationMs, uint32_t nowMs,
              Ease ease = Ease::Smooth) {
    if (joint < 0 || joint >= count_) return false;
    Joint &j = joints_[joint];
    j.from = j.last;
    j.to = targetDeg;
    j.startMs = nowMs;
    j.durationMs = durationMs;
    j.ease = ease;
    j.active = true;
    return true;
  }

  // Step every active joint. Call as often as possible from loop(); a joint is
  // only written when its angle actually changed. Returns true while any joint
  // is still moving.
  bool update(uint32_t nowMs) {
    bool busy = false;
    for (int i = 0; i < count_; i++) {
      Joint &j = joints_[i];
      if (!j.active) continue;

      float t = j.durationMs == 0 ? 1.0f : (float)(nowMs - j.startMs) / (float)j.durationMs;
      float k = j.ease == Ease::Linear ? (t < 0.0f ? 0.0f : t > 1.0f ? 1.0f : t) : smoothstep(t);
      float angle = j.from + (j.to - j.from) * k;
      if (t >= 1.0f) {
        angle = j.to;
        j.active = false;
      } else {
        busy = true;
      }

      if (angle != j.last) {
        j.last = angle;
        write_(j.channel, angle, ctx_);
      }
    }
    return busy;
  }

  bool isMoving() const {
    for (int i = 0; i < count_; i++)
      if (joints_[i].active) return true;
    return false;
  }

  float angle(int joint) const {
    return (joint >= 0 && joint < count_) ? joints_[joint].last : 0.0f;
  }

  int jointCount() const { return count_; }

 private:
  struct Joint {
    uint8_t channel;
    float from, to, last;
    uint32_t startMs, durationMs;
    bool active;
    Ease ease = Ease::Smooth;
  };

  Joint joints_[MAX_JOINTS];
  int count_ = 0;
  WriteFn write_;
  void *ctx_;
};

}  // namespace move
