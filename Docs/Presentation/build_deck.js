// Builds MIRROR_design_choices.pptx (17 slides, speaker notes on each).
//   NODE_PATH=<folder with node_modules> PPTX_SKILL=<pptx skill folder> node build_deck.js
// Simulation numbers are read from hardware/simulink/results/results.json, so
// re-running run_power_scenarios.m and then this script updates the deck.
const pptxgen = require("pptxgenjs");
const fs = require("fs");
const path = require("path");
const { applyTheme } = require(path.join(process.env.PPTX_SKILL, "scripts", "apply_theme.js"));

const R = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "hardware", "simulink", "results", "results.json"), "utf8"));
const sc = Object.fromEntries(R.scenarios.map((s) => [s.name, s]));
const f1 = (v) => v.toFixed(1);
const f2 = (v) => v.toFixed(2);

const THEME = {
  name: "MIRROR",
  headFontFace: "Cambria",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "14232B", lt1: "FFFFFF", dk2: "1F3A44", lt2: "EEF4F3",
    accent1: "0E9AA7", accent2: "F2A541", accent3: "D9482B", accent4: "3D5A80",
    accent5: "8D99AE", accent6: "5E9E6E", hlink: "0E9AA7", folHlink: "8D99AE",
  },
};

const pres = new pptxgen();
pres.layout = "LAYOUT_16x9";
pres.title = "MIRROR: design choices";
pres.author = "Team MIRROR";
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
const C = pres.SchemeColor;

// ---------------- Layouts ----------------
pres.defineSlideMaster({
  title: "TITLE",
  background: { color: THEME.colors.dk2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 1.5, w: 8.8, h: 1.4, fontSize: 40, bold: true, color: C.background1, fontFace: THEME.headFontFace, valign: "bottom", margin: 0 }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: 0.6, y: 3.1, w: 8.8, h: 0.9, fontSize: 18, color: C.background2, valign: "top", margin: 0 }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: THEME.colors.lt1 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.5, y: 0.3, w: 9.0, h: 0.8, fontSize: 30, bold: true, color: C.text1, fontFace: THEME.headFontFace, align: "left", valign: "middle", margin: 0 }, text: "" } },
    { text: { text: "MIRROR  |  design choices", options: { x: 0.5, y: 5.2, w: 4, h: 0.3, fontSize: 10, color: C.accent5, margin: 0, isTextBox: true } } },
  ],
  slideNumber: { x: 9.0, y: 5.2, w: 0.5, h: 0.3, fontSize: 10, color: C.accent5, align: "right" },
});

// ---------------- Helpers ----------------
const seen = new Set();
function section(title) {
  if (!seen.has(title)) { seen.add(title); pres.addSection({ title }); }
}
function newSlide(sectionTitle, title, notes) {
  section(sectionTitle);
  const slide = pres.addSlide({ masterName: "CONTENT", sectionTitle });
  slide.addText(title, { placeholder: "title" });
  slide.addNotes(notes);
  return slide;
}

function bullets(heading, headColor, items, size) {
  const runs = [{ text: heading, options: { fontSize: 11, bold: true, color: headColor, breakLine: true, paraSpaceAfter: 4 } }];
  items.forEach((t, i) => runs.push({ text: t, options: { bullet: true, fontSize: size || 14, color: C.text1, breakLine: i < items.length - 1, paraSpaceAfter: 3 } }));
  return runs;
}

// One part = 3 stat callouts + why / rejected / risk cards.
function component(spec) {
  const slide = newSlide(spec.section, spec.title, spec.notes);
  spec.stats.forEach((st, i) => {
    const y = 1.25 + i * 1.28;
    slide.addText(
      [{ text: st.n, options: { fontSize: 24, bold: true, color: C.accent2, breakLine: true } },
       { text: st.l, options: { fontSize: 12, color: C.background2 } }],
      { x: 0.5, y, w: 2.3, h: 1.12, shape: pres.ShapeType.roundRect, rectRadius: 0.08, fill: { color: C.text2 },
        valign: "middle", margin: [4, 10, 4, 10], objectName: `Stat ${i + 1}`, isTextBox: true });
  });
  slide.addText(bullets("WHY WE PICKED IT", C.accent1, spec.why),
    { x: 3.0, y: 1.2, w: 6.5, h: 1.7, fill: { color: C.background2 }, valign: "top", margin: [8, 12, 8, 12], objectName: "Why", isTextBox: true });
  slide.addText(bullets("WHAT WE REJECTED", C.accent4, spec.rejected),
    { x: 3.0, y: 3.05, w: 3.2, h: 2.05, fill: { color: C.background2 }, valign: "top", margin: [8, 12, 8, 12], objectName: "Rejected", isTextBox: true });
  slide.addText(bullets("RISK AND HOW WE CHECK", C.accent3, spec.risk),
    { x: 6.3, y: 3.05, w: 3.2, h: 2.05, fill: { color: C.background2 }, valign: "top", margin: [8, 12, 8, 12], objectName: "Risk", isTextBox: true });
  return slide;
}

