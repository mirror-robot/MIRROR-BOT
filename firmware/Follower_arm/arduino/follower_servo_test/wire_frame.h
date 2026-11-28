#pragma once
// Live angle stream wire format (version 1): one UDP datagram = one frame.
// Full spec and rationale: docs/Follower_ARM/ (live-stream-and-motion.md).
//
//   offset  size  field
//   0       1     version      0x01
//   1       2     seq          uint16, wrap-aware ordering
//   3       2     leader_time  uint16, units of 100 us (jitter spotting only)
//   5       12    angles[6]    6 x uint16 centi-degrees, joint order 0..5
//                              = 17 bytes, little-endian
//
// The joint number is the position in the frame; there is no per-entry id.
// No Arduino or hardware calls here, so it is unit-tested on a PC (test/test_wire).

#include <stdint.h>
#include <stddef.h>

namespace wire {

constexpr uint8_t VERSION     = 1;
constexpr int     NUM_JOINTS  = 6;
constexpr size_t  FRAME_BYTES = 5 + 2 * NUM_JOINTS;  // 17

enum class Status { Ok, BadLength, BadVersion, OutOfRange, StaleSeq };

struct Frame {
  uint16_t seq = 0;
  uint16_t leaderTime = 0;  // 100 us units, wraps every 6.5 s: compare deltas only
  float angles[NUM_JOINTS] = {};
};

struct State {
  bool haveSeq = false;
  uint16_t lastSeq = 0;  // advances only on accepted frames
};

// True if `a` is newer than `b` with 16-bit wrap-around (serial-number arithmetic).
inline bool seqNewer(uint16_t a, uint16_t b) {
  uint16_t d = (uint16_t)(a - b);
  return d != 0 && d < 0x8000;
}

inline uint16_t readU16(const uint8_t *p) { return (uint16_t)(p[0] | (p[1] << 8)); }
inline void writeU16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)(v & 0xFF); p[1] = (uint8_t)(v >> 8); }

// Validate and decode one datagram. Checks, in order: exact length, version,
// every angle inside [minDeg, maxDeg], then sequence. The whole frame is dropped
// if any check fails, and `st` advances only on Ok. `out` is valid only on Ok.
inline Status decode(const uint8_t *buf, size_t len, float minDeg, float maxDeg,
                     State &st, Frame &out) {
  if (buf == nullptr || len != FRAME_BYTES) return Status::BadLength;
  if (buf[0] != VERSION) return Status::BadVersion;

  uint16_t seq = readU16(buf + 1);
  Frame f;
  f.seq = seq;
  f.leaderTime = readU16(buf + 3);
  for (int i = 0; i < NUM_JOINTS; i++) {
    float deg = readU16(buf + 5 + 2 * i) / 100.0f;
    if (deg < minDeg || deg > maxDeg) return Status::OutOfRange;
    f.angles[i] = deg;
  }

  if (st.haveSeq && !seqNewer(seq, st.lastSeq)) return Status::StaleSeq;
  st.haveSeq = true;
  st.lastSeq = seq;
  out = f;
  return Status::Ok;
}

// Build a frame (used by tests and by sender-side tools). Returns FRAME_BYTES.
inline size_t encode(uint16_t seq, uint16_t leaderTime, const uint16_t centiDeg[NUM_JOINTS],
                     uint8_t *out) {
  out[0] = VERSION;
  writeU16(out + 1, seq);
  writeU16(out + 3, leaderTime);
  for (int i = 0; i < NUM_JOINTS; i++) writeU16(out + 5 + 2 * i, centiDeg[i]);
  return FRAME_BYTES;
}

// Watchdog: true when no accepted frame has arrived for more than timeoutMs.
// Uses only the follower's own millis(), so unsynchronised clocks don't matter.
inline bool frameExpired(uint32_t nowMs, uint32_t lastRxMs, uint32_t timeoutMs) {
  return (uint32_t)(nowMs - lastRxMs) > timeoutMs;
}

}  // namespace wire
