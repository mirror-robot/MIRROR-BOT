// Host-side unit tests for wire_frame.h. Run: pio test -e native
#include <unity.h>
#include <string.h>
#include "wire_frame.h"

using wire::Status;

static const float kMin = 0.0f, kMax = 180.0f;
static const uint16_t kMid[6] = {9000, 4550, 12000, 9000, 0, 18000};

static Status dec(const uint8_t *b, size_t n, wire::State &st, wire::Frame &f) {
  return wire::decode(b, n, kMin, kMax, st, f);
}

void setUp() {}
void tearDown() {}

void test_frame_is_17_bytes() { TEST_ASSERT_EQUAL(17, wire::FRAME_BYTES); }

void test_known_bytes_layout() {
  // version 1, seq 0x0102, time 0x0304, joint0 = 9000 = 0x2328, rest 0
  uint16_t c[6] = {9000, 0, 0, 0, 0, 0};
  uint8_t b[17];
  wire::encode(0x0102, 0x0304, c, b);
  const uint8_t want[17] = {1, 0x02, 0x01, 0x04, 0x03, 0x28, 0x23};
  TEST_ASSERT_EQUAL_UINT8_ARRAY(want, b, 17);  // little-endian, rest zero
}

void test_roundtrip() {
  uint8_t b[17];
  wire::encode(42, 777, kMid, b);
  wire::State st;
  wire::Frame f;
  TEST_ASSERT_EQUAL(Status::Ok, dec(b, 17, st, f));
  TEST_ASSERT_EQUAL_UINT16(42, f.seq);
  TEST_ASSERT_EQUAL_UINT16(777, f.leaderTime);
  TEST_ASSERT_EQUAL_FLOAT(90.0f, f.angles[0]);
  TEST_ASSERT_EQUAL_FLOAT(45.5f, f.angles[1]);
  TEST_ASSERT_EQUAL_FLOAT(0.0f, f.angles[4]);
  TEST_ASSERT_EQUAL_FLOAT(180.0f, f.angles[5]);
}

void test_rejects_wrong_length() {
  uint8_t b[18] = {};
  wire::encode(1, 0, kMid, b);
  wire::State st;
  wire::Frame f;
  TEST_ASSERT_EQUAL(Status::BadLength, dec(b, 16, st, f));
  TEST_ASSERT_EQUAL(Status::BadLength, dec(b, 18, st, f));
  TEST_ASSERT_EQUAL(Status::BadLength, dec(b, 0, st, f));
  TEST_ASSERT_EQUAL(Status::BadLength, dec(nullptr, 17, st, f));
}

void test_rejects_wrong_version() {
  uint8_t b[17];
  wire::encode(1, 0, kMid, b);
  b[0] = 2;
  wire::State st;
  wire::Frame f;
  TEST_ASSERT_EQUAL(Status::BadVersion, dec(b, 17, st, f));
}

void test_rejects_out_of_range_and_drops_whole_frame() {
  uint16_t c[6] = {9000, 9000, 18001, 9000, 9000, 9000};  // joint 2 is 180.01 deg
  uint8_t b[17];
  wire::encode(5, 0, c, b);
  wire::State st;
  wire::Frame f;
  TEST_ASSERT_EQUAL(Status::OutOfRange, dec(b, 17, st, f));
  TEST_ASSERT_FALSE(st.haveSeq);  // rejected frame must not advance seq
}

void test_stale_and_duplicate_seq_rejected() {
  uint8_t b[17];
  wire::State st;
  wire::Frame f;
  wire::encode(10, 0, kMid, b);
  TEST_ASSERT_EQUAL(Status::Ok, dec(b, 17, st, f));
  TEST_ASSERT_EQUAL(Status::StaleSeq, dec(b, 17, st, f));  // duplicate
  wire::encode(9, 0, kMid, b);
  TEST_ASSERT_EQUAL(Status::StaleSeq, dec(b, 17, st, f));  // older
  wire::encode(11, 0, kMid, b);
  TEST_ASSERT_EQUAL(Status::Ok, dec(b, 17, st, f));
}

void test_seq_wraps_around() {
  TEST_ASSERT_TRUE(wire::seqNewer(0, 65535));
  TEST_ASSERT_TRUE(wire::seqNewer(5, 65530));
  TEST_ASSERT_FALSE(wire::seqNewer(65530, 5));
  TEST_ASSERT_FALSE(wire::seqNewer(7, 7));
  uint8_t b[17];
  wire::State st;
  wire::Frame f;
  wire::encode(65535, 0, kMid, b);
  TEST_ASSERT_EQUAL(Status::Ok, dec(b, 17, st, f));
  wire::encode(0, 0, kMid, b);
  TEST_ASSERT_EQUAL(Status::Ok, dec(b, 17, st, f));  // wrapped, still newer
}

void test_first_frame_accepted_with_any_seq() {
  uint8_t b[17];
  wire::State st;
  wire::Frame f;
  wire::encode(40000, 0, kMid, b);  // e.g. follower rebooted mid-stream
  TEST_ASSERT_EQUAL(Status::Ok, dec(b, 17, st, f));
}

void test_watchdog() {
  TEST_ASSERT_FALSE(wire::frameExpired(1200, 1000, 200));
  TEST_ASSERT_TRUE(wire::frameExpired(1201, 1000, 200));
  TEST_ASSERT_FALSE(wire::frameExpired(5, 0xFFFFFFF0u, 200));  // millis() wrap
}

int main() {
  UNITY_BEGIN();
  RUN_TEST(test_frame_is_17_bytes);
  RUN_TEST(test_known_bytes_layout);
  RUN_TEST(test_roundtrip);
  RUN_TEST(test_rejects_wrong_length);
  RUN_TEST(test_rejects_wrong_version);
  RUN_TEST(test_rejects_out_of_range_and_drops_whole_frame);
  RUN_TEST(test_stale_and_duplicate_seq_rejected);
  RUN_TEST(test_seq_wraps_around);
  RUN_TEST(test_first_frame_accepted_with_any_seq);
  RUN_TEST(test_watchdog);
  return UNITY_END();
}