// ---------------- 1. Title ----------------
{
  section("Overview");
  const slide = pres.addSlide({ masterName: "TITLE", sectionTitle: "Overview" });
  slide.addText("MIRROR: what we picked and why", { placeholder: "title" });
  slide.addText("Hardware, software and simulation choices for the two-arm robot", { placeholder: "body" });
  slide.addText("Team MIRROR  |  December 2026", { x: 0.6, y: 4.6, w: 6, h: 0.4, fontSize: 14, color: C.accent2, margin: 0, isTextBox: true });
  slide.addNotes(
    "Purpose of this deck: for every part we chose, show the technical reason, what we rejected, and what we still have to prove. " +
    "Say up front that some numbers are datasheet estimates and that the simulation uses assumed servo currents, so the next step is bench measurement. " +
    "Structure: system overview, then one slide per hardware part, then the software, then the Simulink results, then what is still unverified."
  );
}

// ---------------- 2. System at a glance ----------------
{
  const slide = newSlide("Overview", "System at a glance",
    "Walk the diagram left to right. The laptop (later a Jetson) does everything heavy: it reads the webcam, listens for voice commands, plays tic-tac-toe and works out the arm pose. " +
    "It sends an 18-byte frame over USB to the follower ESP32, which decodes it, checks the sequence number and angle limits, and writes the six servo positions to the PCA9685 over I2C. " +
    "The PCA9685 generates the PWM itself, so the ESP32 does not need to hold timing. The leader ESP32 sends the same frame format to the follower over ESP-NOW for mirror mode. " +
    "Power is separate: a 6 V supply through a fuse and an emergency-stop switch feeds only the servo side. The ESP32 runs from USB. " +
    "Key idea: time-critical work (PWM, watchdog, limits) stays on the microcontroller; slow or heavy work (vision, speech, game logic) stays on the laptop."
  );
  const box = (x, y, w, h, head, sub, fill, txt) =>
    slide.addText([{ text: head, options: { fontSize: 13, bold: true, color: txt, breakLine: true } }, { text: sub, options: { fontSize: 11, color: txt } }],
      { x, y, w, h, fill: { color: fill }, shape: pres.ShapeType.roundRect, rectRadius: 0.08, align: "center", valign: "middle", margin: 4, objectName: head, isTextBox: true });
  const arrow = (x1, y1, x2, y2, color, label, lx, ly) => {
    slide.addShape(pres.ShapeType.line, { x: Math.min(x1, x2), y: Math.min(y1, y2), w: Math.abs(x2 - x1), h: Math.abs(y2 - y1),
      flipV: y2 < y1, line: { color, width: 2.5, endArrowType: "triangle" }, objectName: `Arrow ${label}` });
    slide.addText(label, { x: lx, y: ly, w: 0.9, h: 0.25, fontSize: 10, bold: true, color: C.text1, align: "center", margin: 0, isTextBox: true });
  };
  box(0.5, 1.5, 1.4, 1.1, "Webcam + mic", "board, hand, voice", C.background2, C.text1);
  box(2.25, 1.5, 1.7, 1.1, "Laptop / Jetson", "vision, voice, XO", C.text2, C.background1);
  box(4.3, 1.5, 1.4, 1.1, "Follower ESP32", "decode, limits, watchdog", C.accent4, C.background1);
  box(6.05, 1.5, 1.3, 1.1, "PCA9685", "16-ch PWM driver", C.accent4, C.background1);
  box(7.7, 1.5, 1.5, 1.1, "6 x MG996R", "base to gripper", C.accent1, C.background1);
  arrow(1.9, 2.05, 2.25, 2.05, C.accent1, "USB", 1.6, 1.72);
  arrow(3.95, 2.05, 4.3, 2.05, C.accent1, "USB", 3.65, 1.72);
  arrow(5.7, 2.05, 6.05, 2.05, C.accent1, "I2C", 5.4, 1.72);
  arrow(7.35, 2.05, 7.7, 2.05, C.accent1, "PWM", 7.05, 1.72);
  box(4.3, 3.6, 1.4, 1.0, "Leader ESP32", "mirror mode", C.accent4, C.background1);
  arrow(5.0, 3.6, 5.0, 2.6, C.accent1, "ESP-NOW", 5.05, 3.0);
  box(6.05, 3.6, 3.15, 1.0, "6 V supply", "fuse + E-stop switch", C.accent2, C.text1);
  arrow(6.7, 3.6, 6.7, 2.6, C.accent2, "servo power", 6.75, 3.0);
  arrow(8.45, 3.6, 8.45, 2.6, C.accent2, "6 V", 8.5, 3.0);
  slide.addText("Teal = signals   |   Amber = servo power (kept separate from the ESP32)",
    { x: 0.5, y: 4.85, w: 8.7, h: 0.3, fontSize: 12, color: C.accent5, margin: 0, isTextBox: true });
}

