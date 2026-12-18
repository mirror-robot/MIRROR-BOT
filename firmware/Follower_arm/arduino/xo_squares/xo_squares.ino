// xo_squares: taught poses (microsecond pulses) for HOME and the 9 tic-tac-toe squares, plus gripping.
// Serial 115200, one command per line:  h home | 1..9 squares 11..33 | t tour | p <sq> [piece] pick up and place
// | o / c gripper | g <us> | gopen / gclose | j/a/n <ch> <v> move a joint | teach ... | list | clear | help.
// The arm answers ">>> SQUARE nn reached." / ">>> HOME reached." / ">>> PLACED nn" when a move is done;
// laptop/xo_game.py waits for those lines. A separate tool sketch, not a follower_arm version.
#include <Wire.h>
#include <Preferences.h>
#include <Adafruit_PWMServoDriver.h>

Adafruit_PWMServoDriver pwm(0x40);

#define CH_BASE       0
#define CH_SHOULDER   1
#define CH_ELBOW      2
#define CH_WRIST_P    3
#define CH_WRIST_R    4
#define CH_GRIPPER    5
#define NUM_CHANNELS  6

// --- PULSE <-> ANGLE MAPPING ---
#define SERVOMIN  102
#define SERVOMAX  512

const char* CHANNEL_NAMES[NUM_CHANNELS] = {
  "BASE", "SHOULDER", "ELBOW", "WRIST_PITCH", "WRIST_ROLL", "GRIPPER"
};

// --- HOME POSE (parked here at boot, on "h", and after a finished game) ---
const int HOME_PULSES_US[NUM_CHANNELS] = {
  1758,   // BASE
  2451,   // SHOULDER
  2780,   // ELBOW
  2780,   // WRIST_PITCH
  1358,   // WRIST_ROLL
  1407    // GRIPPER
};
// --- INTERMEDIATE POSE: between the pick-up and the square, and where the arm waits after
//     placing a piece (instead of going all the way home) ---
const int MID_PULSES_US[NUM_CHANNELS] = {
  1732,   // BASE
  1202,   // SHOULDER
  1360,   // ELBOW
  812,    // WRIST_PITCH
  1317,   // WRIST_ROLL
  983     // GRIPPER
};

// --- SQUARE 11 ---
const int SQ11_PULSES_US[NUM_CHANNELS] = {
  1948,   // BASE
   871,   // SHOULDER
  1680,   // ELBOW
  1000,   // WRIST_PITCH
  1358,   // WRIST_ROLL
  1117    // GRIPPER
};

// --- SQUARE 12 ---
const int SQ12_PULSES_US[NUM_CHANNELS] = {
  1748,   // BASE
   971,   // SHOULDER
  1800,   // ELBOW
  1130,   // WRIST_PITCH
  1358,   // WRIST_ROLL
  1667    // GRIPPER
};

// --- SQUARE 13 ---
const int SQ13_PULSES_US[NUM_CHANNELS] = {
  1548,   // BASE
  1071,   // SHOULDER
  1880,   // ELBOW
  1180,   // WRIST_PITCH
  1358,   // WRIST_ROLL
   967    // GRIPPER
};

// --- SQUARE 21 ---
const int SQ21_PULSES_US[NUM_CHANNELS] = {
  1848,   // BASE
   721,   // SHOULDER
  1330,   // ELBOW
  2780,   // WRIST_PITCH
  1358,   // WRIST_ROLL
  1667    // GRIPPER
};

// --- SQUARE 22 (pulses computed from your angles) ---
// angles: 96.55, 25.64, 95.09, 179.99, 65.02, 90.00
const int SQ22_PULSES_US[NUM_CHANNELS] = {
  1748,   // BASE        (from 96.55°)
   871,   // SHOULDER    (from 25.64°)
  1730,   // ELBOW       (from 95.09°)
  2780,   // WRIST_PITCH (from 179.99°)
  1358,   // WRIST_ROLL  (from 65.02°)
  1667    // GRIPPER     (from 90.00°)
};

// --- SQUARE 23 ---
const int SQ23_PULSES_US[NUM_CHANNELS] = {
  1598,   // BASE
   871,   // SHOULDER
  1730,   // ELBOW
  2780,   // WRIST_PITCH
  1358,   // WRIST_ROLL
  1667    // GRIPPER
};

