#pragma once
// Live angle stream wire format. One UDP datagram = one frame.
// Two versions are accepted; the sender should use version 2.
//
// VERSION 2 (18 bytes, little-endian):
//   offset  size  field
//   0       1     version      0x02
//   1       1     flags        bit0 ENABLE, bit1 HOME, bits 2-7 must be 0
//   2       2     seq          uint16, wrap-aware ordering
//   4       2     leader_time  uint16, units of 100 us (jitter spotting only)
//   6       12    angles[6]    6 x uint16 centi-degrees, joint order 0..5
//
// VERSION 1 (17 bytes, still accepted): same as above WITHOUT the flags byte.
//   It is treated as flags = ENABLE.
//
// Flags (what the follower does with an accepted frame):
//   ENABLE=1, HOME=0  -> move to the angles in the frame        (normal streaming)
//   ENABLE=0, HOME=0  -> HOLD: stay where you are, ignore angles (pause / stop)
//   HOME=1            -> go to the home pose, ignore angles      (wins over ENABLE)
//
// The joint number is the position in the frame; there is no per-entry id.
// No Arduino or hardware calls here, so it can be unit-tested on a PC.

#include <stdint.h>
#include <stddef.h>

namespace wire {

constexpr uint8_t VERSION_1 = 1;
constexpr uint8_t VERSION_2 = 2;
constexpr int     NUM_JOINTS = 6;
constexpr size_t  FRAME_BYTES_V1 = 5 + 2 * NUM_JOINTS;   // 17
constexpr size_t  FRAME_BYTES_V2 = 6 + 2 * NUM_JOINTS;   // 18

constexpr uint8_t FLAG_ENABLE = 0x01;   // 1 = apply the angles
constexpr uint8_t FLAG_HOME   = 0x02;   // 1 = go to the home pose
constexpr uint8_t FLAG_MASK   = FLAG_ENABLE | FLAG_HOME;   // all other bits must be 0

enum class Status { Ok, BadLength, BadVersion, BadFlags, OutOfRange, StaleSeq };

struct Frame {
  uint8_t flags = FLAG_ENABLE;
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

// Validate and decode one datagram. Checks, in order: version, exact length for
// that version, flags (v2), every angle inside [minDeg, maxDeg], then sequence.
// The whole frame is dropped if any check fails, and `st` advances only on Ok.
// `out` is valid only on Ok.
inline Status decode(const uint8_t *buf, size_t len, float minDeg, float maxDeg,
                     State &st, Frame &out) {
  if (buf == nullptr || len == 0) return Status::BadLength;

  size_t headerBytes;
  uint8_t flags;
  if (buf[0] == VERSION_2) {
    if (len != FRAME_BYTES_V2) return Status::BadLength;
    flags = buf[1];
    if (flags & ~FLAG_MASK) return Status::BadFlags;
    headerBytes = 6;
  } else if (buf[0] == VERSION_1) {
    if (len != FRAME_BYTES_V1) return Status::BadLength;
    flags = FLAG_ENABLE;                       // version 1 has no flags: always "move"
    headerBytes = 5;
  } else {
    return Status::BadVersion;
  }

  // seq and time sit right after the version (v1) or after version+flags (v2).
  size_t seqAt = headerBytes - 4;
  uint16_t seq = readU16(buf + seqAt);
  Frame f;
  f.flags = flags;
  f.seq = seq;
  f.leaderTime = readU16(buf + seqAt + 2);
  for (int i = 0; i < NUM_JOINTS; i++) {
    float deg = readU16(buf + headerBytes + 2 * i) / 100.0f;
    if (deg < minDeg || deg > maxDeg) return Status::OutOfRange;
    f.angles[i] = deg;
  }

  if (st.haveSeq && !seqNewer(seq, st.lastSeq)) return Status::StaleSeq;
  st.haveSeq = true;
  st.lastSeq = seq;
  out = f;
  return Status::Ok;
}

// Build a version 2 frame (used by tests and sender-side tools). Returns FRAME_BYTES_V2.
inline size_t encodeV2(uint16_t seq, uint16_t leaderTime, uint8_t flags,
                       const uint16_t centiDeg[NUM_JOINTS], uint8_t *out) {
  out[0] = VERSION_2;
  out[1] = flags;
  writeU16(out + 2, seq);
  writeU16(out + 4, leaderTime);
  for (int i = 0; i < NUM_JOINTS; i++) writeU16(out + 6 + 2 * i, centiDeg[i]);
  return FRAME_BYTES_V2;
}

// Watchdog: true when no accepted frame has arrived for more than timeoutMs.
// Uses only the follower's own millis(), so unsynchronised clocks don't matter.
inline bool frameExpired(uint32_t nowMs, uint32_t lastRxMs, uint32_t timeoutMs) {
  return (uint32_t)(nowMs - lastRxMs) > timeoutMs;
}

}  // namespace wire