// ---------------- 3. Summary table ----------------
{
  const slide = newSlide("Overview", "Everything we picked, on one page",
    "Use this as the map for the rest of the deck. The Status column is deliberately honest. 'Compiled' means the firmware builds but has not yet been run on the real board with the real arm. " +
    "'Datasheet' means the numbers come from the part's datasheet and still have to be measured. 'Simulated' means the Simulink power model supports it under stated assumptions. " +
    "'Tested (laptop)' means it ran on the laptop with simulated or live input but not yet on the finished arm. Ask the audience to hold questions about any row until its own slide.");
  const head = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 }, fontSize: 12 } });
  const rows = [
    ["Controller", "ESP32 x 2", "Wi-Fi and ESP-NOW built in", "Compiled"],
    ["Servo driver", "PCA9685", "Hardware PWM, 12-bit, 2 wires", "Firmware ready"],
    ["Actuators", "MG996R x 6", "Metal gears, 11 kg.cm at 6 V", "Datasheet"],
    ["Power", "6 V 10 A, fuse, E-stop", "Start-up spikes, 4.8 V floor", "Simulated"],
    ["Links", "USB + ESP-NOW", "Low delay, no router needed", "Compiled"],
    ["Vision", "Webcam + MediaPipe", "Pretrained, runs on a laptop", "Tested (laptop)"],
    ["Voice", "Whisper + Piper", "Offline, accurate, natural voice", "Tested (laptop)"],
    ["XO brain", "Minimax search", "Solved game, perfect play", "Tested (laptop)"],
  ];
  const table = [[head("Part"), head("Chosen"), head("Main reason"), head("Status")]].concat(
    rows.map((r, i) => r.map((t, j) => ({ text: t, options: { fontSize: 12, bold: j === 0, color: C.text1, fill: { color: i % 2 ? C.background1 : C.background2 } } }))));
  slide.addTable(table, { x: 0.5, y: 1.25, w: 9.0, colW: [1.4, 2.4, 3.3, 1.9], rowH: 0.42, border: { type: "none" }, valign: "middle", margin: [0, 0.1, 0, 0.1], objectName: "Selection summary" });
}