// --- SQUARE 31 ---
const int SQ31_PULSES_US[NUM_CHANNELS] = {
  1898,   // BASE
   671,   // SHOULDER
  1380,   // ELBOW
  2780,   // WRIST_PITCH
  1358,   // WRIST_ROLL
  1667    // GRIPPER
};

// --- SQUARE 32 ---
const int SQ32_PULSES_US[NUM_CHANNELS] = {
  1748,   // BASE
   671,   // SHOULDER
  1380,   // ELBOW
  2780,   // WRIST_PITCH
  1358,   // WRIST_ROLL
  1667    // GRIPPER
};

// --- SQUARE 33 ---
const int SQ33_PULSES_US[NUM_CHANNELS] = {
  1598,   // BASE
   671,   // SHOULDER
  1380,   // ELBOW
  2780,   // WRIST_PITCH
  1358,   // WRIST_ROLL
  1667    // GRIPPER
};


// BEGIN GENERATED POSES  (written by laptop/xo_calibrate.py, "Write to firmware")
// Hardcoded pick-up / lift / gripper / square poses. Used when the ESP32 flash holds nothing taught.
const bool HARDCODED_PICK_OK = true;
const int  PICK_PULSES_US[NUM_CHANNELS] = {2272, 822, 1640, 852, 1317, 1083};
const bool HARDCODED_LIFT_OK = false;
const int  LIFT_DELTA_US[NUM_CHANNELS]  = {0, 0, 0, 0, 0, 0};
const int  GRIP_OPEN_US   = 1107;
const int  GRIP_CLOSED_US = 1359;
const bool GEN_SQ_OK[9] = {true, true, true, true, true, true, true, true, true};
const int  GEN_SQ[9][NUM_CHANNELS] = {
  {1912, 882, 1620, 852, 1297, 1107},
  {1732, 882, 1620, 852, 1297, 1107},
  {1472, 882, 1620, 852, 1297, 1107},
  {1852, 942, 1720, 1132, 1277, 1107},
  {1732, 842, 1600, 1052, 1277, 1107},
  {1512, 942, 1720, 1132, 1277, 1107},
  {1852, 662, 1240, 1052, 1277, 1107},
  {1712, 722, 1340, 1052, 1277, 1107},
  {1572, 722, 1340, 1052, 1277, 1107}
};
// END GENERATED POSES

// --- FAST MOTION ---
const int MOVE_DELAY_MS = 15;
const int US_PER_STEP   = 30;
const int PULSE_MIN_US  = 500;     // typed pulses are limited to this range
const int PULSE_MAX_US  = 2900;

// --- CURRENT POSITION ---
int curPulse[NUM_CHANNELS] = {1500, 1500, 1500, 1500, 1500, 1500};
const int PICK_STEP_US = 18;       // a bit slower than US_PER_STEP around the piece (smaller = slower)
const int PLACE_STEP_US = 10;      // slow while carrying the piece to a square and putting it down
int stepUs = US_PER_STEP;          // the step size rampTo() uses right now

// --- SERVO BOARD ON THE I2C BUS? ---
bool pcaOk = false;
bool pcaAt(int sda, int scl) {
  Wire.end();
  Wire.begin(sda, scl);
  Wire.beginTransmission(0x40);
  return Wire.endTransmission() == 0;
}

// --- TAUGHT DATA (kept in the ESP32's flash, survives power off) ---
Preferences prefs;
const int* COMPILED[9] = {SQ11_PULSES_US, SQ12_PULSES_US, SQ13_PULSES_US,
                          SQ21_PULSES_US, SQ22_PULSES_US, SQ23_PULSES_US,
                          SQ31_PULSES_US, SQ32_PULSES_US, SQ33_PULSES_US};
const char* SQ_NAMES[9] = {"11", "12", "13", "21", "22", "23", "31", "32", "33"};
int  sqPose[9][NUM_CHANNELS];        // the 9 squares: the poses above, replaced by "teach n"
bool sqTaught[9];                    // true when a square came from flash
int  pickPose[5][NUM_CHANNELS];      // gripper around a piece, low enough to grip it
int  pickCount = 0;
int  liftDelta[NUM_CHANNELS];        // "above" = pose + this on channels 1-3, taught with "teach lift"
bool hasLift = false;
int  gripOpen   = 1667;              // gripper pulse: open (also the HOME value)
int  gripClosed = 1667;
int  pickOpen   = -1;                // gripper pulse while approaching the piece (-1 = same as gripOpen), "pgrip <deg>"              // gripper pulse: holding a piece
int  lastTaught[NUM_CHANNELS];
bool haveLast = false;

