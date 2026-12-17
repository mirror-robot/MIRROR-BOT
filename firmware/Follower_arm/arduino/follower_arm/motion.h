// motion.h - all the motion logic for the Follower arm (current version: v1).
// No Arduino code in here, so it can also be tested on a PC.
// The only two hardware things it needs are declared at the bottom
// (hwWriteTicks, hwDelay). The .ino provides the real ones.

#pragma once
#include <stddef.h>
#include "wire_frame.h"            // message decoding (17-byte frame)

// ---------------- Constants (change these at the top) ----------------
const int NUM_JOINTS = 6;                 // base (0) ... gripper (5)
const int JOINT_CHANNEL[NUM_JOINTS] = {0, 1, 2, 3, 4, 5};  // PCA9685 channel per joint

const float PWM_FREQ_HZ  = 50.0;          // servo signal frequency
const float PULSE_MIN_US = 600.0;         // pulse width at 0 degrees
const float PULSE_MAX_US = 2400.0;        // pulse width at 180 degrees

const float HOME_ANGLE   = 90.0;          // rest position
const float WIGGLE_ANGLE = 130.0;         // small but visible move (+20 degrees)

const int STARTUP_DELAY_MS = 400;         // pause between servos at startup
const int MOVE_TIME_MS     = 600;         // how long each smooth move takes
const int HOLD_OUT_MS      = 300;         // wait at 110
const int HOLD_HOME_MS     = 500;         // wait at 90

const int UPDATE_RATE_HZ = 50;            // smoothMove steps per second
const int STEP_MS        = 1000 / UPDATE_RATE_HZ;   // 20 ms

// Per-joint calibration: degrees added to every angle on its way to the servo.
// The .ino may define JOINT_OFFSETS before including this file; default is none.
#ifndef JOINT_OFFSETS
#define JOINT_OFFSETS {0, 0, 0, 0, 0, 0}
#endif
const float JOINT_OFFSET[NUM_JOINTS] = JOINT_OFFSETS;

// Highest angle each servo may be sent (degrees at the servo). 180 is the nominal travel; a
// servo that really turns further can be given more here, or live with the typed "max" command.
// The .ino may define JOINT_SERVO_MAX before including this file.
#ifndef JOINT_SERVO_MAX
#define JOINT_SERVO_MAX {180, 180, 180, 180, 180, 180}
#endif
float SERVO_MAX[NUM_JOINTS] = JOINT_SERVO_MAX;

// Per-joint limits. Every angle is clamped to these. The limits follow the offset so the
// servo can use its whole travel: servo = angle + offset, so angle runs from -offset
// to SERVO_MAX - offset (with no offset and 180 that is the usual 0-180).
// TODO: narrow the GRIPPER (joint 5) range so it can't crush itself!
float LIMIT_MIN[NUM_JOINTS] = {-JOINT_OFFSET[0], -JOINT_OFFSET[1], -JOINT_OFFSET[2],
                               -JOINT_OFFSET[3], -JOINT_OFFSET[4], -JOINT_OFFSET[5]};
float LIMIT_MAX[NUM_JOINTS] = {SERVO_MAX[0] - JOINT_OFFSET[0], SERVO_MAX[1] - JOINT_OFFSET[1],
                               SERVO_MAX[2] - JOINT_OFFSET[2], SERVO_MAX[3] - JOINT_OFFSET[3],
                               SERVO_MAX[4] - JOINT_OFFSET[4], SERVO_MAX[5] - JOINT_OFFSET[5]};

// Change how far one servo may turn (degrees at the servo, 90..300).
void setServoMax(int joint, float servoMax) {
  if (joint < 0 || joint >= NUM_JOINTS) return;
  if (servoMax < 90) servoMax = 90;
  if (servoMax > 300) servoMax = 300;
  SERVO_MAX[joint] = servoMax;
  LIMIT_MAX[joint] = servoMax - JOINT_OFFSET[joint];
}

// ---------------- Hardware hooks (defined elsewhere) ----------------
void hwWriteTicks(int channel, int ticks);   // set one PCA9685 channel
void hwDelay(int ms);                        // wait

// ---------------- State ----------------
// Where each servo is right now (smoothMove starts from here).
float currentAngle[NUM_JOINTS] = {90, 90, 90, 90, 90, 90};

// ---------------- Small helper functions ----------------

// Keep an angle inside the joint's allowed range.
float clampAngle(int joint, float angle) {
  if (angle < LIMIT_MIN[joint]) return LIMIT_MIN[joint];
  if (angle > LIMIT_MAX[joint]) return LIMIT_MAX[joint];
  return angle;
}

// Convert an angle (0-180) to a PCA9685 tick count (0-4095).
int angleToTicks(float angle) {
  float us = PULSE_MIN_US + (angle / 180.0f) * (PULSE_MAX_US - PULSE_MIN_US);
  return (int)(us * 4096.0f * PWM_FREQ_HZ / 1000000.0f + 0.5f);
}

// Smoothstep easing: t goes 0..1, result goes 0..1 with soft start and end.
float smoothstep(float t) {
  return t * t * (3.0f - 2.0f * t);
}