// ---------------- 4-8 Hardware ----------------
component({
  section: "Hardware choices", title: "Controller: ESP32 (leader and follower)",
  stats: [{ n: "240 MHz", l: "dual-core processor" }, { n: "ESP-NOW", l: "plus Wi-Fi, radio built in" }, { n: "3.3 V", l: "logic level" }],
  why: ["Built-in radio links leader and follower with no router", "Fast enough for 50 position frames per second", "Same chip on both arms: one toolchain, one skill set"],
  rejected: ["Arduino Uno: no wireless, 16 MHz", "Pico W: no ESP-NOW", "Raspberry Pi as controller: not real-time"],
  risk: ["3.3 V logic: PCA9685 accepts it", "Powered from USB, never from the servo rail", "Check: frame counter, unplug test"],
  notes:
    "Why the ESP32: it has two cores at up to 240 MHz, Wi-Fi and Bluetooth, and ESP-NOW, a direct peer-to-peer radio protocol that needs no access point. " +
    "That lets the leader arm talk to the follower arm with nothing else in between. It also has I2C and USB serial built in, which is exactly what we need for the PCA9685 and the laptop. " +
    "Using the same chip for leader and follower means one development environment and one frame format. " +
    "Rejected: an Arduino Uno has no wireless and a 16 MHz processor. A Pico W has Wi-Fi but no ESP-NOW. A Raspberry Pi can run Linux but is not a real-time controller, and our spec says time-critical loops must run locally and not depend on network round trips. " +
    "Risk: the ESP32 is 3.3 V logic. The PCA9685 accepts 3.3 V logic on its inputs so no level shifter is needed. We power the ESP32 from USB and keep it off the servo supply so servo current spikes cannot reset it. " +
    "How we check: the follower prints a frames-ok counter, holds position when frames stop for 200 ms, and we test that by unplugging the sender."
});
component({
  section: "Hardware choices", title: "Servo driver: PCA9685",
  stats: [{ n: "16", l: "PWM channels, we use 6" }, { n: "12-bit", l: "4096 steps per cycle" }, { n: `${f2(R.signal.maxErrDeg)} deg`, l: "worst rounding error (simulated)" }],
  why: ["Makes the PWM in hardware, so ESP32 timing cannot shake the servos", "One chip, two wires (I2C) for all six joints", `One tick is ${f1(R.signal.tickUs)} us, about ${f2(R.signal.tickDeg)} degrees`],
  rejected: ["ESP32 pins directly: six pins and jitter from CPU load", "Servo library: tied to loop timing"],
  risk: ["Most breakouts accept V+ up to about 6 V: check ours", "Servo dead band is near 5 us, so 12-bit is enough", "Check: scope one channel"],
  notes:
    "The PCA9685 is a 16-channel, 12-bit PWM generator controlled over I2C. Once we write a pulse width, the chip keeps producing it by itself, so the ESP32 does not have to run precise timing and a busy processor cannot make the servos twitch. " +
    "It uses two wires for all six joints and leaves ten channels spare for later. " +
    "Resolution: at 50 Hz, one tick is 20 ms divided by 4096, about 4.9 microseconds. A servo moves about 10 microseconds per degree in our 600 to 2400 microsecond mapping, so one tick is about 0.49 degrees. " +
    "We modelled the full chain in Simulink (angle, pulse width, integer ticks, back to angle) and the worst rounding error is " + f2(R.signal.maxErrDeg) + " degrees, which is smaller than the servo's own dead band of roughly 5 microseconds. So 12 bits is enough for this arm. " +
    "Rejected: driving six servo pins directly from the ESP32 works but ties pulse quality to CPU load. " +
    "Risk: many PCA9685 breakout boards only allow V+ up to about 6 V, which is one reason we picked a 6 V supply and not a 7.4 V battery. Check our board's rating. " +
    "How we check: put an oscilloscope on one output and compare the pulse width with the commanded angle."
});
component({
  section: "Hardware choices", title: "Actuators: MG996R servos",
  stats: [{ n: "11 kg.cm", l: "stall torque at 6 V (datasheet)" }, { n: "4.8 - 7.2 V", l: "allowed supply range" }, { n: "~2.5 A", l: "start-up or stall current (typical)" }],
  why: ["Metal gears: strong enough for 120 mm links", "Low cost, easy to replace, same part on every joint", "Position control built in, so no motor driver needed"],
  rejected: ["SG90: plastic gears, too weak", "Smart bus servos: feedback, but far more costly"],
  risk: ["No position feedback from the servo", "Stall current can hit 2.5 A each", "Check: measure real current on the bench"],
  notes:
    "The MG996R is a metal-gear hobby servo. The datasheet figures we use are roughly 9.4 kg.cm at 4.8 V and 11 kg.cm at 6 V, an operating range of 4.8 to 7.2 V, and a stall current around 2.5 A. These are typical values from the datasheet and we have not measured our own units yet. " +
    "Why it fits: with 120 mm links and a gripper at the end, we need real torque. Plastic-gear servos such as the SG90 would strip. Smart bus servos report their position, which is nice, but they cost much more for six joints. " +
    "Same part for every joint means one spare, one wiring pattern and one limit table. " +
    "Risks to say out loud: an MG996R does not tell us where it actually is. Our spec already says the MVP must not claim commanded angle equals physical angle. And six servos stalling at once would be 15 A, which is why the power slides matter. " +
    "How we check: bench-measure start-up, moving and holding current with a clamp meter or the supply display, then replace the assumed numbers in the simulation."
});
component({
  section: "Hardware choices", title: "Power: 6 V supply, fuse and E-stop",
  stats: [{ n: "6 V", l: "inside the servo range" }, { n: `${f1(sc.A.Ipeak)} A`, l: "peak if all six start together (simulated)" }, { n: `${f1(sc.D.Ipeak)} A`, l: "peak with staggered start (simulated)" }],
  why: ["6 V gives near-maximum torque and stays inside the PCA9685 limit", "10 A supply covers the staggered case with margin", "Fuse and E-stop switch meet our emergency-stop requirement"],
  rejected: ["USB or ESP32 pin power: cannot supply amps", "7.4 V battery direct: above the servo maximum", "Sharing the ESP32 rail: brownouts"],
  risk: ["Thin or long wire sags the rail", "Current numbers are assumed", "Check: scope the rail while starting"],
  notes:
    "Choice: a regulated 6 V supply rated about 10 A, with a fuse and an emergency-stop switch in series, feeding only the PCA9685 V+ rail and the servos. " +
    "Why 6 V: it is inside the MG996R range of 4.8 to 7.2 V, gives close to full torque, and stays within the roughly 6 V limit of typical PCA9685 boards. " +
    "Why 10 A: our Simulink model says that if all six servos start at once the supply sees about " + f1(sc.A.Ipeak) + " A for a moment, but the firmware already staggers servo start-up by 400 ms, and then the peak is only about " + f1(sc.D.Ipeak) + " A. A 10 A supply therefore has comfortable margin in the real case. " +
    "The fuse protects against a short, and the E-stop switch satisfies requirement NFR-013 (a defined emergency stop or servo-output disable). " +
    "Rejected: USB or ESP32 pins cannot deliver amps. A 2S battery at 7.4 V is above the servo's 7.2 V limit. Putting the ESP32 on the same rail as the servos risks resets when the servos start. " +
    "Risks: wire resistance matters a lot (next slides), and the servo currents in the simulation are datasheet-typical, not measured. " +
    "How we check: measure the rail with an oscilloscope while the arm starts, with all servos at once and then staggered."
});
component({
  section: "Hardware choices", title: "Links: USB now, ESP-NOW for the leader",
  stats: [{ n: "18 bytes", l: "per frame, with sequence and flags" }, { n: "50 / s", l: "frames sent" }, { n: "200 ms", l: "silence, then the arm holds still" }],
  why: ["USB: no network setup, and it also powers the board", "ESP-NOW: direct leader to follower, no router", "Sequence numbers drop old or repeated frames"],
  rejected: ["Wi-Fi UDP via router: delay varies with traffic", "Bluetooth: slower, more complex pairing"],
  risk: ["ESP-NOW broadcast accepts any sender", "Pair by MAC address before a demo", "Check: frame counters, unplug test"],
  notes:
    "Two links, one frame format. For now the laptop talks to the follower over USB serial at 115200 baud. Each packet starts with two sync bytes, then an 18-byte frame (version, flags, sequence number, time stamp, six angles in hundredths of a degree) and an XOR checksum. The sync bytes let the receiver recover if a byte is lost. " +
    "For mirror mode, the leader ESP32 sends the same frame over ESP-NOW. ESP-NOW needs no router and typically adds only a few milliseconds. " +
    "Safety behaviour is in the follower: it rejects frames with a bad length, version, flags, out-of-range angle or an old sequence number, and if no valid frame arrives for 200 ms it freezes where it is. " +
    "Rejected: Wi-Fi UDP through a router works (we kept that mode in the firmware) but delay depends on the network. Bluetooth is slower and harder to pair. " +
    "Risk: the leader currently broadcasts and the follower accepts valid frames from any sender, so before a demo with other teams around we should pair the two boards by MAC address. " +
    "How we check: the frames-ok and rejected counters on the follower, and the unplug test."
});

