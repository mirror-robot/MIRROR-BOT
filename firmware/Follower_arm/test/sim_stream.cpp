// End-to-end host simulation of the follower pipeline, no hardware:
//   leader signal -> 17-byte frames @100 Hz -> lossy/jittery network ->
//   wire::decode -> move::Mover -> PCA9685 (50 Hz refresh) -> servo angle.
// Reports how far the servo output lags the leader signal.
//
// Build (any C++17 compiler), from firmware/Follower_arm:
//   c++ -std=c++17 -Iarduino/follower_servo_test test/sim_stream.cpp -o sim && ./sim
#include <stdio.h>
#include <stdint.h>
#include <math.h>
#include <vector>
#include <algorithm>
#include "follower_config.h"
#include "wire_frame.h"
#include "move.h"

static uint32_t rngState = 12345;
static float rnd() {  // deterministic 0..1
  rngState = rngState * 1664525u + 1013904223u;
  return (rngState >> 8) / 16777216.0f;
}

// Leader motion: six joints, 0.5 to 1.5 Hz sines around 90 deg, +-60 deg.
static float leaderAngle(int joint, double tSec) {
  return 90.0f + 60.0f * (float)sin(2.0 * 3.14159265358979323846 * (0.5 + 0.2 * joint) * tSec);
}

struct Packet { uint64_t arriveUs; uint8_t bytes[wire::FRAME_BYTES]; };

struct Net {
  float minMs, maxMs, loss, spikeProb, spikeMs;
};

struct Result {
  int sent = 0, lost = 0, accepted = 0, stale = 0;
  int bestLagMs = 0;
  double errAtBest = 0, errNoLag = 0, maxErrAtBest = 0;
};

static float g_servoCmd[8];  // last angle written per PCA channel
static void writeServo(uint8_t ch, float a, void *) { g_servoCmd[ch] = a; }

static Result run(const Net &net, uint32_t catchupMs, move::Ease ease, double seconds) {
  Result R;
  std::vector<Packet> inflight;
  move::Mover mover(writeServo);
  for (int i = 0; i < wire::NUM_JOINTS; i++) {
    mover.addJoint(JOINT_CHANNELS[i], leaderAngle(i, 0));
    g_servoCmd[JOINT_CHANNELS[i]] = leaderAngle(i, 0);
  }
  wire::State st;

  const uint64_t endUs = (uint64_t)(seconds * 1e6);
  float servoOut[wire::NUM_JOINTS];  // what the servo is actually told, refreshed at 50 Hz
  for (int i = 0; i < wire::NUM_JOINTS; i++) servoOut[i] = leaderAngle(i, 0);
  std::vector<std::vector<float>> out(wire::NUM_JOINTS);  // sampled every 1 ms

  uint16_t seq = 0;
  for (uint64_t t = 0; t < endUs; t += 500) {  // follower loop() ~2 kHz
    // leader: frame every 10 ms
    if (t % 10000 == 0) {
      uint16_t c[wire::NUM_JOINTS];
      for (int i = 0; i < wire::NUM_JOINTS; i++) c[i] = (uint16_t)lroundf(leaderAngle(i, t / 1e6) * 100.0f);
      Packet p;
      wire::encode(seq++, (uint16_t)(t / 100), c, p.bytes);
      R.sent++;
      if (rnd() < net.loss) {
        R.lost++;
      } else {
        float d = net.minMs + rnd() * (net.maxMs - net.minMs);
        if (rnd() < net.spikeProb) d += net.spikeMs;
        p.arriveUs = t + (uint64_t)(d * 1000.0f);
        inflight.push_back(p);
      }
    }

    // follower: take packets that have arrived (in arrival order), decode, retarget
    std::sort(inflight.begin(), inflight.end(),
              [](const Packet &a, const Packet &b) { return a.arriveUs < b.arriveUs; });
    while (!inflight.empty() && inflight.front().arriveUs <= t) {
      wire::Frame f;
      wire::Status s = wire::decode(inflight.front().bytes, wire::FRAME_BYTES, ANGLE_MIN_DEG, ANGLE_MAX_DEG, st, f);
      if (s == wire::Status::Ok) {
        R.accepted++;
        for (int i = 0; i < wire::NUM_JOINTS; i++) mover.moveTo(i, f.angles[i], catchupMs, (uint32_t)(t / 1000), ease);
      } else if (s == wire::Status::StaleSeq) {
        R.stale++;
      }
      inflight.erase(inflight.begin());
    }
    mover.update((uint32_t)(t / 1000));

    // PCA9685 / servo: a new pulse width only takes effect every 20 ms
    if (t % 20000 == 0)
      for (int i = 0; i < wire::NUM_JOINTS; i++) servoOut[i] = g_servoCmd[JOINT_CHANNELS[i]];
    if (t % 1000 == 0)
      for (int i = 0; i < wire::NUM_JOINTS; i++) out[i].push_back(servoOut[i]);
  }

  // find the delay d that makes servo(t) best match leader(t - d); skip the first 1 s
  double bestErr = 1e18;
  for (int lag = 0; lag <= 150; lag++) {
    double sum = 0, mx = 0;
    int n = 0;
    for (size_t k = 1000; k < out[0].size(); k++)
      for (int i = 0; i < wire::NUM_JOINTS; i++) {
        double e = fabs(out[i][k] - leaderAngle(i, (k - lag) / 1000.0));
        sum += e; mx = std::max(mx, e); n++;
      }
    if (sum / n < bestErr) { bestErr = sum / n; R.bestLagMs = lag; R.errAtBest = sum / n; R.maxErrAtBest = mx; }
    if (lag == 0) R.errNoLag = sum / n;
  }
  return R;
}