// --- Helpers ---
float usToAngle(int us) {
  float ticks = us / 5.43;
  float a = (ticks - SERVOMIN) * 180.0f / (float)(SERVOMAX - SERVOMIN);
  return constrain(a, 0.0f, 180.0f);
}

int angleToUs(float angle) {
  angle = constrain(angle, 0.0f, 180.0f);
  int ticks = map((int)round(angle), 0, 180, SERVOMIN, SERVOMAX);
  return (int)round(ticks * 5.43);
}

void printPose(const char* label, const int* pose) {
  Serial.print(label);
  Serial.print(": ");
  for (int i = 0; i < NUM_CHANNELS; i++) {
    Serial.print(CHANNEL_NAMES[i]);
    Serial.print("=");
    Serial.print(pose[i]);
    Serial.print("us(");
    Serial.print(usToAngle(pose[i]), 1);
    Serial.print("deg)");
    if (i < NUM_CHANNELS - 1) Serial.print("  ");
  }
  Serial.println();
}

void rampTo(const int* targets) {
  int maxDelta = 0;
  int startPulse[NUM_CHANNELS];
  for (int i = 0; i < NUM_CHANNELS; i++) {
    startPulse[i] = curPulse[i];
    int d = abs(targets[i] - startPulse[i]);
    if (d > maxDelta) maxDelta = d;
  }

  int steps = max(1, maxDelta / stepUs);

  for (int s = 0; s <= steps; s++) {
    float t = (float)s / (float)steps;
    for (int i = 0; i < NUM_CHANNELS; i++) {
      int p = startPulse[i] + (int)round((targets[i] - startPulse[i]) * t);
      pwm.writeMicroseconds(i, p);
    }
    delay(MOVE_DELAY_MS);
  }

  for (int i = 0; i < NUM_CHANNELS; i++) curPulse[i] = targets[i];
}

// Read a PCA9685 register straight off the I2C bus (for the "i2c" diagnostic).
int pcaRead(uint8_t reg) {
  Wire.beginTransmission(0x40);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return -1;
  if (Wire.requestFrom(0x40, 1) != 1) return -1;
  return Wire.read();
}

// "i2c": what the servo board really holds. MODE1 bit4 (0x10) = sleeping (no output).
void i2cReport() {
  Serial.print(">>> I2C MODE1=0x"); Serial.print(pcaRead(0x00), HEX);
  Serial.print(" PRESCALE="); Serial.print(pcaRead(0xFE));
  Serial.println("  (50 Hz needs PRESCALE about 121, MODE1 bit 0x10 must be clear)");
  for (int ch = 0; ch < NUM_CHANNELS; ch++) {
    int base = 0x06 + 4 * ch;
    int on  = pcaRead(base)     | (pcaRead(base + 1) << 8);
    int off = pcaRead(base + 2) | (pcaRead(base + 3) << 8);
    Serial.print(">>> ch"); Serial.print(ch);
    Serial.print(" ON="); Serial.print(on);
    Serial.print(" OFF="); Serial.print(off);
    Serial.print("  = "); Serial.print((long)off * 20000L / 4096L);
    Serial.print("us (wanted "); Serial.print(curPulse[ch]); Serial.println("us)");
  }
}

bool needBoard() {
  if (pcaOk) return true;
  Serial.println(">>> ERROR servo board not found (I2C wiring)");
  return false;
}

// Move to a pose, with the gripper set to `grip`.
void moveToPose(const int* pose, int grip) {
  int t[NUM_CHANNELS];
  for (int i = 0; i < NUM_CHANNELS; i++) t[i] = pose[i];
  t[CH_GRIPPER] = grip;
  rampTo(t);
}

// Same as moveToPose, but slowly (for going to and away from the piece).
void moveToPoseSlow(const int* pose, int grip) {
  stepUs = PICK_STEP_US;
  moveToPose(pose, grip);
  stepUs = US_PER_STEP;
}

// Slow move for placing (and taking a piece back off a square).
void moveToPosePlace(const int* pose, int grip) {
  stepUs = PLACE_STEP_US;
  moveToPose(pose, grip);
  stepUs = US_PER_STEP;
}