// ---------------- 9-11 Software ----------------
component({
  section: "Software choices", title: "Vision: webcam, MediaPipe and classical CV",
  stats: [{ n: "21", l: "hand landmarks per frame" }, { n: "4 clicks", l: "to calibrate the XO board" }, { n: "291 / 300", l: "synthetic boards read exactly" }],
  why: ["MediaPipe hand tracking is pretrained: no data to collect", "Board reading uses a perspective warp and a hole test: easy to explain", "Runs on a laptop CPU with a normal webcam"],
  rejected: ["Training our own network: needs data and time", "Depth camera: extra cost for a flat board"],
  risk: ["Shadows and glare confuse the reading", "Real prints may score lower than synthetic", "Check: log accuracy on real boards"],
  notes:
    "Hand control uses Google's MediaPipe Hand Landmarker, which gives 21 landmarks per hand from an ordinary webcam. We turn the hand position into arm angles: left-right moves the base, up-down the shoulder, distance the elbow and a pinch the gripper. If the hand disappears the arm holds still. " +
    "For tic-tac-toe on a real board we use classical computer vision on purpose: the user clicks the four board corners once, we flatten the board with a perspective transform, threshold the ink, and classify each cell. A cell with ink that encloses a hole is an O, an X never does. A reading only counts after it repeats for about ten frames and is a legal position. " +
    "We tested the reader on 300 synthetic boards with random perspective, lighting gradients, pen thickness and corner-click error: 291 read exactly. That is synthetic data. We have played on a real board but not yet logged real accuracy. " +
    "Rejected: training a CNN needs a labelled dataset; a depth camera adds cost we do not need for a flat board. " +
    "Risk: shadows, glare, and hands in view. How we check: log what the camera reads against what is on the board over a set of real games."
});
component({
  section: "Software choices", title: "Voice: Whisper in, Piper out",
  stats: [{ n: "Push-to-talk", l: "key V, no false triggers" }, { n: "Offline", l: "no internet needed" }, { n: "14", l: "voice commands" }],
  why: ["Whisper understands English accurately on a laptop", "Piper gives a natural voice without the cloud", "Fixed command list: speech can never invent a motion"],
  rejected: ["Always-listening: it transcribed background noise", "Cloud speech: delay, privacy, needs internet"],
  risk: ["Room noise lowers accuracy", "Short commands work best", "Check: say each command ten times"],
  notes:
    "Speech to text is faster-whisper (base.en model, int8 on the CPU). Text to speech is Piper, a neural voice that runs offline. " +
    "We first tried always-listening and it produced nonsense: the log showed phrases like 'see you in the next video' being transcribed from background noise. So listening now only starts when you press V, and it stops when you pause. " +
    "Commands are matched against a fixed list with a small fuzzy match for near misses, so the speech model can never make the arm do something that is not on the list. 'Stop' is always handled first. " +
    "The mean personality lives only in the words the robot says, never in the motion. " +
    "Rejected: cloud services add delay and need internet at the demo, and always-on listening caused false triggers. " +
    "Risk: accuracy drops in a noisy room and with long sentences, so keep commands to one or two words. A later step is a language model for free conversation, but its output would still go through the same command filter. " +
    "How we check: say each command repeatedly and count how many are understood."
});
component({
  section: "Software choices", title: "XO brain: minimax search",
  stats: [{ n: "5,478", l: "reachable positions, all searched" }, { n: "0 losses", l: "in 300 simulated games" }, { n: "No training", l: "no data, no GPU" }],
  why: ["Tic-tac-toe is solved: search every line and play perfectly", "Deterministic, so it is easy to test", "A mistakes setting lets people actually win"],
  rejected: ["Neural net or RL: pointless for a solved game", "Rule-of-thumb play: loses against good players"],
  risk: ["Unbeatable can feel boring", "A misread board gives a bad move", "Check: legal-board filter, 10-frame stability"],
  notes:
    "The game brain is minimax with memoisation. Tic-tac-toe has only 5,478 reachable positions, so the program searches all of them and always plays a best move. It prefers faster wins and slower losses. " +
    "We tested it two ways: against 300 random opponents with either side starting it never lost, and with the mistakes option set it can be beaten. " +
    "Why not machine learning: for a solved game, learning adds data, training time and uncertainty and gives no benefit over exact search. " +
    "Risk: perfect play means the best a human can do is draw, which is why we added a mistakes setting for demos. The bigger practical risk is the camera misreading the board, so the game only acts on a stable, legal reading. " +
    "Right now the arm cannot place pieces, so MIRROR says where its O goes and the human draws it. Placing pieces needs the arm built, the board position calibrated and inverse kinematics."
});