// Send an angle to the servo immediately (no easing). Also remembers it.
void writeAngle(int joint, float angle) {
  if (joint < 0 || joint >= NUM_JOINTS) return;       // ignore bad joint numbers
  angle = clampAngle(joint, angle);
  float servoAngle = angle + JOINT_OFFSET[joint];     // calibration, then keep in servo range
  if (servoAngle < 0) servoAngle = 0;
  if (servoAngle > SERVO_MAX[joint]) servoAngle = SERVO_MAX[joint];
  hwWriteTicks(JOINT_CHANNEL[joint], angleToTicks(servoAngle));
  currentAngle[joint] = angle;
}

// THE reusable movement function (any number of joints at the same time).
// Moves joints[0..count-1] together, each from where it is now to its own
// targets[k], all taking durationMs. Ease-in/ease-out, 50 updates per second,
// every joint lands exactly on its target at the same moment.
void smoothMoveMulti(const int* joints, const float* targets, int count, int durationMs) {
  if (count > NUM_JOINTS) count = NUM_JOINTS;         // never overflow the arrays
  for (int k = 0; k < count; k++) {
    if (joints[k] < 0 || joints[k] >= NUM_JOINTS) return;   // bad joint: do nothing
  }

  float startAngle[NUM_JOINTS];
  float endAngle[NUM_JOINTS];
  for (int k = 0; k < count; k++) {
    startAngle[k] = currentAngle[joints[k]];
    endAngle[k]   = clampAngle(joints[k], targets[k]);
  }

  int steps = durationMs / STEP_MS;
  if (steps < 1) steps = 1;

  for (int i = 1; i <= steps; i++) {
    float eased = smoothstep((float)i / steps);       // same progress for all joints
    for (int k = 0; k < count; k++) {
      writeAngle(joints[k], startAngle[k] + (endAngle[k] - startAngle[k]) * eased);
    }
    hwDelay(STEP_MS);
  }
  for (int k = 0; k < count; k++) writeAngle(joints[k], endAngle[k]);  // land exactly
}

// One joint: same as before (v1). Just calls the multi-joint version.
void smoothMove(int joint, float targetAngle, int durationMs) {
  smoothMoveMulti(&joint, &targetAngle, 1, durationMs);
}

// Two joints at the same time.
void smoothMovePair(int jointA, float targetA, int jointB, float targetB, int durationMs) {
  int joints[2] = {jointA, jointB};
  float targets[2] = {targetA, targetB};
  smoothMoveMulti(joints, targets, 2, durationMs);
}

// Put every servo at 90 degrees, one at a time, so they don't all jump.
void gentleStartup() {
  for (int j = 0; j < NUM_JOINTS; j++) {
    writeAngle(j, HOME_ANGLE);
    hwDelay(STARTUP_DELAY_MS);
  }
}

// Wiggle one joint: out to 110, pause, back to 90, pause.
void wiggleJoint(int joint) {
  smoothMove(joint, WIGGLE_ANGLE, MOVE_TIME_MS);
  hwDelay(HOLD_OUT_MS);
  smoothMove(joint, HOME_ANGLE, MOVE_TIME_MS);
  hwDelay(HOLD_HOME_MS);
}

// Three joints at the same time.
void smoothMoveTriple(int jointA, float targetA, int jointB, float targetB,
                      int jointC, float targetC, int durationMs) {
  int joints[3] = {jointA, jointB, jointC};
  float targets[3] = {targetA, targetB, targetC};
  smoothMoveMulti(joints, targets, 3, durationMs);
}

// Wiggle a group of joints together: all out to 110, pause, all back to 90, pause.
void wiggleGroup(const int* joints, int count) {
  if (count > NUM_JOINTS) count = NUM_JOINTS;
  float out[NUM_JOINTS];
  float home[NUM_JOINTS];
  for (int k = 0; k < count; k++) {
    out[k] = WIGGLE_ANGLE;
    home[k] = HOME_ANGLE;
  }
  smoothMoveMulti(joints, out, count, MOVE_TIME_MS);
  hwDelay(HOLD_OUT_MS);
  smoothMoveMulti(joints, home, count, MOVE_TIME_MS);
  hwDelay(HOLD_HOME_MS);
}

// Wiggle two joints together.
void wigglePair(int jointA, int jointB) {
  int joints[2] = {jointA, jointB};
  wiggleGroup(joints, 2);
}

// Wiggle three joints together.
void wiggleTriple(int jointA, int jointB, int jointC) {
  int joints[3] = {jointA, jointB, jointC};
  wiggleGroup(joints, 3);
}

// ---------------- Messages (v4) ----------------
static_assert(NUM_JOINTS == wire::NUM_JOINTS, "joint count must match the message format");

const float FRAME_MIN_DEG = 0.0;          // any angle outside this range rejects the WHOLE message
const float FRAME_MAX_DEG = 180.0;
const int   MESSAGE_MOVE_MS = 800;        // how long to ease to a received pose (test only)