// Move only the gripper.
void setGrip(int us) {
  int t[NUM_CHANNELS];
  for (int i = 0; i < NUM_CHANNELS; i++) t[i] = curPulse[i];
  t[CH_GRIPPER] = us;
  rampTo(t);
}

// The pose a little above `pose` (the taught lift on shoulder, elbow, wrist pitch).
void abovePose(const int* pose, int* out) {
  for (int i = 0; i < NUM_CHANNELS; i++) {
    out[i] = pose[i] + ((i >= CH_SHOULDER && i <= CH_WRIST_P) ? liftDelta[i] : 0);
  }
}

void snapTo90() {
  Serial.println(">>> Snapping to 90 deg on all channels...");
  int p90 = angleToUs(90.0);
  for (int i = 0; i < NUM_CHANNELS; i++) {
    curPulse[i] = p90;
    pwm.writeMicroseconds(i, p90);
    delay(40);
  }
  delay(500);
}

void go_home() {
  Serial.println(">>> go_home()");
  if (!needBoard()) return;
  printPose("    target", HOME_PULSES_US);
  moveToPose(HOME_PULSES_US, gripOpen);
  Serial.println(">>> HOME reached.");
}

// Victory dance from HOME: sway the base, twist the wrist and flap the gripper. Only base,
// wrist roll and gripper move, so the arm stays folded and clear of the board.
void dance() {
  if (!needBoard()) return;
  Serial.println(">>> dance()");
  moveToPose(HOME_PULSES_US, gripOpen);
  for (int rep = 0; rep < 3; rep++) {
    for (int side = -1; side <= 1; side += 2) {
      int t[NUM_CHANNELS];
      for (int i = 0; i < NUM_CHANNELS; i++) t[i] = HOME_PULSES_US[i];
      t[CH_BASE]    = HOME_PULSES_US[CH_BASE] + side * 300;
      t[CH_WRIST_R] = HOME_PULSES_US[CH_WRIST_R] - side * 400;
      t[CH_GRIPPER] = (side < 0) ? gripOpen : gripClosed;
      rampTo(t);
    }
  }
  moveToPose(HOME_PULSES_US, gripOpen);
  Serial.println(">>> DANCE done");
}

void go_square(int idx) {
  Serial.print(">>> go_square ");
  Serial.println(SQ_NAMES[idx]);
  if (!needBoard()) return;
  printPose("    target", sqPose[idx]);
  moveToPose(sqPose[idx], curPulse[CH_GRIPPER]);
  Serial.print(">>> SQUARE ");
  Serial.print(SQ_NAMES[idx]);
  Serial.println(" reached.");
}

void do_tour() {
  Serial.println();
  Serial.println("========== FULL TOUR (all 9 squares) ==========");
  for (int i = 0; i < 9; i++) {
    go_square(i);
    delay(800);
    go_home();
    delay(400);
  }
  Serial.println("========== TOUR COMPLETE ==========");
  printPose("Now at", curPulse);
}

// --- Saving what you teach ---
void saveInts(const char* key, const int* v, int n) { prefs.putBytes(key, v, n * sizeof(int)); }
bool loadInts(const char* key, int* v, int n) {
  if (prefs.getBytesLength(key) != (size_t)(n * sizeof(int))) return false;
  prefs.getBytes(key, v, n * sizeof(int));
  return true;
}

void loadTeach() {
  for (int i = 0; i < 9; i++) {
    char k[8];
    sprintf(k, "sq%d", i);
    sqTaught[i] = loadInts(k, sqPose[i], NUM_CHANNELS);
    if (!sqTaught[i]) for (int j = 0; j < NUM_CHANNELS; j++) sqPose[i][j] = GEN_SQ_OK[i] ? GEN_SQ[i][j] : COMPILED[i][j];
  }
  pickCount = prefs.getInt("pkn", 0);
  for (int i = 0; i < pickCount && i < 5; i++) {
    char k[8];
    sprintf(k, "pk%d", i);
    if (!loadInts(k, pickPose[i], NUM_CHANNELS)) { pickCount = i; break; }
  }
  if (pickCount == 0 && HARDCODED_PICK_OK) {          // one fixed pick-up spot, compiled in
    for (int j = 0; j < NUM_CHANNELS; j++) pickPose[0][j] = PICK_PULSES_US[j];
    pickCount = 1;
  }
  hasLift = loadInts("lift", liftDelta, NUM_CHANNELS);
  if (!hasLift) {
    for (int j = 0; j < NUM_CHANNELS; j++) liftDelta[j] = HARDCODED_LIFT_OK ? LIFT_DELTA_US[j] : 0;
    hasLift = HARDCODED_LIFT_OK;
  }
  gripOpen   = prefs.getInt("gopen", GRIP_OPEN_US);
  gripClosed = prefs.getInt("gclose", GRIP_CLOSED_US);
  pickOpen   = prefs.getInt("popen", -1);
}

