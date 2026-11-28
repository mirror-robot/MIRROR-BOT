#pragma once
// Command protocol (PROPOSED): one JSON object per line.
//
//   laptop -> ESP32:  {"seq":12,"joint":0,"angle":90.0}
//   ESP32  -> laptop: {"seq":12,"status":"accepted","joint":0,"angle":90.0,"pulse_us":1500}
//                     {"seq":13,"status":"rejected","reason":"out_of_range","min":0.0,"max":180.0}
//
// Transport independent (USB serial now, UDP later). No Arduino or hardware
// calls here, so it is unit-tested on a PC (test/test_protocol).

#include <stdint.h>
#include <stddef.h>
#include <ArduinoJson.h>
#include "servo_logic.h"

namespace proto {

struct Limits {
  float minDeg, maxDeg;
  uint16_t minUs, maxUs;
  float freqHz;
  int joint;  // the only joint index this firmware drives
};

struct State {
  bool haveSeq = false;
  int64_t lastSeq = 0;  // advances only on accepted commands
};

struct Outcome {
  bool apply = false;     // true -> caller must write ticks to the PCA9685
  float angle = 0.0f;
  uint16_t ticks = 0;
};

inline void reject(JsonDocument &out, const char *reason) {
  out["status"] = "rejected";
  out["reason"] = reason;
}

// Parse one JSON line, validate it, and write the JSON reply into `reply`.
// `ready` is false when the PCA9685 did not initialise.
inline Outcome processLine(const char *line, State &st, const Limits &lim, bool ready,
                           char *reply, size_t replyLen) {
  Outcome res;
  JsonDocument in;
  JsonDocument out;

  if (deserializeJson(in, line) != DeserializationError::Ok || !in.is<JsonObject>()) {
    reject(out, "bad_json");
    serializeJson(out, reply, replyLen);
    return res;
  }

  if (in["seq"].is<int64_t>()) out["seq"] = in["seq"].as<int64_t>();

  if (!in["seq"].is<int64_t>() || !in["joint"].is<int>() || !in["angle"].is<float>()) {
    reject(out, "missing_field");
  } else if (in["joint"].as<int>() != lim.joint) {
    reject(out, "unknown_joint");
  } else {
    float angle = in["angle"].as<float>();
    int64_t seq = in["seq"].as<int64_t>();
    if (isnan(angle) || isinf(angle) || angle < lim.minDeg || angle > lim.maxDeg) {
      reject(out, "out_of_range");
      out["min"] = lim.minDeg;
      out["max"] = lim.maxDeg;
    } else if (st.haveSeq && seq <= st.lastSeq) {
      reject(out, "stale_seq");
    } else if (!ready) {
      reject(out, "not_ready");
    } else {
      uint16_t us = servo::angleToPulseUs(angle, lim.minDeg, lim.maxDeg, lim.minUs, lim.maxUs);
      res.apply = true;
      res.angle = angle;
      res.ticks = servo::pulseUsToTicks(us, lim.freqHz);
      st.haveSeq = true;
      st.lastSeq = seq;
      out["status"] = "accepted";
      out["joint"] = lim.joint;
      out["angle"] = angle;
      out["pulse_us"] = us;
    }
  }

  serializeJson(out, reply, replyLen);
  return res;
}

}  // namespace proto
