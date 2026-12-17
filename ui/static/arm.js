/* MIRROR-BOT Control Deck: arm panel. Owns #panel-arm. Prefix: arm- */
(function () {
  'use strict';

  var JOINTS = ['B', 'S', 'E', 'W', 'G'];
  var NAMES = { B: 'Base', S: 'Shoulder', E: 'Elbow', W: 'Wrist', G: 'Gripper' };
  var POSES = ['rest', 'up', 'fold', 'open', 'close'];
  var GESTURES = ['wave', 'nod', 'shake_no', 'bow', 'point', 'shrug', 'sulk', 'dance'];
  var GLABEL = { wave: 'Wave', nod: 'Nod', shake_no: 'Shake no', bow: 'Bow', point: 'Point', shrug: 'Shrug', sulk: 'Sulk', dance: 'Dance' };
  var ICON = { wave: 'wave', nod: 'nod', shake_no: 'shake', bow: 'bow', point: 'point', shrug: 'shrug', sulk: 'sulk', dance: 'dance' };

  /* geometry in cm */
  var L1 = 13.5, L2 = 8.5, L3 = 12, SH = 9.75, FING = 4.5, GAP_MAX = 6;
  var VIEW = { x0: -10, x1: 42, y0: -3, y1: 40 };

  var REST = { B: 90, S: 90, E: 90, W: 90, G: 60 };
  var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  var root, el = {};
  var state = null;
  var shown = Object.assign({}, REST);      /* smoothed current joints */
  var ghost = Object.assign({}, REST);      /* smoothed target joints */
  var local = Object.assign({}, REST);      /* what the sliders hold */
  var touched = {};                         /* joint -> timestamp of last user edit */
  var pending = {};                         /* joints waiting for debounced POST */
  var sendTimer = null;
  var pendingGesture = null;
  var dirty = true;
  var lastT = 0;
  var cv = {};                              /* canvas contexts and sizes */

  function clamp(v) { v = Math.round(Number(v)); if (isNaN(v)) v = 0; return Math.max(0, Math.min(180, v)); }
  function rad(d) { return d * Math.PI / 180; }
  function pad3(n) { n = Math.round(n); return (n < 10 ? '00' : n < 100 ? '0' : '') + n; }
  function css(name) { return getComputedStyle(root).getPropertyValue(name).trim() || '#888'; }
  function h(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function toast(msg, kind) {
    if (window.MIRROR && window.MIRROR.toast) window.MIRROR.toast(msg, kind || 'info');
  }
  function api(path, body) {
    if (!window.MIRROR || !window.MIRROR.api) return Promise.reject(new Error('Control deck not ready'));
    return window.MIRROR.api(path, body);
  }

  /* ---------- forward kinematics (side view) ---------- */
  function fk(j) {
    var ts = rad(j.S);
    var tf = rad(j.S - j.E);
    var tg = rad(j.S - j.E + (j.W - 90));
    var s = { x: 0, y: SH };
    var e = { x: s.x + L1 * Math.cos(ts), y: s.y + L1 * Math.sin(ts) };
    var w = { x: e.x + L2 * Math.cos(tf), y: e.y + L2 * Math.sin(tf) };
    var t = { x: w.x + L3 * Math.cos(tg), y: w.y + L3 * Math.sin(tg) };
    return { s: s, e: e, w: w, t: t, tg: tg };
  }

  /* ---------- DOM ---------- */
  function build() {
    root.textContent = '';
    root.classList.add('arm-root');

    var head = h('div', 'arm-head');
    var title = h('div', 'arm-title');
    title.appendChild(h('h2', 'arm-h', 'Arm'));
    el.mood = h('p', 'arm-mood', 'Warming up. Try not to stare.');
    title.appendChild(el.mood);
    head.appendChild(title);
    el.chips = h('div', 'arm-chips');
    el.chipPose = h('span', 'arm-chip', 'pose: rest');
    el.chipLink = h('span', 'arm-chip', 'link: sim');
    el.chipBase = h('span', 'arm-chip', 'base 90');
    el.chips.appendChild(el.chipPose);
    el.chips.appendChild(el.chipLink);
    head.appendChild(el.chips);
    root.appendChild(head);

    el.lock = h('div', 'arm-lock');
    el.lock.setAttribute('role', 'alert');
    el.lock.hidden = true;
    el.lockText = h('span', 'arm-lock-text', 'Emergency stop is active. Arm controls are locked until you resume.');
    el.resume = h('button', 'arm-btn arm-btn-resume', 'Resume');
    el.resume.type = 'button';
    el.resume.addEventListener('click', function () {
      api('/api/resume', {}).catch(function (e) { toast('Resume failed: ' + e.message, 'err'); });
    });
    el.lock.appendChild(el.lockText);
    el.lock.appendChild(el.resume);
    root.appendChild(el.lock);

    var grid = h('div', 'arm-grid');
    root.appendChild(grid);

    /* stage */
    var stage = h('div', 'arm-card arm-stage');
    var wrap = h('div', 'arm-canvas-wrap');
    el.canvas = h('canvas', 'arm-canvas');
    el.canvas.setAttribute('role', 'img');
    el.canvas.setAttribute('aria-label', 'Side view of the arm. Solid is the current pose, faint is the target.');
    wrap.appendChild(el.canvas);
    var legend = h('div', 'arm-legend');
    var l1 = h('span', 'arm-legend-item arm-legend-now', 'now');
    var l2 = h('span', 'arm-legend-item arm-legend-tgt', 'target');
    legend.appendChild(l1); legend.appendChild(l2);
    wrap.appendChild(legend);
    stage.appendChild(wrap);
    grid.appendChild(stage);

    /* side column */
    var side = h('div', 'arm-side');
    grid.appendChild(side);

    var jc = h('div', 'arm-card arm-joints');
    jc.appendChild(h('h3', 'arm-sub', 'Joints'));
    el.sliders = {};
    JOINTS.forEach(function (k) { jc.appendChild(buildSlider(k)); });
    jc.appendChild(h('p', 'arm-hint', 'Arrow keys nudge 1 degree, Shift + arrows 10. Bright mark is where the arm is, the handle is where you sent it.'));
    side.appendChild(jc);

    var pc = h('div', 'arm-card arm-poses');
    pc.appendChild(h('h3', 'arm-sub', 'Poses'));
    var prow = h('div', 'arm-btnrow');
    el.poseBtns = {};
    POSES.forEach(function (p) {
      var b = h('button', 'arm-btn arm-pose', p);
      b.type = 'button';
      b.dataset.pose = p;
      b.addEventListener('click', function () { doPose(p); });
      el.poseBtns[p] = b;
      prow.appendChild(b);
    });
    pc.appendChild(prow);
    side.appendChild(pc);

    var gc = h('div', 'arm-card arm-gestures');
    var gh = h('div', 'arm-gh');
    gh.appendChild(h('h3', 'arm-sub', 'Gestures'));
    el.gStatus = h('span', 'arm-gstatus', 'idle');
    el.gStatus.setAttribute('aria-live', 'polite');
    gh.appendChild(el.gStatus);
    gc.appendChild(gh);
    var grow = h('div', 'arm-gesture-grid');
    el.gBtns = {};
    GESTURES.forEach(function (g) {
      var b = h('button', 'arm-btn arm-gesture');
      b.type = 'button';
      b.dataset.gesture = g;
      b.dataset.icon = ICON[g];
      b.appendChild(h('span', 'arm-gicon'));
      b.appendChild(h('span', 'arm-glabel', GLABEL[g]));
      b.appendChild(h('span', 'arm-gprog'));
      b.addEventListener('click', function () { doGesture(g); });
      el.gBtns[g] = b;
      grow.appendChild(b);
    });
    gc.appendChild(grow);
    side.appendChild(gc);

    var dc = h('div', 'arm-card arm-dialcard');
    dc.appendChild(h('h3', 'arm-sub', 'Base rotation'));
    var drow = h('div', 'arm-dialrow');
    el.dial = h('canvas', 'arm-dial');
    el.dial.setAttribute('role', 'img');
    el.dial.setAttribute('aria-label', 'Top-down base rotation dial');
    drow.appendChild(el.dial);
    el.dialText = h('div', 'arm-dialtext');
    el.dialNow = h('div', 'arm-dialnum', '090');
    el.dialTgt = h('div', 'arm-dialsub', 'target 090');
    el.dialText.appendChild(el.dialNow);
    el.dialText.appendChild(el.dialTgt);
    drow.appendChild(el.dialText);
    dc.appendChild(drow);
    side.appendChild(dc);
  }

  function buildSlider(k) {
    var row = h('div', 'arm-slider');
    row.dataset.joint = k;
    var id = 'arm-s-' + k;
    var lab = h('label', 'arm-slabel');
    lab.setAttribute('for', id);
    lab.appendChild(h('span', 'arm-sk', k));
    lab.appendChild(h('span', 'arm-sn', NAMES[k]));
    row.appendChild(lab);

    var box = h('div', 'arm-sbox');
    var input = document.createElement('input');
    input.type = 'range'; input.min = 0; input.max = 180; input.step = 1; input.value = REST[k];
    input.id = id; input.className = 'arm-range';
    input.setAttribute('aria-label', NAMES[k] + ' target angle, 0 to 180 degrees');
    var mark = h('span', 'arm-cur');
    mark.setAttribute('aria-hidden', 'true');
    box.appendChild(input);
    box.appendChild(mark);
    row.appendChild(box);

    var ro = h('div', 'arm-ro');
    var now = h('span', 'arm-ro-now', '090');
    var tgt = h('span', 'arm-ro-tgt', '');
    ro.appendChild(now); ro.appendChild(tgt);
    row.appendChild(ro);

    input.addEventListener('input', function () { setJoint(k, input.value); });
    input.addEventListener('keydown', function (ev) {
      var d = 0;
      if (ev.key === 'ArrowRight' || ev.key === 'ArrowUp') d = 1;
      else if (ev.key === 'ArrowLeft' || ev.key === 'ArrowDown') d = -1;
      else if (ev.key === 'PageUp') d = 10;
      else if (ev.key === 'PageDown') d = -10;
      if (!d) return;
      if (ev.shiftKey && Math.abs(d) === 1) d *= 10;
      ev.preventDefault();
      setJoint(k, clamp(local[k] + d));
    });
    el.sliders[k] = { row: row, input: input, mark: mark, now: now, tgt: tgt };
    return row;
  }

  /* ---------- actions ---------- */
  function locked() { return !!(state && state.estop); }

  function setJoint(k, v) {
    if (locked()) return;
    v = clamp(v);
    local[k] = v;
    touched[k] = performance.now();
    pending[k] = v;
    el.sliders[k].input.value = v;
    paintSliders();
    dirty = true;
    clearTimeout(sendTimer);
    sendTimer = setTimeout(flush, 90);
  }

  function flush() {
    sendTimer = null;
    var body = pending; pending = {};
    if (!Object.keys(body).length) return;
    api('/api/arm/joints', body).then(function (s) {
      if (s && s.joints) onState(s);
    }).catch(function (e) { toast('Arm command failed: ' + e.message, 'err'); });
  }

  function doPose(p) {
    if (locked()) return;
    el.poseBtns[p].classList.add('arm-busy');
    api('/api/arm/pose', { name: p }).then(function () {
      toast(p === 'rest' ? 'Back to the L shape. Boring but safe.' : 'Pose: ' + p, 'info');
    }).catch(function (e) { toast('Pose failed: ' + e.message, 'err'); })
      .then(function () { el.poseBtns[p].classList.remove('arm-busy'); });
  }

  function doGesture(g) {
    if (locked() || (state && state.gesture)) return;
    pendingGesture = g;
    paintGestures();
    setTimeout(function () {
      if (pendingGesture === g) { pendingGesture = null; paintGestures(); }
    }, 2500);
    api('/api/arm/gesture', { name: g }).catch(function (e) {
      pendingGesture = null;
      paintGestures();
      toast('Gesture failed: ' + e.message, 'err');
    });
  }

  /* ---------- state handling ---------- */
  function onState(s) {
    if (!s || !s.joints) return;
    state = s;
    var now = performance.now();
    JOINTS.forEach(function (k) {
      var recent = touched[k] && now - touched[k] < 700;
      if (!recent && s.target && typeof s.target[k] === 'number') {
        local[k] = clamp(s.target[k]);
      }
    });
    if (pendingGesture && s.gesture) pendingGesture = null;
    paintAll();
    dirty = true;
    startLoop();
  }

  function paintAll() {
    paintSliders();
    paintPoses();
    paintGestures();
    paintHead();
  }

  function paintSliders() {
    var s = state || { joints: REST, target: REST };
    var isLocked = locked();
    JOINTS.forEach(function (k) {
      var o = el.sliders[k];
      var cur = typeof s.joints[k] === 'number' ? s.joints[k] : REST[k];
      var tg = local[k];
      o.input.value = tg;
      o.input.disabled = isLocked;
      o.row.style.setProperty('--cur', (cur / 180).toFixed(4));
      o.row.style.setProperty('--tgt', (tg / 180).toFixed(4));
      o.now.textContent = pad3(cur);
      var diff = Math.abs(cur - tg) >= 1;
      o.tgt.textContent = diff ? '→ ' + pad3(tg) : '';
      o.row.classList.toggle('arm-moving', diff);
      o.input.setAttribute('aria-valuetext', cur + ' degrees now, target ' + tg);
    });
  }

  function paintPoses() {
    var s = state || {};
    var off = locked() || !!s.gesture;
    POSES.forEach(function (p) {
      var b = el.poseBtns[p];
      b.disabled = off;
      b.classList.toggle('arm-active', s.pose === p);
      b.setAttribute('aria-pressed', s.pose === p ? 'true' : 'false');
    });
  }

  function paintGestures() {
    var s = state || {};
    var active = s.gesture || null;
    var busy = !!active || !!pendingGesture;
    var isLocked = locked();
    GESTURES.forEach(function (g) {
      var b = el.gBtns[g];
      var me = active === g || (!active && pendingGesture === g);
      b.disabled = isLocked || busy;
      b.classList.toggle('arm-playing', me);
      b.setAttribute('aria-busy', me ? 'true' : 'false');
    });
    if (active) el.gStatus.textContent = 'playing ' + (GLABEL[active] || active).toLowerCase();
    else if (pendingGesture) el.gStatus.textContent = 'starting…';
    else el.gStatus.textContent = 'idle';
    el.gStatus.classList.toggle('arm-on', busy);
  }

  var idleLines = [
    'Standing here looking gorgeous. Give me something to do.',
    'Idle. Judging you quietly.',
    'Awaiting orders. Make them interesting.'
  ];
  var idleIdx = 0, idleAt = 0;

  function paintHead() {
    var s = state;
    if (!s) return;
    el.lock.hidden = !s.estop;
    el.root_estop = s.estop;
    root.classList.toggle('arm-estop', !!s.estop);
    el.chipPose.textContent = 'pose: ' + (s.pose || 'custom');
    el.chipLink.textContent = 'link: ' + (s.link || (s.mode === 'sim' ? 'sim' : 'ok'));
    el.chipLink.classList.toggle('arm-bad', s.link === 'lost');
    el.chipBase.textContent = 'base ' + Math.round(s.joints.B);
    var msg;
    if (s.estop) msg = 'Emergency stop is active. The arm will not move.';
    else if (s.link === 'lost') msg = 'Link to the arm is lost. Commands are not reaching it. Check the USB cable.';
    else if (s.gesture) msg = 'Performing ' + (GLABEL[s.gesture] || s.gesture).toLowerCase() + '. Do not interrupt the artist.';
    else if (moving(s)) msg = 'Moving to target.';
    else {
      var t = Date.now();
      if (t - idleAt > 12000) { idleIdx = (idleIdx + 1) % idleLines.length; idleAt = t; }
      msg = s.pose === 'rest' ? idleLines[idleIdx] : 'Holding position: ' + (s.pose || 'custom') + '.';
    }
    el.mood.textContent = msg;
    el.mood.classList.toggle('arm-mood-warn', !!s.estop || s.link === 'lost');
  }

  function moving(s) {
    return JOINTS.some(function (k) { return Math.abs((s.joints[k] || 0) - (s.target[k] || 0)) >= 1; });
  }

  /* ---------- canvas ---------- */
  function fit(canvas) {
    var r = canvas.getBoundingClientRect();
    var dpr = window.devicePixelRatio || 1;
    var w = Math.max(1, Math.round(r.width * dpr));
    var hh = Math.max(1, Math.round(r.height * dpr));
    if (canvas.width !== w || canvas.height !== hh) { canvas.width = w; canvas.height = hh; }
    return { w: r.width, h: r.height, dpr: dpr };
  }

  function drawStage() {
    var c = el.canvas, size = fit(c), ctx = c.getContext('2d');
    var W = size.w, H = size.h;
    ctx.setTransform(size.dpr, 0, 0, size.dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    if (W < 4 || H < 4) return;

    var vw = VIEW.x1 - VIEW.x0, vh = VIEW.y1 - VIEW.y0;
    var sc = Math.min(W / vw, H / vh);
    var ox = (W - vw * sc) / 2 - VIEW.x0 * sc;
    var oy = (H + vh * sc) / 2 + VIEW.y0 * sc;
    function X(x) { return ox + x * sc; }
    function Y(y) { return oy - y * sc; }

    var cText = css('--text'), cMuted = css('--muted'), cLine = css('--line'),
      cAcc = css('--accent'), cAcc2 = css('--accent-2'), cSurf2 = css('--surface-2'), cErr = css('--err');
    var estop = locked();

    /* grid, 5 cm */
    ctx.lineWidth = 1;
    ctx.strokeStyle = cLine;
    ctx.globalAlpha = 0.45;
    ctx.beginPath();
    for (var gx = Math.ceil(VIEW.x0 / 5) * 5; gx <= VIEW.x1; gx += 5) { ctx.moveTo(X(gx), Y(VIEW.y0)); ctx.lineTo(X(gx), Y(VIEW.y1)); }
    for (var gy = 0; gy <= VIEW.y1; gy += 5) { ctx.moveTo(X(VIEW.x0), Y(gy)); ctx.lineTo(X(VIEW.x1), Y(gy)); }
    ctx.stroke();
    ctx.globalAlpha = 1;

    /* scale label */
    ctx.fillStyle = cMuted;
    ctx.font = '11px ' + css('--mono');
    ctx.textAlign = 'left';
    ctx.fillText('5 cm grid', X(VIEW.x0) + 8, Y(VIEW.y1) + 16);

    /* floor */
    ctx.strokeStyle = cMuted;
    ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(X(VIEW.x0), Y(0)); ctx.lineTo(X(VIEW.x1), Y(0)); ctx.stroke();

    /* ghost target first, so the live arm sits on top */
    if (!estop) drawArm(ctx, ghost, X, Y, sc, { ghost: true, color: cAcc2, text: cText, bg: cSurf2 });
    drawArm(ctx, shown, X, Y, sc, { ghost: false, color: estop ? cErr : cAcc, text: cText, bg: cSurf2, glow: !estop, muted: cMuted });
  }

  function link(ctx, a, b, wcm, sc, X, Y) {
    ctx.lineWidth = wcm * sc;
    ctx.lineCap = 'round';
    ctx.beginPath(); ctx.moveTo(X(a.x), Y(a.y)); ctx.lineTo(X(b.x), Y(b.y)); ctx.stroke();
  }

  function drawArm(ctx, j, X, Y, sc, o) {
    var p = fk(j);
    ctx.save();
    if (o.ghost) {
      ctx.globalAlpha = 0.38;
      ctx.setLineDash([6, 5]);
      ctx.strokeStyle = o.color;
      ctx.fillStyle = o.color;
      ctx.lineWidth = 2;
      /* skeleton outline: thin dashed links + small joint rings + fingers */
      ctx.beginPath();
      ctx.moveTo(X(p.s.x), Y(p.s.y)); ctx.lineTo(X(p.e.x), Y(p.e.y));
      ctx.lineTo(X(p.w.x), Y(p.w.y)); ctx.lineTo(X(p.t.x), Y(p.t.y));
      ctx.stroke();
      ctx.setLineDash([]);
      [p.s, p.e, p.w].forEach(function (q) {
        ctx.beginPath(); ctx.arc(X(q.x), Y(q.y), 0.9 * sc, 0, 7); ctx.stroke();
      });
      drawFingers(ctx, p, j.G, X, Y, sc, true);
      ctx.restore();
      return;
    }

    /* base column and turntable */
    var bw = 6;
    ctx.fillStyle = o.bg;
    ctx.strokeStyle = o.muted;
    ctx.lineWidth = 1.5;
    roundRect(ctx, X(-bw / 2), Y(SH - 1.5), bw * sc, (SH - 1.5) * sc, 0.8 * sc);
    ctx.fill(); ctx.stroke();
    roundRect(ctx, X(-bw / 2 - 1.5), Y(1.2), (bw + 3) * sc, 1.2 * sc, 0.4 * sc);
    ctx.fill(); ctx.stroke();
    ctx.strokeStyle = o.muted; ctx.globalAlpha = 0.5;
    ctx.beginPath(); ctx.moveTo(X(-bw / 2 + 0.6), Y(4.5)); ctx.lineTo(X(bw / 2 - 0.6), Y(4.5)); ctx.stroke();
    ctx.globalAlpha = 1;

    /* links: dark outline then coloured body */
    var hubs = [[p.s, p.e, 3.2], [p.e, p.w, 2.8], [p.w, p.t, 2.2]];
    hubs.forEach(function (l) {
      ctx.strokeStyle = o.bg; link(ctx, l[0], l[1], l[2] + 0.9, sc, X, Y);
    });
    if (o.glow) { ctx.shadowColor = o.color; ctx.shadowBlur = 14; }
    hubs.forEach(function (l, i) {
      ctx.strokeStyle = o.color; ctx.globalAlpha = 0.55 + i * 0.1;
      link(ctx, l[0], l[1], l[2] * 0.55, sc, X, Y);
    });
    ctx.globalAlpha = 1; ctx.shadowBlur = 0;

    drawFingers(ctx, p, j.G, X, Y, sc, false, o);

    /* glowing joints */
    [p.s, p.e, p.w].forEach(function (q, i) {
      var r = (i === 0 ? 1.9 : 1.5) * sc;
      ctx.shadowColor = o.color; ctx.shadowBlur = o.glow ? 16 : 0;
      ctx.fillStyle = o.bg; ctx.strokeStyle = o.color; ctx.lineWidth = 2.5;
      ctx.beginPath(); ctx.arc(X(q.x), Y(q.y), r, 0, 7); ctx.fill(); ctx.stroke();
      ctx.shadowBlur = 0;
      ctx.fillStyle = o.color;
      ctx.beginPath(); ctx.arc(X(q.x), Y(q.y), r * 0.38, 0, 7); ctx.fill();
    });

    /* joint labels with angles */
    ctx.font = '600 11px ' + css('--mono');
    ctx.fillStyle = o.text; ctx.textAlign = 'left';
    var labels = [['S', p.s, j.S, -1], ['E', p.e, j.E, 1], ['W', p.w, j.W, 1]];
    labels.forEach(function (l) {
      ctx.fillText(l[0] + ' ' + Math.round(l[2]), X(l[1].x) + 2.4 * sc, Y(l[1].y) + (l[3] > 0 ? -2.2 * sc : 3.4 * sc));
    });
    ctx.fillText('G ' + Math.round(j.G), X(p.t.x) + 1.5 * sc, Y(p.t.y) - 1.5 * sc);
    ctx.restore();
  }

  function drawFingers(ctx, p, G, X, Y, sc, ghostMode, o) {
    var dx = Math.cos(p.tg), dy = Math.sin(p.tg);
    var nx = -dy, ny = dx;
    var gap = (G / 180) * GAP_MAX;           /* distance between the two finger tips */
    var base = { x: p.t.x - dx * 0.0, y: p.t.y - dy * 0.0 };
    /* palm bar across the wrist end of the gripper */
    var halfW = Math.max(gap, 1.6) / 2 + 0.6;
    var a = { x: p.t.x + nx * halfW, y: p.t.y + ny * halfW };
    var b = { x: p.t.x - nx * halfW, y: p.t.y - ny * halfW };
    var fa = { x: a.x + dx * FING, y: a.y + dy * FING };
    var fb = { x: b.x + dx * FING, y: b.y + dy * FING };
    ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    if (ghostMode) {
      ctx.setLineDash([]);
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(X(fa.x), Y(fa.y)); ctx.lineTo(X(a.x), Y(a.y)); ctx.lineTo(X(b.x), Y(b.y)); ctx.lineTo(X(fb.x), Y(fb.y));
      ctx.stroke();
      return;
    }
    ctx.strokeStyle = o.bg; ctx.lineWidth = 1.9 * sc;
    ctx.beginPath();
    ctx.moveTo(X(fa.x), Y(fa.y)); ctx.lineTo(X(a.x), Y(a.y)); ctx.lineTo(X(b.x), Y(b.y)); ctx.lineTo(X(fb.x), Y(fb.y));
    ctx.stroke();
    ctx.strokeStyle = o.color; ctx.lineWidth = 0.9 * sc;
    if (o.glow) { ctx.shadowColor = o.color; ctx.shadowBlur = 10; }
    ctx.beginPath();
    ctx.moveTo(X(fa.x), Y(fa.y)); ctx.lineTo(X(a.x), Y(a.y)); ctx.lineTo(X(b.x), Y(b.y)); ctx.lineTo(X(fb.x), Y(fb.y));
    ctx.stroke();
    ctx.shadowBlur = 0;
    void base;
  }

  function roundRect(ctx, x, y, w, hh, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + hh, r);
    ctx.arcTo(x + w, y + hh, x, y + hh, r);
    ctx.arcTo(x, y + hh, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }

  function drawDial() {
    var c = el.dial, size = fit(c), ctx = c.getContext('2d');
    var W = size.w, H = size.h;
    ctx.setTransform(size.dpr, 0, 0, size.dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    if (W < 4) return;
    var cx = W / 2, cy = H / 2, R = Math.min(W, H) / 2 - 6;
    var cLine = css('--line'), cMuted = css('--muted'), cAcc = css('--accent'), cAcc2 = css('--accent-2'), cSurf2 = css('--surface-2');
    /* B=90 points up the screen, 0 left, 180 right */
    function ang(b) { return rad(b - 90); }
    function pt(b, r) { var a = ang(b); return [cx + Math.sin(a) * r, cy - Math.cos(a) * r]; }

    ctx.fillStyle = cSurf2; ctx.strokeStyle = cLine; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.arc(cx, cy, R, 0, 7); ctx.fill(); ctx.stroke();

    /* reachable half: 0..180 */
    ctx.strokeStyle = cMuted; ctx.lineWidth = 2; ctx.globalAlpha = 0.6;
    ctx.beginPath(); ctx.arc(cx, cy, R - 4, rad(-180), rad(0)); ctx.stroke();
    ctx.globalAlpha = 1;
    ctx.lineWidth = 1;
    for (var b = 0; b <= 180; b += 30) {
      var a1 = pt(b, R - 4), a2 = pt(b, R - (b % 90 === 0 ? 14 : 9));
      ctx.strokeStyle = cMuted;
      ctx.beginPath(); ctx.moveTo(a1[0], a1[1]); ctx.lineTo(a2[0], a2[1]); ctx.stroke();
    }
    ctx.fillStyle = cMuted; ctx.font = '10px ' + css('--mono'); ctx.textAlign = 'center';
    ctx.fillText('0', pt(0, R - 22)[0], pt(0, R - 22)[1] + 4);
    ctx.fillText('90', pt(90, R - 24)[0], pt(90, R - 24)[1] + 4);
    ctx.fillText('180', pt(180, R - 24)[0], pt(180, R - 24)[1] + 4);

    /* target needle (dashed) */
    var t = pt(ghost.B, R - 10);
    ctx.strokeStyle = cAcc2; ctx.globalAlpha = 0.6; ctx.lineWidth = 2; ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(t[0], t[1]); ctx.stroke();
    ctx.setLineDash([]); ctx.globalAlpha = 1;

    /* current needle */
    var n = pt(shown.B, R - 8);
    ctx.strokeStyle = locked() ? css('--err') : cAcc; ctx.lineWidth = 3.5; ctx.lineCap = 'round';
    ctx.shadowColor = ctx.strokeStyle; ctx.shadowBlur = locked() ? 0 : 10;
    ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(n[0], n[1]); ctx.stroke();
    ctx.shadowBlur = 0;
    ctx.fillStyle = cSurf2; ctx.strokeStyle = ctx.strokeStyle; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(cx, cy, 5, 0, 7); ctx.fill(); ctx.stroke();

    el.dialNow.textContent = pad3(shown.B);
    el.dialTgt.textContent = 'target ' + pad3(ghost.B);
  }

  /* ---------- animation loop ---------- */
  var raf = 0;
  function startLoop() { if (!raf) { lastT = performance.now(); raf = requestAnimationFrame(tick); } }

  function tick(now) {
    raf = 0;
    var dt = Math.min(0.1, Math.max(0.001, (now - lastT) / 1000));
    lastT = now;
    var moving = false;
    var s = state;
    var tgtJoints = {}, curJoints = {};
    JOINTS.forEach(function (k) {
      curJoints[k] = s && s.joints ? s.joints[k] : REST[k];
      /* ghost follows what the user is holding on the sliders, otherwise the server target */
      tgtJoints[k] = (touched[k] && now - touched[k] < 700) ? local[k] : (s && s.target ? s.target[k] : curJoints[k]);
    });
    var f = reduceMotion ? 1 : 1 - Math.exp(-dt * 14);
    JOINTS.forEach(function (k) {
      var d1 = curJoints[k] - shown[k];
      if (Math.abs(d1) < 0.02) shown[k] = curJoints[k]; else { shown[k] += d1 * f; moving = true; }
      var d2 = tgtJoints[k] - ghost[k];
      if (Math.abs(d2) < 0.02) ghost[k] = tgtJoints[k]; else { ghost[k] += d2 * f; moving = true; }
    });
    if (moving || dirty) {
      drawStage();
      drawDial();
      dirty = false;
    }
    if (moving || (touched && Object.keys(touched).some(function (k) { return now - touched[k] < 800; }))) {
      raf = requestAnimationFrame(tick);
    }
  }

  /* ---------- init ---------- */
  function init() {
    root = document.getElementById('panel-arm');
    if (!root) return;
    build();
    window.addEventListener('mirror:state', function (ev) { onState(ev.detail); });
    window.addEventListener('resize', function () { dirty = true; startLoop(); });
    if (window.ResizeObserver) {
      new ResizeObserver(function () { dirty = true; startLoop(); }).observe(el.canvas);
    }
    document.addEventListener('visibilitychange', function () { dirty = true; startLoop(); });
    if (window.MIRROR && window.MIRROR.state && window.MIRROR.state.joints) onState(window.MIRROR.state);
    else { paintAll(); }
    dirty = true;
    startLoop();
    /* first API state may arrive before layout settles, redraw once */
    setTimeout(function () { dirty = true; startLoop(); }, 250);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
