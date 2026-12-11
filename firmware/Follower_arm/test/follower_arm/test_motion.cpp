// PC test + simulator for follower_arm (motion.h).
// Uses the REAL motion code with a fake clock and a fake PCA9685.
//
//   test_motion          -> run unit tests
//   test_motion --csv F  -> run the simulation, write every PWM write to F

#include <cstdio>
#include <cstring>
#include <cmath>
#include <vector>
#include "../../arduino/follower_arm/motion.h"
#include "../../arduino/follower_arm/dummy_messages.h"

// ---------------- Fake hardware ----------------
struct Write { int t_ms; int channel; int ticks; };
static std::vector<Write> g_log;
static int g_clock_ms = 0;

void hwWriteTicks(int channel, int ticks) { g_log.push_back({g_clock_ms, channel, ticks}); }
void hwDelay(int ms) { g_clock_ms += ms; }

static void resetSim() {
  g_log.clear();
  g_clock_ms = 0;
  for (int j = 0; j < NUM_JOINTS; j++) { currentAngle[j] = HOME_ANGLE; streamTarget[j] = HOME_ANGLE; }
}

// ---------------- Tiny test framework ----------------
static int g_checks = 0, g_fails = 0;
#define CHECK(cond) do { g_checks++; if (!(cond)) { g_fails++; \
  printf("  FAIL line %d: %s\n", __LINE__, #cond); } } while (0)

static void run(const char* name, void (*fn)()) {
  int before = g_fails;
  resetSim();
  fn();
  printf("[%s] %s\n", g_fails == before ? "PASS" : "FAIL", name);
}

// ---------------- Tests ----------------
static void test_ticks() {
  CHECK(angleToTicks(0)   == 123);   // 600 us
  CHECK(angleToTicks(90)  == 307);   // 1500 us
  CHECK(angleToTicks(180) == 492);   // 2400 us
}

static void test_clamp() {
  CHECK(clampAngle(0, -10) == 0);
  CHECK(clampAngle(0, 200) == 180);
  CHECK(clampAngle(0, 45)  == 45);
}

static void test_smoothstep_shape() {
  CHECK(smoothstep(0) == 0);
  CHECK(smoothstep(1) == 1);
  CHECK(fabs(smoothstep(0.5f) - 0.5f) < 1e-6);
  CHECK(smoothstep(0.1f) < 0.1f);    // slow start
  CHECK(smoothstep(0.9f) > 0.9f);    // slow end
}

static void test_smoothMove_lands_exactly() {
  smoothMove(2, 110, 600);
  CHECK(currentAngle[2] == 110.0f);
  CHECK(g_log.back().ticks == angleToTicks(110));
  CHECK(g_log.back().channel == JOINT_CHANNEL[2]);
}

static void test_smoothMove_timing() {
  smoothMove(0, 110, 600);
  CHECK(g_clock_ms == 600);                    // took the requested time
  CHECK(g_log.size() == 31);                   // 30 steps at 50 Hz + final exact write
  for (size_t i = 1; i < g_log.size(); i++)    // writes are 20 ms apart
    if (i < 30) CHECK(g_log[i].t_ms - g_log[i - 1].t_ms == STEP_MS);
}

static void test_smoothMove_monotonic_and_eased() {
  smoothMove(0, 110, 600);
  bool monotonic = true;
  for (size_t i = 1; i < g_log.size(); i++)
    if (g_log[i].ticks < g_log[i - 1].ticks) monotonic = false;
  CHECK(monotonic);

  // Ticks moved per step: small at the ends, big in the middle (ease in/out).
  int total = angleToTicks(110) - angleToTicks(90);
  int first = g_log[1].ticks - g_log[0].ticks;
  int mid   = g_log[16].ticks - g_log[15].ticks;
  CHECK(first <= 1);
  CHECK(mid > total / 30);                     // faster than a straight line
}

static void test_smoothMove_downward() {
  currentAngle[1] = 110;
  smoothMove(1, 90, 600);
  CHECK(currentAngle[1] == 90.0f);
  bool monotonic = true;
  for (size_t i = 1; i < g_log.size(); i++)
    if (g_log[i].ticks > g_log[i - 1].ticks) monotonic = false;
  CHECK(monotonic);
}

static void test_smoothMove_clamps_target() {
  smoothMove(0, 500, 200);
  CHECK(currentAngle[0] == LIMIT_MAX[0]);
  smoothMove(0, -50, 200);
  CHECK(currentAngle[0] == LIMIT_MIN[0]);
  for (size_t i = 0; i < g_log.size(); i++)    // never outside valid tick range
    CHECK(g_log[i].ticks >= angleToTicks(LIMIT_MIN[0]) && g_log[i].ticks <= angleToTicks(LIMIT_MAX[0]));
}

static void test_smoothMove_zero_duration() {
  smoothMove(3, 100, 0);
  CHECK(currentAngle[3] == 100.0f);
}

static void test_smoothMove_same_target() {
  smoothMove(4, 90, 600);                      // already at 90
  for (size_t i = 0; i < g_log.size(); i++) CHECK(g_log[i].ticks == angleToTicks(90));
}

static void test_startup() {
  gentleStartup();
  CHECK(g_log.size() == (size_t)NUM_JOINTS);
  for (int j = 0; j < NUM_JOINTS; j++) {
    CHECK(g_log[j].channel == JOINT_CHANNEL[j]);
    CHECK(g_log[j].ticks == angleToTicks(90));
    CHECK(g_log[j].t_ms == j * STARTUP_DELAY_MS);   // one at a time, 400 ms apart
  }
}

static void test_wiggle_one_joint() {
  wiggleJoint(3);
  CHECK(g_clock_ms == 600 + 300 + 600 + 500);
  CHECK(currentAngle[3] == HOME_ANGLE);
  int maxTicks = 0;
  for (size_t i = 0; i < g_log.size(); i++) {
    CHECK(g_log[i].channel == JOINT_CHANNEL[3]);    // only this servo moved
    if (g_log[i].ticks > maxTicks) maxTicks = g_log[i].ticks;
  }
  CHECK(maxTicks == angleToTicks(110));             // reached 110, not beyond
}

static void test_full_cycle_order() {
  for (int j = 0; j < NUM_JOINTS; j++) wiggleJoint(j);
  CHECK(g_clock_ms == NUM_JOINTS * 2000);
  int lastChannel = -1;                             // channels appear in order 0..5
  for (size_t i = 0; i < g_log.size(); i++) {
    CHECK(g_log[i].channel >= lastChannel);
    lastChannel = g_log[i].channel;
  }
  for (int j = 0; j < NUM_JOINTS; j++) CHECK(currentAngle[j] == HOME_ANGLE);
}

static void test_pair_moves_together() {
  smoothMovePair(0, 110, 1, 110, 600);
  CHECK(currentAngle[0] == 110.0f && currentAngle[1] == 110.0f);
  CHECK(g_clock_ms == 600);                          // a pair takes the SAME time as one joint
  CHECK(g_log.size() == 62);                         // 31 writes x 2 joints
  // Each step writes channel 0 then channel 1 at the same timestamp.
  for (size_t i = 0; i + 1 < g_log.size(); i += 2) {
    CHECK(g_log[i].channel == 0 && g_log[i + 1].channel == 1);
    CHECK(g_log[i].t_ms == g_log[i + 1].t_ms);
    CHECK(g_log[i].ticks == g_log[i + 1].ticks);     // same start/target -> identical motion
  }
}

static void test_pair_different_targets() {
  currentAngle[2] = 90; currentAngle[3] = 120;
  smoothMovePair(2, 110, 3, 90, 600);                // one up, one down
  CHECK(currentAngle[2] == 110.0f && currentAngle[3] == 90.0f);
  CHECK(g_clock_ms == 600);                          // both finish together
}

static void test_pair_leaves_others_alone() {
  wigglePair(2, 3);
  for (size_t i = 0; i < g_log.size(); i++)
    CHECK(g_log[i].channel == 2 || g_log[i].channel == 3);
  CHECK(g_clock_ms == 600 + 300 + 600 + 500);
  CHECK(currentAngle[2] == HOME_ANGLE && currentAngle[3] == HOME_ANGLE);
}

static void test_pair_full_cycle() {
  wigglePair(0, 1); wigglePair(2, 3); wigglePair(4, 5);
  CHECK(g_clock_ms == 3 * 2000);                     // 6 s per cycle (was 12 s one-by-one)
  for (int j = 0; j < NUM_JOINTS; j++) CHECK(currentAngle[j] == HOME_ANGLE);
}

static void test_triple_moves_together() {
  smoothMoveTriple(0, 110, 1, 110, 2, 110, 600);
  CHECK(g_clock_ms == 600);                          // same time as one joint
  CHECK(g_log.size() == 93);                         // 31 writes x 3 joints
  for (size_t i = 0; i + 2 < g_log.size(); i += 3) {
    CHECK(g_log[i].channel == 0 && g_log[i + 1].channel == 1 && g_log[i + 2].channel == 2);
    CHECK(g_log[i].t_ms == g_log[i + 1].t_ms && g_log[i].t_ms == g_log[i + 2].t_ms);
  }
  for (int j = 0; j < 3; j++) CHECK(currentAngle[j] == 110.0f);
}

static void test_triple_different_targets() {
  currentAngle[3] = 100; currentAngle[4] = 90; currentAngle[5] = 120;
  smoothMoveTriple(3, 110, 4, 90, 5, 60, 600);       // up, hold, down
  CHECK(currentAngle[3] == 110.0f && currentAngle[4] == 90.0f && currentAngle[5] == 60.0f);
  CHECK(g_clock_ms == 600);
}

static void test_triple_leaves_others_alone() {
  wiggleTriple(3, 4, 5);
  for (size_t i = 0; i < g_log.size(); i++) CHECK(g_log[i].channel >= 3);
  CHECK(g_clock_ms == 2000);
  for (int j = 3; j < 6; j++) CHECK(currentAngle[j] == HOME_ANGLE);
  for (int j = 0; j < 3; j++) CHECK(currentAngle[j] == HOME_ANGLE);   // untouched
}

static void test_triple_full_cycle() {
  wiggleTriple(0, 1, 2); wiggleTriple(3, 4, 5);
  CHECK(g_clock_ms == 2 * 2000);                     // 4 s per cycle
  for (int j = 0; j < NUM_JOINTS; j++) CHECK(currentAngle[j] == HOME_ANGLE);
}

static void test_bad_inputs_are_safe() {
  smoothMove(7, 110, 600);                           // joint does not exist
  smoothMove(-1, 110, 600);
  CHECK(g_log.empty() && g_clock_ms == 0);           // nothing written, no crash
  int many[8] = {0, 1, 2, 3, 4, 5, 0, 1};
  float tg[8] = {110, 110, 110, 110, 110, 110, 110, 110};
  smoothMoveMulti(many, tg, 8, 200);                 // count too big is capped at 6
  for (size_t i = 0; i < g_log.size(); i++) CHECK(g_log[i].channel >= 0 && g_log[i].channel < NUM_JOINTS);
}

// ---------------- Message tests (v4) ----------------
static void test_message_pose_moves_all_joints() {
  wire::State st;
  CHECK(handleMessage(MSG_POSE, sizeof(MSG_POSE), st) == wire::Status::Ok);
  const float expect[6] = {110, 70, 100, 80, 120, 60};
  for (int j = 0; j < 6; j++) CHECK(fabs(currentAngle[j] - expect[j]) < 0.01f);
  CHECK(g_clock_ms == MESSAGE_MOVE_MS);              // all six moved together in one move
  CHECK(g_log.size() == (size_t)(6 * (MESSAGE_MOVE_MS / STEP_MS + 1)));
}

static void test_message_good_sequence() {
  wire::State st;
  CHECK(handleMessage(MSG_HOME_V1, sizeof(MSG_HOME_V1), st) == wire::Status::Ok);   // legacy v1
  CHECK(handleMessage(MSG_POSE, sizeof(MSG_POSE), st) == wire::Status::Ok);
  CHECK(handleMessage(MSG_HOLD, sizeof(MSG_HOLD), st) == wire::Status::Ok);
  CHECK(handleMessage(MSG_HOME_CMD, sizeof(MSG_HOME_CMD), st) == wire::Status::Ok);
  for (int j = 0; j < 6; j++) CHECK(fabs(currentAngle[j] - 90.0f) < 0.01f);
}

static void test_message_v1_still_works() {
  wire::State st;
  Action a;
  CHECK(handleMessage(MSG_HOME_V1, sizeof(MSG_HOME_V1), st, &a) == wire::Status::Ok);
  CHECK(a == Action::Moved);                         // v1 means "move"
}

static void test_message_hold_does_not_move() {
  wire::State st;
  handleMessage(MSG_POSE, sizeof(MSG_POSE), st);     // arm now at the pose
  g_log.clear();
  Action a;
  CHECK(handleMessage(MSG_HOLD, sizeof(MSG_HOLD), st, &a) == wire::Status::Ok);
  CHECK(a == Action::Held);
  CHECK(g_log.empty());                              // accepted, but nothing written
  CHECK(fabs(currentAngle[0] - 110.0f) < 0.01f);     // still at the pose, not 60
}

static void test_message_home_flag_goes_home() {
  wire::State st;
  handleMessage(MSG_POSE, sizeof(MSG_POSE), st);
  Action a;
  CHECK(handleMessage(MSG_HOME_CMD, sizeof(MSG_HOME_CMD), st, &a) == wire::Status::Ok);
  CHECK(a == Action::Homed);
  for (int j = 0; j < 6; j++) CHECK(fabs(currentAngle[j] - HOME_ANGLE) < 0.01f);
}

static void test_message_home_beats_enable() {
  wire::State st;
  uint8_t m[18];
  memcpy(m, MSG_POSE, 18);
  m[1] = wire::FLAG_ENABLE | wire::FLAG_HOME;        // both flags, angles say 110/70/...
  Action a;
  CHECK(handleMessage(m, sizeof(m), st, &a) == wire::Status::Ok);
  CHECK(a == Action::Homed);
  for (int j = 0; j < 6; j++) CHECK(fabs(currentAngle[j] - HOME_ANGLE) < 0.01f);
}

static void test_message_bad_ones_do_not_move() {
  wire::State st;
  handleMessage(MSG_POSE, sizeof(MSG_POSE), st);     // accepted: seq 2
  g_log.clear();
  float before[6];
  for (int j = 0; j < 6; j++) before[j] = currentAngle[j];

  CHECK(handleMessage(MSG_STALE, sizeof(MSG_STALE), st)               == wire::Status::StaleSeq);
  CHECK(handleMessage(MSG_OUT_OF_RANGE, sizeof(MSG_OUT_OF_RANGE), st) == wire::Status::OutOfRange);
  CHECK(handleMessage(MSG_TOO_SHORT, sizeof(MSG_TOO_SHORT), st)       == wire::Status::BadLength);
  CHECK(handleMessage(MSG_BAD_VERSION, sizeof(MSG_BAD_VERSION), st)   == wire::Status::BadVersion);
  CHECK(handleMessage(MSG_BAD_FLAGS, sizeof(MSG_BAD_FLAGS), st)       == wire::Status::BadFlags);
  CHECK(handleMessage(nullptr, 18, st)                                == wire::Status::BadLength);
  CHECK(handleMessage(MSG_POSE, 0, st)                                == wire::Status::BadLength);

  Action a;
  handleMessage(MSG_BAD_FLAGS, sizeof(MSG_BAD_FLAGS), st, &a);
  CHECK(a == Action::None);

  CHECK(g_log.empty());                              // no PWM written for any bad message
  for (int j = 0; j < 6; j++) CHECK(currentAngle[j] == before[j]);
}

static void test_message_length_depends_on_version() {
  wire::State st;
  uint8_t v1as18[18];
  memcpy(v1as18, MSG_POSE, 18);
  v1as18[0] = 1;                                     // says v1 but is 18 bytes
  CHECK(handleMessage(v1as18, 18, st) == wire::Status::BadLength);
  CHECK(handleMessage(MSG_HOME_V1, 18, st) == wire::Status::BadLength);   // v1 header, wrong size
}

static void test_message_rejected_does_not_advance_seq() {
  wire::State st;
  handleMessage(MSG_HOME_V1, sizeof(MSG_HOME_V1), st);            // seq 1
  handleMessage(MSG_OUT_OF_RANGE, sizeof(MSG_OUT_OF_RANGE), st);  // seq 4, rejected
  // seq 2 must still be accepted, because the rejected seq 4 changed nothing.
  CHECK(handleMessage(MSG_POSE, sizeof(MSG_POSE), st) == wire::Status::Ok);
}

static void test_message_bytes_decode_correctly() {
  wire::State st;
  wire::Frame f;
  CHECK(wire::decode(MSG_POSE, sizeof(MSG_POSE), 0, 180, st, f) == wire::Status::Ok);
  CHECK(f.flags == wire::FLAG_ENABLE);
  CHECK(f.seq == 2 && f.leaderTime == 10);
  CHECK(fabs(f.angles[0] - 110.0f) < 0.001f && fabs(f.angles[5] - 60.0f) < 0.001f);
}

static void test_message_encode_roundtrip() {
  const uint16_t centi[6] = {0, 4500, 9000, 12345, 17999, 18000};
  uint8_t buf[18];
  CHECK(wire::encodeV2(65535, 777, wire::FLAG_ENABLE, centi, buf) == 18);
  wire::State st;
  wire::Frame f;
  CHECK(wire::decode(buf, 18, 0, 180, st, f) == wire::Status::Ok);
  CHECK(f.seq == 65535 && f.leaderTime == 777);
  for (int j = 0; j < 6; j++) CHECK(fabs(f.angles[j] - centi[j] / 100.0f) < 0.001f);
  uint8_t next[18];                                  // seq wraps: 0 is newer than 65535
  wire::encodeV2(0, 778, wire::FLAG_ENABLE, centi, next);
  CHECK(wire::decode(next, 18, 0, 180, st, f) == wire::Status::Ok);
}

// ---------------- Live stream tests (v5) ----------------
static void test_stream_message_sets_target_only() {
  wire::State st;
  Action a;
  CHECK(handleStreamMessage(MSG_POSE, sizeof(MSG_POSE), st, &a) == wire::Status::Ok);
  CHECK(a == Action::Moved);
  CHECK(g_log.empty() && g_clock_ms == 0);           // no write, no waiting: only the target changed
  CHECK(streamTarget[0] == 110.0f && streamTarget[5] == 60.0f);
  CHECK(currentAngle[0] == 90.0f);                   // servo has not moved yet
}

static void test_stream_step_limits_speed() {
  wire::State st;
  handleStreamMessage(MSG_POSE, sizeof(MSG_POSE), st);    // joint 0 wants 110 (+20)
  streamStep(STREAM_STEP_MS);
  float maxStep = STREAM_MAX_SPEED_DPS * STREAM_STEP_MS / 1000.0f;
  CHECK(fabs(currentAngle[0] - (90.0f + maxStep)) < 0.001f);   // moved only one step
  CHECK(currentAngle[1] < 90.0f && currentAngle[1] > 90.0f - maxStep - 0.001f);  // joint 1 goes down
}

static void test_stream_reaches_target_exactly() {
  wire::State st;
  handleStreamMessage(MSG_POSE, sizeof(MSG_POSE), st);
  for (int i = 0; i < 100; i++) streamStep(STREAM_STEP_MS);
  const float expect[6] = {110, 70, 100, 80, 120, 60};
  for (int j = 0; j < 6; j++) CHECK(currentAngle[j] == expect[j]);
  size_t writes = g_log.size();
  streamStep(STREAM_STEP_MS);
  CHECK(g_log.size() == writes);                     // at target: no more PWM writes
}

static void test_stream_newest_frame_wins() {
  wire::State st;
  uint16_t a1[6] = {5000, 5000, 5000, 5000, 5000, 5000};
  uint16_t a2[6] = {13000, 13000, 13000, 13000, 13000, 13000};
  uint8_t f1[18], f2[18];
  wire::encodeV2(10, 0, wire::FLAG_ENABLE, a1, f1);
  wire::encodeV2(11, 0, wire::FLAG_ENABLE, a2, f2);
  handleStreamMessage(f1, 18, st);
  handleStreamMessage(f2, 18, st);                   // two frames before any step
  CHECK(streamTarget[0] == 130.0f);                  // only the newest counts
  handleStreamMessage(f1, 18, st);                   // an older seq arrives late
  CHECK(streamTarget[0] == 130.0f);                  // ignored
}

static void test_stream_hold_and_home() {
  wire::State st;
  handleStreamMessage(MSG_POSE, sizeof(MSG_POSE), st);
  for (int i = 0; i < 100; i++) streamStep(STREAM_STEP_MS);   // arm at the pose
  Action a;
  handleStreamMessage(MSG_HOLD, sizeof(MSG_HOLD), st, &a);
  CHECK(a == Action::Held);
  CHECK(streamTarget[0] == 110.0f);                  // hold = stay at the pose, not 60
  handleStreamMessage(MSG_HOME_CMD, sizeof(MSG_HOME_CMD), st, &a);
  CHECK(a == Action::Homed);
  for (int i = 0; i < 100; i++) streamStep(STREAM_STEP_MS);
  for (int j = 0; j < 6; j++) CHECK(currentAngle[j] == HOME_ANGLE);
}

static void test_stream_bad_message_changes_nothing() {
  wire::State st;
  handleStreamMessage(MSG_POSE, sizeof(MSG_POSE), st);
  float before[6];
  for (int j = 0; j < 6; j++) before[j] = streamTarget[j];
  CHECK(handleStreamMessage(MSG_OUT_OF_RANGE, sizeof(MSG_OUT_OF_RANGE), st) == wire::Status::OutOfRange);
  CHECK(handleStreamMessage(MSG_BAD_FLAGS, sizeof(MSG_BAD_FLAGS), st)       == wire::Status::BadFlags);
  CHECK(handleStreamMessage(MSG_TOO_SHORT, sizeof(MSG_TOO_SHORT), st)       == wire::Status::BadLength);
  CHECK(handleStreamMessage(MSG_STALE, sizeof(MSG_STALE), st)               == wire::Status::StaleSeq);
  for (int j = 0; j < 6; j++) CHECK(streamTarget[j] == before[j]);
}

static void test_stream_watchdog_helper() {
  CHECK(!wire::frameExpired(1000, 900, FRAME_TIMEOUT_MS));    // 100 ms: fine
  CHECK(wire::frameExpired(1300, 1000, FRAME_TIMEOUT_MS));    // 300 ms: expired
  CHECK(!wire::frameExpired(50, 4294967000u, FRAME_TIMEOUT_MS));  // millis() wrap-around is safe
}

// ---------------- Simulation dump ----------------
static void writeCsv(const char* path) {
  resetSim();
  gentleStartup();
  wiggleTriple(0, 1, 2); wiggleTriple(3, 4, 5);
  FILE* f = fopen(path, "w");
  if (!f) { printf("cannot open %s\n", path); return; }
  fprintf(f, "t_ms,channel,ticks\n");
  for (size_t i = 0; i < g_log.size(); i++)
    fprintf(f, "%d,%d,%d\n", g_log[i].t_ms, g_log[i].channel, g_log[i].ticks);
  fclose(f);
  printf("simulation: %zu PWM writes, %d ms -> %s\n", g_log.size(), g_clock_ms, path);
}

int main(int argc, char** argv) {
  if (argc == 3 && strcmp(argv[1], "--csv") == 0) { writeCsv(argv[2]); return 0; }

  run("angle -> ticks",                test_ticks);
  run("clamp",                         test_clamp);
  run("smoothstep shape",              test_smoothstep_shape);
  run("smoothMove lands exactly",      test_smoothMove_lands_exactly);
  run("smoothMove timing (50 Hz)",     test_smoothMove_timing);
  run("smoothMove eased + monotonic",  test_smoothMove_monotonic_and_eased);
  run("smoothMove downward",           test_smoothMove_downward);
  run("smoothMove clamps target",      test_smoothMove_clamps_target);
  run("smoothMove zero duration",      test_smoothMove_zero_duration);
  run("smoothMove same target",        test_smoothMove_same_target);
  run("startup one by one",            test_startup);
  run("wiggle one joint",              test_wiggle_one_joint);
  run("full cycle order + timing",     test_full_cycle_order);

  run("pair moves together",           test_pair_moves_together);
  run("pair different targets",        test_pair_different_targets);
  run("pair leaves others alone",      test_pair_leaves_others_alone);
  run("pair full cycle",               test_pair_full_cycle);

  run("triple moves together",         test_triple_moves_together);
  run("triple different targets",      test_triple_different_targets);
  run("triple leaves others alone",    test_triple_leaves_others_alone);
  run("triple full cycle",             test_triple_full_cycle);

  run("bad inputs are safe",           test_bad_inputs_are_safe);

  run("message: pose moves 6 joints",  test_message_pose_moves_all_joints);
  run("message: good sequence",        test_message_good_sequence);
  run("message: v1 still works",       test_message_v1_still_works);
  run("message: HOLD does not move",   test_message_hold_does_not_move);
  run("message: HOME flag goes home",  test_message_home_flag_goes_home);
  run("message: HOME beats ENABLE",    test_message_home_beats_enable);
  run("message: bad ones don't move",  test_message_bad_ones_do_not_move);
  run("message: length per version",   test_message_length_depends_on_version);
  run("message: reject keeps seq",     test_message_rejected_does_not_advance_seq);
  run("message: bytes decode",         test_message_bytes_decode_correctly);
  run("message: encode round trip",    test_message_encode_roundtrip);

  run("stream: sets target only",      test_stream_message_sets_target_only);
  run("stream: speed limit",           test_stream_step_limits_speed);
  run("stream: reaches target",        test_stream_reaches_target_exactly);
  run("stream: newest frame wins",     test_stream_newest_frame_wins);
  run("stream: hold and home",         test_stream_hold_and_home);
  run("stream: bad msg changes nothing", test_stream_bad_message_changes_nothing);
  run("stream: watchdog helper",       test_stream_watchdog_helper);

  printf("\n%d checks, %d failed\n", g_checks, g_fails);
  return g_fails ? 1 : 0;
}