void printTaught() {
  Serial.print(">>> squares from flash:");
  int n = 0;
  for (int i = 0; i < 9; i++) if (sqTaught[i]) { Serial.print(" "); Serial.print(SQ_NAMES[i]); n++; }
  if (!n) Serial.print(" none (using the poses compiled into the sketch)");
  Serial.println();
  Serial.print(">>> piece positions taught: "); Serial.println(pickCount);
  Serial.print(">>> lift taught: "); Serial.println(hasLift ? "yes" : "no (the arm goes via HOME instead)");
  Serial.print(">>> gripper open="); Serial.print(gripOpen);
  Serial.print("us (");  Serial.print(usToAngle(gripOpen), 1);
  Serial.print("deg)  closed="); Serial.print(gripClosed);
  Serial.print("us ("); Serial.print(usToAngle(gripClosed), 1);
  Serial.println("deg)");
  Serial.print(">>> pick-up opening: ");
  if (pickOpen > 0) { Serial.print(pickOpen); Serial.print("us ("); Serial.print(usToAngle(pickOpen), 1); Serial.println("deg)"); }
  else Serial.println("same as open");
  if (gripOpen == gripClosed) Serial.println(">>> NOTE open and closed are the same: teach them with  g <us>  then  gopen / gclose");
}

// --- The whole move: fetch a piece, put it in a square ---
int pickGrip() { return pickOpen > 0 ? pickOpen : gripOpen; }

bool playSquare(int sq, int piece) {
  if (!needBoard()) return false;
  if (pickCount == 0) {
    Serial.println(">>> ERROR no piece position taught yet: move the gripper around a piece, then  teach pick 1");
    return false;
  }
  const int* pick = pickPose[min(piece, pickCount - 1)];
  const int* sqp = sqPose[sq];
  int up[NUM_CHANNELS];
  Serial.print(">>> play: piece "); Serial.print(min(piece, pickCount - 1) + 1);
  Serial.print(" -> square "); Serial.println(SQ_NAMES[sq]);

  setGrip(pickGrip());
  if (hasLift) { abovePose(pick, up); moveToPoseSlow(up, pickGrip()); }
  else         { moveToPose(MID_PULSES_US, pickGrip()); }
  moveToPoseSlow(pick, pickGrip());   delay(100);
  setGrip(gripClosed);          delay(300);                       // grip the piece
  if (hasLift) { abovePose(pick, up); moveToPoseSlow(up, gripClosed); }
  else         { moveToPose(MID_PULSES_US, gripClosed); }
  if (hasLift) { abovePose(sqp, up);  moveToPosePlace(up, gripClosed); }
  moveToPosePlace(sqp, gripClosed);  delay(100);
  setGrip(gripOpen);            delay(250);                       // let go
  if (hasLift) { abovePose(sqp, up);  moveToPosePlace(up, gripOpen); }
  moveToPose(MID_PULSES_US, gripOpen);
  Serial.print(">>> PLACED "); Serial.println(SQ_NAMES[sq]);
  return true;
}

// "pt": test the pick-up alone: grip the piece at the taught spot, lift it, put it back, go home.
void pickTest() {
  if (!needBoard()) return;
  if (pickCount == 0) { Serial.println(">>> ERROR no piece position taught yet"); return; }
  const int* pick = pickPose[0];
  int up[NUM_CHANNELS];
  setGrip(pickGrip());
  if (hasLift) { abovePose(pick, up); moveToPoseSlow(up, pickGrip()); }
  else         { moveToPose(MID_PULSES_US, pickGrip()); }
  moveToPoseSlow(pick, pickGrip());   delay(100);
  setGrip(gripClosed);          delay(300);                       // grip the piece
  if (hasLift) { abovePose(pick, up); moveToPoseSlow(up, gripClosed); }
  else         { moveToPose(MID_PULSES_US, gripClosed); }
  moveToPoseSlow(pick, gripClosed); delay(100);                       // put it back
  setGrip(gripOpen);            delay(250);
  moveToPose(MID_PULSES_US, gripOpen);
  Serial.println(">>> PICKTEST done.");
}