// ---------------- 12-14 Simulation ----------------
{
  const slide = newSlide("Simulation", "Simulink: servo power circuit",
    "This is the circuit we modelled in Simulink with Simscape, using the Foundation electrical library. " +
    "Left to right: a 6 V source with 30 milliohms of output resistance and cable, a current sensor, a fuse (10 milliohms), the E-stop switch (5 milliohms closed), then the arm bus. " +
    "Hanging off the arm bus is the bulk capacitor (2200 microfarads with 20 milliohms ESR). The bus continues through the wire to the PCA9685 (30 milliohms and 0.5 microhenries), where we measure the V+ rail. " +
    "On that rail sit 100 microfarads of board decoupling (assumed) and six servo loads, one per joint, each driven by its own current profile: a 2.5 A start-up spike for 40 ms, 0.9 A while moving for 0.6 s, then 0.15 A holding. " +
    "Important honesty point: the servo currents are datasheet-typical estimates, not measurements, and each servo is modelled as a constant-current load. " +
    "The model is in hardware/simulink/mirror_power.slx. Run run_power_scenarios.m to rebuild it, run five scenarios and export the results.");
  slide.addImage({ path: path.join(__dirname, "img", "power_circuit_crop.png"), x: 0.4, y: 1.2, w: 6.9, h: 6.9 * 1086 / 2215, objectName: "Power circuit diagram", altText: "Simulink power circuit: supply, fuse, E-stop, capacitors, wire and servo loads" });
  slide.addText([
    { text: "MODEL VALUES", options: { fontSize: 11, bold: true, color: C.accent1, breakLine: true, paraSpaceAfter: 4 } },
    { text: "Supply 6 V, 30 mOhm", options: { bullet: true, fontSize: 11, breakLine: true } },
    { text: "Fuse 10 mOhm", options: { bullet: true, fontSize: 11, breakLine: true } },
    { text: "E-stop 5 mOhm", options: { bullet: true, fontSize: 11, breakLine: true } },
    { text: "Bulk 2200 uF, 20 mOhm", options: { bullet: true, fontSize: 11, breakLine: true } },
    { text: "Wire 30 mOhm, 0.5 uH", options: { bullet: true, fontSize: 11, breakLine: true } },
    { text: "Board cap 100 uF*", options: { bullet: true, fontSize: 11, breakLine: true } },
    { text: "Servo: 2.5 A spike, 0.9 A moving, 0.15 A holding*", options: { bullet: true, fontSize: 11, breakLine: true } },
    { text: "* assumed, not measured", options: { fontSize: 10, color: C.accent5 } },
  ], { x: 7.45, y: 1.2, w: 2.05, h: 3.33, fill: { color: C.background2 }, valign: "top", margin: [8, 8, 8, 8], objectName: "Model values", isTextBox: true });
  slide.addText("Diagram shows the supply side. Servo loads 1 to 6 are identical current sources on the same rail.",
    { x: 0.4, y: 4.75, w: 9.1, h: 0.3, fontSize: 12, color: C.accent5, margin: 0, isTextBox: true });
}
{
  const slide = newSlide("Simulation", "Result: stagger the start, thicken the wire",
    "The chart shows the PCA9685 V+ rail voltage during start-up, with the MG996R minimum of 4.8 V as the dashed line. " +
    "Red: all six servos start at the same moment. The supply sees " + f1(sc.A.Ipeak) + " A and the rail falls to " + f2(sc.A.Vmin) + " V, only just above the 4.8 V minimum. " +
    "Teal: our design, where firmware starts one servo every 400 ms. The peak is " + f1(sc.D.Ipeak) + " A and the rail never drops below " + f2(sc.D.Vmin) + " V. " +
    "Amber: all at once but through a thin 150 milliohm wire. The rail collapses to " + f2(sc.E.Vmin) + " V and stays below 4.8 V for about " + Math.round(sc.E.msBelow) + " ms. That is long enough to brown out servos or reset a shared microcontroller. " +
    "Notice what the model says about the bulk capacitor: scenarios with and without the 2200 microfarad capacitor give the same minimum voltage. Over 40 ms, a capacitor of that size cannot supply 15 A. It only helps with very fast, microsecond-scale noise, which this model does not include. We keep it as cheap insurance, but we should not claim it fixes start-up sag. " +
    "All of this depends on assumed currents, so the next step is to measure them.");
  const labels = R.time.map((t) => t.toFixed(1));
  const series = (name, key) => ({ name, labels, values: sc[key].rail });
  slide.addChart(pres.charts.LINE, [
    series("All at once", "A"), series("Staggered (our design)", "D"), series("All at once, thin wire", "E"),
    { name: "Servo minimum 4.8 V", labels, values: labels.map(() => 4.8) },
  ], {
    x: 0.4, y: 1.15, w: 6.0, h: 3.95, objectName: "Rail voltage chart",
    chartColors: [THEME.colors.accent3, THEME.colors.accent1, THEME.colors.accent2, THEME.colors.accent5],
    lineSize: 2, lineDataSymbol: "none",
    showTitle: true, title: "PCA9685 rail voltage during start-up (V)", titleFontSize: 13, titleColor: THEME.colors.dk1, titleFontFace: "+mn-lt",
    showLegend: true, legendPos: "b", legendFontSize: 10, legendFontFace: "+mn-lt", legendColor: THEME.colors.dk1,
    catAxisLabelFrequency: 20, catAxisLabelFontSize: 10, catAxisLabelFontFace: "+mn-lt", catAxisLabelColor: THEME.colors.dk1,
    valAxisMinVal: 2.5, valAxisMaxVal: 6.5, valAxisMajorUnit: 0.5, valAxisLabelFontSize: 10, valAxisLabelFontFace: "+mn-lt", valAxisLabelColor: THEME.colors.dk1,
    valGridLine: { color: "D8E0DF", size: 0.5 }, catGridLine: { style: "none" },
    showCatAxisTitle: true, catAxisTitle: "Time (s)", catAxisTitleFontSize: 10, catAxisTitleColor: THEME.colors.dk1,
  });
  const head = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 }, fontSize: 11 } });
  const cell = (t, i) => ({ text: t, options: { fontSize: 12, color: C.text1, fill: { color: i % 2 ? C.background1 : C.background2 } } });
  const rowsT = [["All at once", sc.A], ["Staggered", sc.D], ["Thin wire", sc.E]].map(([n, s], i) =>
    [cell(n, i), cell(`${f1(s.Ipeak)} A`, i), cell(`${f2(s.Vmin)} V`, i), cell(`${Math.round(s.msBelow)} ms`, i)]);
  slide.addTable([[head("Case"), head("Peak"), head("Lowest"), head("< 4.8 V")]].concat(rowsT),
    { x: 6.55, y: 1.3, w: 3.0, colW: [0.9, 0.65, 0.7, 0.75], rowH: 0.42, border: { type: "none" }, valign: "middle", margin: [0, 0.05, 0, 0.05], objectName: "Scenario table" });
  slide.addText("Bulk capacitor on or off: no change at this time scale (all-at-once 4.87 V either way).",
    { x: 6.55, y: 3.15, w: 3.0, h: 1.0, fontSize: 12, color: C.text1, fill: { color: C.background2 }, margin: 8, valign: "middle", objectName: "Capacitor note", isTextBox: true });
  slide.addText("Assumed currents: 2.5 A spike (40 ms), 0.9 A moving, 0.15 A holding.",
    { x: 6.55, y: 4.3, w: 3.0, h: 0.7, fontSize: 11, color: C.accent5, margin: 0, valign: "top", isTextBox: true });
}
{
  const slide = newSlide("Simulation", "Simulink: does 12-bit PWM resolve the servo?",
    "A second, small Simulink model checks the signal side. A ramp command from 0 to 180 degrees is turned into a pulse width (600 to 2400 microseconds), then into an integer count of PCA9685 ticks exactly like angleToTicks in the firmware, then back into an angle. The difference is the rounding error. " +
    "One tick is " + f2(R.signal.tickUs) + " microseconds, which is " + f2(R.signal.tickDeg) + " degrees. The worst error is half a tick, " + f2(R.signal.maxErrDeg) + " degrees. " +
    "The servo's own dead band is about 5 microseconds, roughly half a degree, so the PCA9685's 12-bit resolution is not the limiting factor. The limiting factors will be servo backlash and the lack of feedback. " +
    "The model is hardware/simulink/mirror_signal.slx.");
  slide.addImage({ path: path.join(__dirname, "img", "signal_model.png"), x: 0.5, y: 1.25, w: 9.0, h: 9.0 * 425 / 2539, objectName: "Signal path model", altText: "Simulink model: angle to pulse width to PCA9685 ticks and back, with error" });
  [[`${f2(R.signal.tickUs)} us`, "one PCA9685 tick"], [`${f2(R.signal.tickDeg)} deg`, "angle per tick"], [`${f2(R.signal.maxErrDeg)} deg`, "worst rounding error"]].forEach(([n, l], i) => {
    slide.addText([{ text: n, options: { fontSize: 24, bold: true, color: C.accent2, breakLine: true } }, { text: l, options: { fontSize: 12, color: C.background2 } }],
      { x: 0.5 + i * 3.05, y: 2.95, w: 2.9, h: 1.2, shape: pres.ShapeType.roundRect, rectRadius: 0.08, fill: { color: C.text2 }, align: "center", valign: "middle", objectName: `Signal stat ${i + 1}`, isTextBox: true });
  });
  slide.addText("A servo's own dead band is about 5 us, roughly half a degree, so the PCA9685 is not the limit. Backlash and missing feedback will be.",
    { x: 0.5, y: 4.4, w: 9.0, h: 0.6, fontSize: 14, color: C.text1, margin: 0, valign: "middle", isTextBox: true });
}