static void report(const char *name, const Net &net, uint32_t catchup, move::Ease ease) {
  Result r = run(net, catchup, ease, 10.0);
  printf("%-46s lag %3d ms | err@lag mean %.2f max %.2f deg | frames sent %d lost %d stale %d applied %d\n",
         name, r.bestLagMs, r.errAtBest, r.maxErrAtBest, r.sent, r.lost, r.stale, r.accepted);
}

int main() {
  Net ideal = {0, 0, 0, 0, 0};
  Net wifi = {2, 6, 0.02f, 0.0f, 0};
  Net bad = {2, 10, 0.05f, 0.03f, 40};

  puts("Servo output vs leader signal, 10 s of motion, 6 joints, 100 Hz frames, 50 Hz PWM refresh");
  puts("(lag = best-fit delay; network delay is included in it)\n");
  report("ideal network, linear 10 ms (current design)", ideal, 10, move::Ease::Linear);
  report("wifi 2-6 ms, 2% loss, linear 10 ms", wifi, 10, move::Ease::Linear);
  report("bad wifi 2-10 ms + 3% 40 ms spikes, 5% loss, linear", bad, 10, move::Ease::Linear);
  report("wifi 2-6 ms, smoothstep 10 ms", wifi, 10, move::Ease::Smooth);
  report("wifi 2-6 ms, linear 100 ms (old setting)", wifi, 100, move::Ease::Linear);
  report("wifi 2-6 ms, smoothstep 100 ms (first version)", wifi, 100, move::Ease::Smooth);

  // watchdog: frames stop at t = 1000 ms; follower must notice within FRAME_TIMEOUT_MS
  uint32_t lastRx = 1000, firedAt = 0;
  for (uint32_t now = 1000; now < 2000; now++)
    if (wire::frameExpired(now, lastRx, FRAME_TIMEOUT_MS)) { firedAt = now; break; }
  printf("\nwatchdog: frames stop at 1000 ms, expired flagged at %u ms (timeout %u ms)\n", firedAt, (unsigned)FRAME_TIMEOUT_MS);
  return 0;
}
