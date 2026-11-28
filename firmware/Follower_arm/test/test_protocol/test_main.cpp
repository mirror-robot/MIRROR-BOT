// Host-side tests for protocol.h. Run: pio test -e native
#include <unity.h>
#include <string.h>
#include "follower_config.h"
#include "protocol.h"

static const proto::Limits kLim = {ANGLE_MIN_DEG, ANGLE_MAX_DEG, PULSE_MIN_US, PULSE_MAX_US,
                                   PWM_FREQ_HZ, SERVO_JOINT};
static proto::State st;
static char reply[192];

void setUp() { st = proto::State(); reply[0] = 0; }
void tearDown() {}

static proto::Outcome run(const char *line, bool ready = true) {
  return proto::processLine(line, st, kLim, ready, reply, sizeof(reply));
}
static bool has(const char *s) { return strstr(reply, s) != nullptr; }

void test_accepts_valid_command() {
  auto o = run("{\"seq\":1,\"joint\":0,\"angle\":90}");
  TEST_ASSERT_TRUE(o.apply);
  TEST_ASSERT_EQUAL_UINT16(307, o.ticks);
  TEST_ASSERT_TRUE(has("\"status\":\"accepted\""));
  TEST_ASSERT_TRUE(has("\"seq\":1"));
  TEST_ASSERT_TRUE(has("\"pulse_us\":1500"));
}
void test_accepts_limits() {
  TEST_ASSERT_TRUE(run("{\"seq\":1,\"joint\":0,\"angle\":0}").apply);
  TEST_ASSERT_TRUE(run("{\"seq\":2,\"joint\":0,\"angle\":180}").apply);
}
void test_rejects_out_of_range() {
  auto o = run("{\"seq\":1,\"joint\":0,\"angle\":200}");
  TEST_ASSERT_FALSE(o.apply);
  TEST_ASSERT_TRUE(has("\"reason\":\"out_of_range\""));
  TEST_ASSERT_TRUE(has("\"seq\":1"));
}
void test_rejects_negative() {
  TEST_ASSERT_FALSE(run("{\"seq\":1,\"joint\":0,\"angle\":-5}").apply);
  TEST_ASSERT_TRUE(has("out_of_range"));
}
void test_rejects_bad_json() {
  TEST_ASSERT_FALSE(run("{not json").apply);
  TEST_ASSERT_TRUE(has("\"reason\":\"bad_json\""));
}
void test_rejects_non_object() {
  TEST_ASSERT_FALSE(run("[1,2,3]").apply);
  TEST_ASSERT_TRUE(has("bad_json"));
}
void test_rejects_missing_angle() {
  TEST_ASSERT_FALSE(run("{\"seq\":1,\"joint\":0}").apply);
  TEST_ASSERT_TRUE(has("missing_field"));
}
void test_rejects_missing_seq() {
  TEST_ASSERT_FALSE(run("{\"joint\":0,\"angle\":90}").apply);
  TEST_ASSERT_TRUE(has("missing_field"));
}
void test_rejects_string_angle() {
  TEST_ASSERT_FALSE(run("{\"seq\":1,\"joint\":0,\"angle\":\"90\"}").apply);
  TEST_ASSERT_TRUE(has("missing_field"));
}
void test_rejects_unknown_joint() {
  TEST_ASSERT_FALSE(run("{\"seq\":1,\"joint\":3,\"angle\":90}").apply);
  TEST_ASSERT_TRUE(has("unknown_joint"));
}
void test_rejects_duplicate_seq() {
  TEST_ASSERT_TRUE(run("{\"seq\":5,\"joint\":0,\"angle\":90}").apply);
  TEST_ASSERT_FALSE(run("{\"seq\":5,\"joint\":0,\"angle\":45}").apply);
  TEST_ASSERT_TRUE(has("stale_seq"));
}
void test_rejects_older_seq() {
  TEST_ASSERT_TRUE(run("{\"seq\":10,\"joint\":0,\"angle\":90}").apply);
  TEST_ASSERT_FALSE(run("{\"seq\":9,\"joint\":0,\"angle\":45}").apply);
  TEST_ASSERT_TRUE(has("stale_seq"));
}
void test_accepts_newer_seq() {
  TEST_ASSERT_TRUE(run("{\"seq\":10,\"joint\":0,\"angle\":90}").apply);
  TEST_ASSERT_TRUE(run("{\"seq\":11,\"joint\":0,\"angle\":45}").apply);
}
void test_rejected_command_does_not_advance_seq() {
  TEST_ASSERT_FALSE(run("{\"seq\":50,\"joint\":0,\"angle\":999}").apply);
  TEST_ASSERT_TRUE(run("{\"seq\":20,\"joint\":0,\"angle\":90}").apply);
}
void test_large_seq_ok() {
  TEST_ASSERT_TRUE(run("{\"seq\":1764250000000,\"joint\":0,\"angle\":90}").apply);
  TEST_ASSERT_TRUE(run("{\"seq\":1764250000001,\"joint\":0,\"angle\":91}").apply);
}
void test_not_ready_never_applies() {
  auto o = run("{\"seq\":1,\"joint\":0,\"angle\":90}", false);
  TEST_ASSERT_FALSE(o.apply);
  TEST_ASSERT_TRUE(has("not_ready"));
}

int main(int, char **) {
  UNITY_BEGIN();
  RUN_TEST(test_accepts_valid_command);
  RUN_TEST(test_accepts_limits);
  RUN_TEST(test_rejects_out_of_range);
  RUN_TEST(test_rejects_negative);
  RUN_TEST(test_rejects_bad_json);
  RUN_TEST(test_rejects_non_object);
  RUN_TEST(test_rejects_missing_angle);
  RUN_TEST(test_rejects_missing_seq);
  RUN_TEST(test_rejects_string_angle);
  RUN_TEST(test_rejects_unknown_joint);
  RUN_TEST(test_rejects_duplicate_seq);
  RUN_TEST(test_rejects_older_seq);
  RUN_TEST(test_accepts_newer_seq);
  RUN_TEST(test_rejected_command_does_not_advance_seq);
  RUN_TEST(test_large_seq_ok);
  RUN_TEST(test_not_ready_never_applies);
  return UNITY_END();
}
