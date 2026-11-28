#pragma once
// Tiny stand-in for the Unity test framework so the host tests run without
// PlatformIO: any C++17 compiler is enough. Only the macros the tests use.
#include <stdio.h>
#include <math.h>
#include <string.h>

struct UnityFail { const char *msg; int line; };
static int unity_run = 0, unity_failed = 0;

void setUp();
void tearDown();

#define UNITY_FAIL_(m) throw UnityFail{m, __LINE__}
#define TEST_ASSERT_TRUE(c) do { if (!(c)) UNITY_FAIL_("expected true: " #c); } while (0)
#define TEST_ASSERT_FALSE(c) do { if (c) UNITY_FAIL_("expected false: " #c); } while (0)
#define TEST_ASSERT_EQUAL(e, a) do { if ((long long)(e) != (long long)(a)) UNITY_FAIL_("not equal: " #e " vs " #a); } while (0)
#define TEST_ASSERT_EQUAL_UINT8(e, a) TEST_ASSERT_EQUAL(e, a)
#define TEST_ASSERT_EQUAL_UINT16(e, a) TEST_ASSERT_EQUAL(e, a)
#define TEST_ASSERT_EQUAL_FLOAT(e, a) do { if (fabsf((float)(e) - (float)(a)) > 1e-4f * fmaxf(1.0f, fabsf((float)(e)))) UNITY_FAIL_("float differs: " #e " vs " #a); } while (0)
#define TEST_ASSERT_EQUAL_UINT8_ARRAY(e, a, n) do { if (memcmp((e), (a), (n)) != 0) UNITY_FAIL_("byte arrays differ: " #e " vs " #a); } while (0)

#define UNITY_BEGIN() (unity_run = 0, unity_failed = 0)
#define RUN_TEST(fn) do { \
    unity_run++; setUp(); \
    try { fn(); printf("PASS  %s\n", #fn); } \
    catch (const UnityFail &f) { unity_failed++; printf("FAIL  %s  (line %d: %s)\n", #fn, f.line, f.msg); } \
    tearDown(); } while (0)
#define UNITY_END() (printf("\n%d tests, %d failed\n", unity_run, unity_failed), unity_failed ? 1 : 0)