// ---------------- 15-17 Wrap-up ----------------
{
  const slide = newSlide("Wrap-up", "What the simulation changed in our design",
    "Three decisions came out of the model. " +
    "One: keep the 400 ms servo start-up stagger. It cuts the supply peak from " + f1(sc.A.Ipeak) + " A to " + f1(sc.D.Ipeak) + " A, and the firmware already does it. " +
    "Two: wiring is part of the design. A 150 milliohm path took the rail down to " + f2(sc.E.Vmin) + " V. We need short, thick wire (16 AWG or thicker) on the servo supply, and a supply with low output resistance. " +
    "Three: be honest about the capacitor. It makes no difference to the 40 ms spikes in this model, so we keep it as low-cost insurance for fast noise, and we plan to measure whether it helps on the real arm. " +
    "A useful message for the audience: the simulation did not just confirm our choices, it changed what we think matters.");
  const card = (i, n, head, body) => {
    slide.addText([{ text: n, options: { fontSize: 30, bold: true, color: C.accent2, breakLine: true } },
                   { text: head, options: { fontSize: 15, bold: true, color: C.background1, breakLine: true, paraSpaceAfter: 4 } },
                   { text: body, options: { fontSize: 13, color: C.background2 } }],
      { x: 0.5 + i * 3.05, y: 1.3, w: 2.9, h: 2.9, shape: pres.ShapeType.roundRect, rectRadius: 0.08, fill: { color: C.text2 }, valign: "top", margin: [12, 12, 12, 12], objectName: `Decision ${i + 1}`, isTextBox: true });
  };
  card(0, `${f1(sc.A.Ipeak)} to ${f1(sc.D.Ipeak)} A`, "Stagger servo start-up", "One servo every 400 ms cuts the supply peak by about three quarters. Already in the firmware.");
  card(1, `${f2(sc.E.Vmin)} V`, "Treat wire as a component", "A 150 mOhm path browns out the rail. Use short, thick wire and a stiff supply.");
  card(2, "No change", "Capacitor is insurance only", "2200 uF does not help 40 ms spikes. Keep it for fast noise and measure it on the bench.");
  slide.addText("All three rest on assumed servo currents. Measure them, update the model, re-run.",
    { x: 0.5, y: 4.4, w: 9.0, h: 0.5, fontSize: 16, bold: true, color: C.text1, margin: 0, valign: "middle", isTextBox: true });
}
{
  const slide = newSlide("Wrap-up", "What is still unverified, and what comes next",
    "Be direct about the limits. The simulation inputs are estimates. The USB and ESP-NOW paths compile but have not been proven on the finished arm. The folded start pose angles are guesses until the arm is printed and assembled. The board reader has been tested on synthetic images and a live board, not yet on a logged set of real games. " +
    "Next steps in priority order: measure servo current on the bench and update the model; scope the rail during start-up; run the USB and ESP-NOW links on real boards; tune folded pose and joint limits on the arm; log board-reading accuracy; then add arm placement for tic-tac-toe and move the models to the Jetson.");
  slide.addText(bullets("NOT YET MEASURED", C.accent3, [
    "Real servo current (all numbers here are datasheet-typical)", "Rail voltage on the real arm", "Link delay and loss on real boards", "Board-reading accuracy on real prints", "Folded pose and joint limits"], 16),
    { x: 0.5, y: 1.25, w: 4.4, h: 3.7, fill: { color: C.background2 }, valign: "top", margin: [10, 14, 10, 14], objectName: "Unverified", isTextBox: true });
  slide.addText(bullets("NEXT STEPS", C.accent1, [
    "Bench-measure current, then update the model", "Scope the rail at start-up", "Run USB and ESP-NOW on the boards", "Print and tune the arm", "Arm places the XO pieces; move models to the Jetson"], 16),
    { x: 5.1, y: 1.25, w: 4.4, h: 3.7, fill: { color: C.background2 }, valign: "top", margin: [10, 14, 10, 14], objectName: "Next steps", isTextBox: true });
}
{
  const slide = newSlide("Wrap-up", "Template: add a new part (copy this slide)",
    "How to use this template. Duplicate this slide for each new part. Fill the three stat boxes with the three numbers that matter most for the choice (a rating, a limit, a measured value). " +
    "Under 'Why we picked it' give three short reasons, each tied to a requirement or a number. Under 'What we rejected' name the real alternatives you considered and the single reason each lost. " +
    "Under 'Risk and how we check' state what could go wrong and exactly how you will find out. Put the longer technical explanation, datasheet references and calculations in these speaker notes, not on the slide. " +
    "Mark every number as datasheet, simulated or measured so the audience knows how far to trust it.");
  [["Number 1", "what it measures"], ["Number 2", "what it measures"], ["Number 3", "what it measures"]].forEach(([n, l], i) => {
    slide.addText([{ text: n, options: { fontSize: 24, bold: true, color: C.accent2, breakLine: true } }, { text: l, options: { fontSize: 12, color: C.background2 } }],
      { x: 0.5, y: 1.25 + i * 1.28, w: 2.3, h: 1.12, shape: pres.ShapeType.roundRect, rectRadius: 0.08, fill: { color: C.text2 }, valign: "middle", margin: [4, 10, 4, 10], objectName: `Stat ${i + 1}`, isTextBox: true });
  });
  slide.addText(bullets("WHY WE PICKED IT", C.accent1, ["Reason tied to a requirement", "Reason tied to a number", "Reason tied to cost or availability"]),
    { x: 3.0, y: 1.2, w: 6.5, h: 1.7, fill: { color: C.background2 }, valign: "top", margin: [8, 12, 8, 12], objectName: "Why", isTextBox: true });
  slide.addText(bullets("WHAT WE REJECTED", C.accent4, ["Alternative A: why it lost", "Alternative B: why it lost"]),
    { x: 3.0, y: 3.05, w: 3.2, h: 2.05, fill: { color: C.background2 }, valign: "top", margin: [8, 12, 8, 12], objectName: "Rejected", isTextBox: true });
  slide.addText(bullets("RISK AND HOW WE CHECK", C.accent3, ["What could go wrong", "How we find out"]),
    { x: 6.3, y: 3.05, w: 3.2, h: 2.05, fill: { color: C.background2 }, valign: "top", margin: [8, 12, 8, 12], objectName: "Risk", isTextBox: true });
}

(async () => {
  const out = path.join(__dirname, "MIRROR_design_choices.pptx");
  await pres.writeFile({ fileName: out });
  await applyTheme(out, THEME);
  console.log("wrote", out);
})();
