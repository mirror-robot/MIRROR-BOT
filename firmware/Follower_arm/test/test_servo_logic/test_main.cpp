// Host-side unit tests for servo_logic.h. Run: pio test -e native
#include <unity.h>
#include <math.h>
#include "follower_config.h"
#include "servo_logic.h"

using servo::ParseStatus;

static servo::ParseResult parse(const char *s) {
  return servo::parseAngle(s, ANGLE_MIN_DEG, ANGLE_MAX_DEG);
}

void setUp() {}
void tearDown() {}

// ---- parsing / limits ----
void test_accepts_mid_angle() {
  auto r = parse("90");
  TEST_ASSERT_EQUAL(ParseStatus::Ok, r.status);
  TEST_ASSERT_EQUAL_FLOAT(90.0f, r.angle);
}
void test_accepts_lower_limit() { TEST_ASSERT_EQUAL(ParseStatus::Ok, parse("0").status); }
void test_accepts_upper_limit() { TEST_ASSERT_EQUAL(ParseStatus::Ok, parse("180").status); }
void test_accepts_decimal() {
  auto r = parse("45.5");
  TEST_ASSERT_EQUAL(ParseStatus::Ok, r.status);
  TEST_ASSERT_EQUAL_FLOAT(45.5f, r.angle);
}
void test_accepts_a_prefix_and_whitespace() {
  auto r = parse("  a 30  ");
  TEST_ASSERT_EQUAL(ParseStatus::Ok, r.status);
  TEST_ASSERT_EQUAL_FLOAT(30.0f, r.angle);
}
void test_rejects_above_max() { TEST_ASSERT_EQUAL(ParseStatus::OutOfRange, parse("181").status); }
void test_rejects_far_above_max() { TEST_ASSERT_EQUAL(ParseStatus::OutOfRange, parse("200").status); }
void test_rejects_below_min() { TEST_ASSERT_EQUAL(ParseStatus::OutOfRange, parse("-5").status); }
void test_rejects_just_over_max() { TEST_ASSERT_EQUAL(ParseStatus::OutOfRange, parse("180.01").status); }
void test_rejects_text() { TEST_ASSERT_EQUAL(ParseStatus::NotANumber, parse("abc").status); }
void test_rejects_trailing_garbage() { TEST_ASSERT_EQUAL(ParseStatus::NotANumber, parse("90abc").status); }
void test_rejects_empty() { TEST_ASSERT_EQUAL(ParseStatus::NotANumber, parse("").status); }
void test_rejects_only_prefix() { TEST_ASSERT_EQUAL(ParseStatus::NotANumber, parse("a ").status); }
void test_rejects_null() { TEST_ASSERT_EQUAL(ParseStatus::NotANumber, parse(nullptr).status); }
void test_rejects_nan() { TEST_ASSERT_EQUAL(ParseStatus::NotANumber, parse("nan").status); }
void test_rejects_inf() { TEST_ASSERT_EQUAL(ParseStatus::NotANumber, parse("inf").status); }

// ---- angle -> pulse -> ticks ----
static uint16_t us(float a) {
  return servo::angleToPulseUs(a, ANGLE_MIN_DEG, ANGLE_MAX_DEG, PULSE_MIN_US, PULSE_MAX_US);
}
void test_pulse_at_min() { TEST_ASSERT_EQUAL_UINT16(500, us(0)); }
void test_pulse_at_mid() { TEST_ASSERT_EQUAL_UINT16(1500, us(90)); }
void test_pulse_at_max() { TEST_ASSERT_EQUAL_UINT16(2500, us(180)); }
void test_pulse_is_monotonic() {
  uint16_t prev = us(0);
  for (int a = 1; a <= 180; a++) {
    uint16_t cur = us((float)a);
    TEST_ASSERT_TRUE(cur >= prev);
    prev = cur;
  }
}
void test_ticks_at_mid() { TEST_ASSERT_EQUAL_UINT16(307, servo::pulseUsToTicks(1500, PWM_FREQ_HZ)); }
void test_ticks_at_min() { TEST_ASSERT_EQUAL_UINT16(102, servo::pulseUsToTicks(500, PWM_FREQ_HZ)); }
void test_ticks_at_max() { TEST_ASSERT_EQUAL_UINT16(512, servo::pulseUsToTicks(2500, PWM_FREQ_HZ)); }
void test_ticks_fit_12_bit() {
  for (int a = 0; a <= 180; a++)
    TEST_ASSERT_TRUE(servo::pulseUsToTicks(us((float)a), PWM_FREQ_HZ) < 4096);
}

int main(int, char **) {
  UNITY_BEGIN();
  RUN_TEST(test_accepts_mid_angle);
  RUN_TEST(test_accepts_lower_limit);
  RUN_TEST(test_accepts_upper_limit);
  RUN_TEST(test_accepts_decimal);
  RUN_TEST(test_accepts_a_prefix_and_whitespace);
  RUN_TEST(test_rejects_above_max);
  RUN_TEST(test_rejects_far_above_max);
  RUN_TEST(test_rejects_below_min);
  RUN_TEST(test_rejects_just_over_max);
  RUN_TEST(test_rejects_text);
  RUN_TEST(test_rejects_trailing_garbage);
  RUN_TEST(test_rejects_empty);
  RUN_TEST(test_rejects_only_prefix);
  RUN_TEST(test_rejects_null);
  RUN_TEST(test_rejects_nan);
  RUN_TEST(test_rejects_inf);
  RUN_TEST(test_pulse_at_min);
  RUN_TEST(test_pulse_at_mid);
  RUN_TEST(test_pulse_at_max);
  RUN_TEST(test_pulse_is_monotonic);
  RUN_TEST(test_ticks_at_mid);
  RUN_TEST(test_ticks_at_min);
  RUN_TEST(test_ticks_at_max);
  RUN_TEST(test_ticks_fit_12_bit);
  return UNITY_END();
}
