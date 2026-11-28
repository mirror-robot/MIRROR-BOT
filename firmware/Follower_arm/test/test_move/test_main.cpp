// Host-side unit tests for move.h. Run: pio test -e native
#include <unity.h>
#include "move.h"

using move::Ease;

struct Log {
  int writes = 0;
  uint8_t lastChannel = 255;
  float angle[8] = {};
};

static void sink(uint8_t ch, float a, void *ctx) {
  Log *l = static_cast<Log *>(ctx);
  l->writes++;
  l->lastChannel = ch;
  l->angle[ch] = a;
}

void setUp() {}
void tearDown() {}

void test_no_write_until_told_to_move() {
  Log l;
  move::Mover m(sink, &l);
  m.addJoint(0, 90);
  TEST_ASSERT_FALSE(m.update(1000));
  TEST_ASSERT_EQUAL(0, l.writes);
}

void test_smooth_hits_target_and_midpoint() {
  Log l;
  move::Mover m(sink, &l);
  m.addJoint(0, 0);
  m.moveTo(0, 100, 100, 0);
  m.update(50);
  TEST_ASSERT_EQUAL_FLOAT(50.0f, l.angle[0]);  // smoothstep(0.5) = 0.5
  m.update(25);                                 // (time going back is not used by loop; just checking shape)
  m.moveTo(0, 100, 100, 0);
  m.update(100);
  TEST_ASSERT_EQUAL_FLOAT(100.0f, l.angle[0]);
  TEST_ASSERT_FALSE(m.isMoving());
}

void test_smooth_eases_in() {
  Log l;
  move::Mover m(sink, &l);
  m.addJoint(0, 0);
  m.moveTo(0, 100, 100, 0);
  m.update(10);
  TEST_ASSERT_TRUE(l.angle[0] < 10.0f);  // slower than linear at the start
}

void test_linear_is_constant_speed() {
  Log l;
  move::Mover m(sink, &l);
  m.addJoint(0, 0);
  m.moveTo(0, 100, 100, 0, Ease::Linear);
  m.update(10);
  TEST_ASSERT_EQUAL_FLOAT(10.0f, l.angle[0]);
  m.update(70);
  TEST_ASSERT_EQUAL_FLOAT(70.0f, l.angle[0]);
}

void test_all_joints_move_together() {
  Log l;
  move::Mover m(sink, &l);
  for (int i = 0; i < 6; i++) m.addJoint(i, 0);
  for (int i = 0; i < 6; i++) m.moveTo(i, 10.0f * (i + 1), 10, 0, Ease::Linear);
  m.update(5);  // halfway for every joint at once
  for (int i = 0; i < 6; i++) TEST_ASSERT_EQUAL_FLOAT(5.0f * (i + 1), l.angle[i]);
  m.update(10);
  for (int i = 0; i < 6; i++) TEST_ASSERT_EQUAL_FLOAT(10.0f * (i + 1), l.angle[i]);
  TEST_ASSERT_FALSE(m.isMoving());
}

void test_retarget_restarts_from_current_position() {
  Log l;
  move::Mover m(sink, &l);
  m.addJoint(0, 0);
  m.moveTo(0, 100, 100, 0, Ease::Linear);
  m.update(50);  // at 50
  m.moveTo(0, 0, 100, 50, Ease::Linear);
  m.update(100);  // halfway back: 25
  TEST_ASSERT_EQUAL_FLOAT(25.0f, l.angle[0]);
}

void test_streaming_tracks_without_overshoot() {
  Log l;
  move::Mover m(sink, &l);
  m.addJoint(0, 0);
  float prev = 0;
  for (uint32_t t = 0; t < 1000; t += 10) {  // 100 Hz ramp 0 -> 100
    m.moveTo(0, t / 10.0f, 10, t, Ease::Linear);
    m.update(t + 5);
    TEST_ASSERT_TRUE(l.angle[0] >= prev);
    TEST_ASSERT_TRUE(l.angle[0] <= t / 10.0f);
    prev = l.angle[0];
  }
}

void test_zero_duration_jumps() {
  Log l;
  move::Mover m(sink, &l);
  m.addJoint(0, 0);
  m.moveTo(0, 77, 0, 5);
  m.update(5);
  TEST_ASSERT_EQUAL_FLOAT(77.0f, l.angle[0]);
}

void test_writes_only_on_change() {
  Log l;
  move::Mover m(sink, &l);
  m.addJoint(0, 50);
  m.moveTo(0, 50, 100, 0);  // already there
  m.update(10);
  TEST_ASSERT_EQUAL(0, l.writes);
}

void test_channel_mapping_and_capacity() {
  Log l;
  move::Mover m(sink, &l);
  TEST_ASSERT_EQUAL(0, m.addJoint(7, 0));
  m.moveTo(0, 10, 0, 0);
  m.update(0);
  TEST_ASSERT_EQUAL(7, l.lastChannel);
  for (int i = 1; i < move::MAX_JOINTS; i++) m.addJoint(i, 0);
  TEST_ASSERT_EQUAL(-1, m.addJoint(9, 0));
  TEST_ASSERT_FALSE(m.moveTo(99, 1, 1, 0));
}

void test_parse_angles() {
  float a[6];
  TEST_ASSERT_TRUE(move::parseAngles("90,45.5, 120 0,0,180", 6, 0, 180, a));
  TEST_ASSERT_EQUAL_FLOAT(45.5f, a[1]);
  TEST_ASSERT_EQUAL_FLOAT(180.0f, a[5]);
  TEST_ASSERT_FALSE(move::parseAngles("1,2,3", 6, 0, 180, a));          // too few
  TEST_ASSERT_FALSE(move::parseAngles("1,2,3,4,5,6,7", 6, 0, 180, a));  // too many
  TEST_ASSERT_FALSE(move::parseAngles("1,2,3,4,5,181", 6, 0, 180, a));  // out of range
  TEST_ASSERT_FALSE(move::parseAngles("1,2,x,4,5,6", 6, 0, 180, a));    // not a number
}

int main() {
  UNITY_BEGIN();
  RUN_TEST(test_no_write_until_told_to_move);
  RUN_TEST(test_smooth_hits_target_and_midpoint);
  RUN_TEST(test_smooth_eases_in);
  RUN_TEST(test_linear_is_constant_speed);
  RUN_TEST(test_all_joints_move_together);
  RUN_TEST(test_retarget_restarts_from_current_position);
  RUN_TEST(test_streaming_tracks_without_overshoot);
  RUN_TEST(test_zero_duration_jumps);
  RUN_TEST(test_writes_only_on_change);
  RUN_TEST(test_channel_mapping_and_capacity);
  RUN_TEST(test_parse_angles);
  return UNITY_END();
}