// Short readable name for a decode result (for Serial printing).
const char* statusName(wire::Status s) {
  switch (s) {
    case wire::Status::Ok:         return "OK";
    case wire::Status::BadLength:  return "REJECTED: bad length";
    case wire::Status::BadVersion: return "REJECTED: bad version";
    case wire::Status::BadFlags:   return "REJECTED: bad flags";
    case wire::Status::OutOfRange: return "REJECTED: angle out of range";
    case wire::Status::StaleSeq:   return "REJECTED: stale (old or repeated) seq";
  }
  return "REJECTED: unknown";
}

// What handleMessage did with a message.
enum class Action { None, Moved, Homed, Held };

// Short readable name for an action (for Serial printing).
const char* actionName(Action a) {
  switch (a) {
    case Action::Moved: return "moved to the angles";
    case Action::Homed: return "went home (90)";
    case Action::Held:  return "holding (ENABLE=0)";
    case Action::None:  return "nothing moved";
  }
  return "";
}

// Decode one message, then act on its flags:
//   HOME   -> move ALL joints to HOME_ANGLE
//   ENABLE -> move ALL joints to the message angles
//   neither-> hold: stay where we are
// If the message is invalid nothing moves. Returns the decode result.
// `action` (optional) reports what was done.
wire::Status handleMessage(const uint8_t* buf, size_t len, wire::State& state,
                           Action* action = nullptr) {
  if (action) *action = Action::None;

  wire::Frame frame;
  wire::Status status = wire::decode(buf, len, FRAME_MIN_DEG, FRAME_MAX_DEG, state, frame);
  if (status != wire::Status::Ok) return status;

  int joints[NUM_JOINTS];
  float targets[NUM_JOINTS];
  for (int j = 0; j < NUM_JOINTS; j++) {
    joints[j] = j;
    targets[j] = (frame.flags & wire::FLAG_HOME) ? HOME_ANGLE : frame.angles[j];
  }

  if (frame.flags & wire::FLAG_HOME) {
    smoothMoveMulti(joints, targets, NUM_JOINTS, MESSAGE_MOVE_MS);
    if (action) *action = Action::Homed;
  } else if (frame.flags & wire::FLAG_ENABLE) {
    smoothMoveMulti(joints, targets, NUM_JOINTS, MESSAGE_MOVE_MS);
    if (action) *action = Action::Moved;
  } else {
    if (action) *action = Action::Held;
  }
  return status;
}

// ---------------- Live stream (v5) ----------------
// For live messages we do NOT use the blocking smoothMove: each new frame only
// sets a TARGET, and streamStep() (called every STREAM_STEP_MS) walks the servos
// toward the target at a limited speed. Newest frame wins; nothing blocks.

const int   STREAM_STEP_MS        = 10;     // how often streamStep() runs
const float STREAM_MAX_SPEED_DPS  = 300.0;  // speed limit in degrees/second (safety, tune it)
const int   FRAME_TIMEOUT_MS      = 200;    // no valid frame for this long -> hold position

// Where each joint is heading.
float streamTarget[NUM_JOINTS] = {90, 90, 90, 90, 90, 90};

// Stop: make the target equal to where the servos are now.
void streamHold() {
  for (int j = 0; j < NUM_JOINTS; j++) streamTarget[j] = currentAngle[j];
}

// Move every joint one small step toward its target (limited by the speed limit).
void streamStep(int dtMs) {
  float maxStep = STREAM_MAX_SPEED_DPS * dtMs / 1000.0f;
  for (int j = 0; j < NUM_JOINTS; j++) {
    float diff = streamTarget[j] - currentAngle[j];
    if (diff == 0.0f) continue;                                // already there: no write
    if (diff > maxStep)       writeAngle(j, currentAngle[j] + maxStep);
    else if (diff < -maxStep) writeAngle(j, currentAngle[j] - maxStep);
    else                      writeAngle(j, streamTarget[j]);  // close enough: land exactly
  }
}

// Decode one live message and update the targets (never blocks, never moves directly).
//   HOME flag   -> target = HOME_ANGLE
//   ENABLE flag -> target = the message angles
//   neither     -> hold where we are
// Invalid message: targets unchanged. `action` (optional) reports what happened.
wire::Status handleStreamMessage(const uint8_t* buf, size_t len, wire::State& state,
                                 Action* action = nullptr) {
  if (action) *action = Action::None;

  wire::Frame frame;
  wire::Status status = wire::decode(buf, len, FRAME_MIN_DEG, FRAME_MAX_DEG, state, frame);
  if (status != wire::Status::Ok) return status;

  if (frame.flags & wire::FLAG_HOME) {
    for (int j = 0; j < NUM_JOINTS; j++) streamTarget[j] = clampAngle(j, HOME_ANGLE);
    if (action) *action = Action::Homed;
  } else if (frame.flags & wire::FLAG_ENABLE) {
    for (int j = 0; j < NUM_JOINTS; j++) streamTarget[j] = clampAngle(j, frame.angles[j]);
    if (action) *action = Action::Moved;
  } else {
    streamHold();
    if (action) *action = Action::Held;
  }
  return status;
}