// "r <sq>": take the piece off a square and put it back at the pick-up spot, then go home.
bool returnSquare(int sq) {
  if (!needBoard()) return false;
  if (pickCount == 0) { Serial.println(">>> ERROR no piece position taught yet"); return false; }
  const int* sqp = sqPose[sq];
  const int* pick = pickPose[0];
  int up[NUM_CHANNELS];
  setGrip(gripOpen);
  if (hasLift) { abovePose(sqp, up); moveToPosePlace(up, gripOpen); }
  else         { moveToPose(MID_PULSES_US, gripOpen); }
  moveToPosePlace(sqp, gripOpen); delay(100);
  setGrip(gripClosed);            delay(300);                      // grip the piece on the square
  if (hasLift) { abovePose(sqp, up); moveToPosePlace(up, gripClosed); }
  else         { moveToPose(MID_PULSES_US, gripClosed); }
  if (hasLift) { abovePose(pick, up); moveToPose(up, gripClosed); }
  moveToPoseSlow(pick, gripClosed); delay(100);                    // back to where the pieces are taken from
  setGrip(pickGrip());            delay(250);                      // let go
  if (hasLift) { abovePose(pick, up); moveToPoseSlow(up, pickGrip()); }
  moveToPose(MID_PULSES_US, gripOpen);
  Serial.print(">>> RETURNED "); Serial.println(SQ_NAMES[sq]);
  return true;
}

void printHelp() {
  Serial.println("Moves:   h home | 1-9 square 11..33 | t tour | p <sq 1-9> [piece 1-5] pick up + place");
  Serial.println("Gripper: o open | c close | g <us> set | gopen / gclose remember the current gripper pulse");
  Serial.println("Move one joint: j <ch 0-5> <us> | a <ch> <deg> | n <ch> <+-us> nudge | show");
  Serial.println("Teach:   teach <1-9> square | teach pick <1-5> piece | teach lift | list | clear");
  Serial.println("Channels: 0 base 1 shoulder 2 elbow 3 wrist-pitch 4 wrist-roll 5 gripper");
}

// --- One typed line ---
void handle(char* s) {
  while (*s == ' ') s++;
  int len = strlen(s);
  while (len > 0 && s[len - 1] == ' ') s[--len] = 0;
  if (!len) return;
  char* tok[8];
  int nt = 0;
  for (char* p = strtok(s, " \t"); p && nt < 8; p = strtok(NULL, " \t")) tok[nt++] = p;
  for (char* q = tok[0]; *q; q++) *q = tolower(*q);
  const char* c = tok[0];

  if (!strcmp(c, "h")) { go_home(); printPose("Now at", curPulse); }
  else if (strlen(c) == 1 && c[0] >= '1' && c[0] <= '9') { go_square(c[0] - '1'); printPose("Now at", curPulse); }
  else if (!strcmp(c, "t")) { do_tour(); }
  else if (!strcmp(c, "dance")) { dance(); printPose("Now at", curPulse); }
  else if (!strcmp(c, "o")) { if (needBoard()) { setGrip(gripOpen); Serial.println(">>> GRIPPER open reached."); } }
  else if (!strcmp(c, "c")) { if (needBoard()) { setGrip(gripClosed); Serial.println(">>> GRIPPER closed reached."); } }
  else if (!strcmp(c, "g") && nt >= 2) {
    int us = constrain(atoi(tok[1]), PULSE_MIN_US, PULSE_MAX_US);
    if (needBoard()) { setGrip(us); Serial.print(">>> gripper "); Serial.print(us); Serial.print("us = "); Serial.print(usToAngle(us), 1); Serial.println("deg"); }
  }
  else if (!strcmp(c, "gopen"))  { gripOpen = curPulse[CH_GRIPPER];   prefs.putInt("gopen", gripOpen);   printTaught(); }
  else if (!strcmp(c, "gclose")) { gripClosed = curPulse[CH_GRIPPER]; prefs.putInt("gclose", gripClosed); printTaught(); }
  else if ((!strcmp(c, "j") || !strcmp(c, "a") || !strcmp(c, "n")) && nt >= 3) {
    int ch = atoi(tok[1]);
    if (ch < 0 || ch >= NUM_CHANNELS) { Serial.println(">>> ERROR channel must be 0-5"); return; }
    int us = !strcmp(c, "j") ? atoi(tok[2]) : !strcmp(c, "a") ? angleToUs(atof(tok[2])) : curPulse[ch] + atoi(tok[2]);
    us = constrain(us, PULSE_MIN_US, PULSE_MAX_US);
    if (!needBoard()) return;
    int t[NUM_CHANNELS];
    for (int i = 0; i < NUM_CHANNELS; i++) t[i] = curPulse[i];
    t[ch] = us;
    rampTo(t);
    printPose("Now at", curPulse);
  }
  else if (!strcmp(c, "i2c")) { i2cReport(); }
  else if (!strcmp(c, "pt")) { pickTest(); }
  else if (!strcmp(c, "r") && nt >= 2) {
    int sq = atoi(tok[1]);
    if (sq < 1 || sq > 9) { Serial.println(">>> ERROR use: r <square 1-9>"); return; }
    returnSquare(sq - 1);
  }
  else if (!strcmp(c, "gp")) {                            // go to the pick-up pose and stay there (for recalibrating it)
    if (!needBoard()) return;
    if (pickCount == 0) { Serial.println(">>> ERROR no piece position taught yet"); return; }
    moveToPoseSlow(pickPose[0], pickGrip());
    Serial.println(">>> PICK reached.");
    printPose("Now at", curPulse);
  }
  else if (!strcmp(c, "pgrip") && nt >= 2) {              // pgrip <deg>: gripper opening used at the pick-up only (0 = same as open)
    float deg = atof(tok[1]);
    pickOpen = deg > 0 ? angleToUs(deg) : -1;
    prefs.putInt("popen", pickOpen);
    Serial.print(">>> pick-up gripper opening = ");
    if (pickOpen > 0) { Serial.print(pickOpen); Serial.print("us ("); Serial.print(usToAngle(pickOpen), 1); Serial.println("deg)"); }
    else Serial.println("same as open");
  }
  else if (!strcmp(c, "sset") && nt >= 8) {              // sset <sq 1-9> b s e wp wr g : store one square's pose directly
    int i = atoi(tok[1]) - 1;
    if (i < 0 || i > 8) { Serial.println(">>> ERROR use: sset <square 1-9> <6 pulses>"); return; }
    for (int j = 0; j < NUM_CHANNELS; j++) sqPose[i][j] = constrain(atoi(tok[2 + j]), PULSE_MIN_US, PULSE_MAX_US);
    char k[8]; sprintf(k, "sq%d", i);
    saveInts(k, sqPose[i], NUM_CHANNELS);
    sqTaught[i] = true;
    Serial.print(">>> TAUGHT square "); Serial.print(SQ_NAMES[i]); Serial.println(" (sset)");
    printPose("    pose", sqPose[i]);
  }
  else if (!strcmp(c, "pset") && nt >= 7) {              // pset b s e wp wr g : store the pick-up pose directly
    for (int j = 0; j < NUM_CHANNELS; j++) pickPose[0][j] = constrain(atoi(tok[1 + j]), PULSE_MIN_US, PULSE_MAX_US);
    saveInts("pk0", pickPose[0], NUM_CHANNELS);
    if (pickCount < 1) { pickCount = 1; prefs.putInt("pkn", 1); }
    Serial.println(">>> TAUGHT piece 1 (pset)");
    printPose("    pick", pickPose[0]);
  }
  else if (!strcmp(c, "show")) { printPose("Now at", curPulse); }
  else if (!strcmp(c, "teach") && nt >= 2) {
    char* what = tok[1];
    if (strlen(what) == 1 && what[0] >= '1' && what[0] <= '9') {
      int i = what[0] - '1';
      for (int j = 0; j < NUM_CHANNELS; j++) { sqPose[i][j] = curPulse[j]; lastTaught[j] = curPulse[j]; }
      char k[8]; sprintf(k, "sq%d", i);
      saveInts(k, sqPose[i], NUM_CHANNELS);
      sqTaught[i] = true; haveLast = true;
      Serial.print(">>> TAUGHT square "); Serial.println(SQ_NAMES[i]);
    } else if (!strcmp(what, "pick")) {
      int k1 = nt >= 3 ? atoi(tok[2]) : pickCount + 1;
      if (k1 < 1 || k1 > 5) { Serial.println(">>> ERROR piece number is 1-5"); return; }
      for (int j = 0; j < NUM_CHANNELS; j++) { pickPose[k1 - 1][j] = curPulse[j]; lastTaught[j] = curPulse[j]; }
      char k[8]; sprintf(k, "pk%d", k1 - 1);
      saveInts(k, pickPose[k1 - 1], NUM_CHANNELS);
      if (k1 > pickCount) { pickCount = k1; prefs.putInt("pkn", pickCount); }
      haveLast = true;
      Serial.print(">>> TAUGHT piece "); Serial.println(k1);
    } else if (!strcmp(what, "lift")) {
      if (!haveLast) { Serial.println(">>> ERROR teach a square or piece first, lift the arm straight up, then teach lift"); return; }
      for (int j = 0; j < NUM_CHANNELS; j++) liftDelta[j] = (j >= CH_SHOULDER && j <= CH_WRIST_P) ? curPulse[j] - lastTaught[j] : 0;
      saveInts("lift", liftDelta, NUM_CHANNELS);
      hasLift = true;
      Serial.print(">>> TAUGHT lift: shoulder "); Serial.print(liftDelta[CH_SHOULDER]);
      Serial.print(" elbow "); Serial.print(liftDelta[CH_ELBOW]);
      Serial.print(" wrist "); Serial.println(liftDelta[CH_WRIST_P]);
    } else {
      Serial.println(">>> ERROR use: teach 1-9 | teach pick 1-5 | teach lift");
    }
  }
  else if (!strcmp(c, "p") && nt >= 2) {
    int sq = atoi(tok[1]), piece = nt >= 3 ? atoi(tok[2]) : 1;
    if (sq < 1 || sq > 9 || piece < 1 || piece > 5) { Serial.println(">>> ERROR use: p <square 1-9> [piece 1-5]"); return; }
    playSquare(sq - 1, piece - 1);
  }
  else if (!strcmp(c, "list")) { printTaught(); }
  else if (!strcmp(c, "clear")) {
    prefs.clear();
    loadTeach();
    Serial.println(">>> flash cleared: squares are the compiled ones, no pieces, no lift, gripper defaults");
    printTaught();
  }
  else if (!strcmp(c, "help") || !strcmp(c, "?")) { printHelp(); }
  else { Serial.print("Unknown command: "); Serial.println(c); }
}

void setup() {
  Serial.begin(115200);
  // The servo board (PCA9685, 0x40) answers on SDA=21/SCL=22 or, if the wires are swapped, on
  // SDA=22/SCL=21. Try both and use whichever finds it.
  pcaOk = pcaAt(21, 22);
  if (!pcaOk) pcaOk = pcaAt(22, 21);
  Serial.print("I2C servo board: ");
  Serial.println(pcaOk ? "found" : "NOT FOUND - check the SDA/SCL/VCC/GND wires");
  pwm.begin();
  pwm.setOscillatorFrequency(31690000);
  pwm.setPWMFreq(50);
  delay(10);

  prefs.begin("xo", false);
  loadTeach();

  Serial.println("=== HOME -> SQUARES 11..33, GRIP + PLACE ===");
  Serial.println("Boot: snap 90 -> ramp HOME -> wait");
  Serial.println();
  delay(1000);

  if (pcaOk) snapTo90();
  go_home();

  Serial.println();
  printHelp();
  printTaught();
  printPose("Current", curPulse);
}

char lineBuf[64];
int lineLen = 0;
unsigned long lastChar = 0;

void loop() {
  while (Serial.available()) {
    char ch = Serial.read();
    lastChar = millis();
    if (ch == '\n' || ch == '\r') {
      if (lineLen) { lineBuf[lineLen] = 0; lineLen = 0; handle(lineBuf); }
    } else if (lineLen < 63) {
      lineBuf[lineLen++] = ch;
    }
  }
  // a bare character sent without a newline (the old single-key commands)
  if (lineLen && millis() - lastChar > 80) { lineBuf[lineLen] = 0; lineLen = 0; handle(lineBuf); }
}

