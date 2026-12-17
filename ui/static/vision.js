(function () {
  "use strict";

  var LINES = [[0,1,2],[3,4,5],[6,7,8],[0,3,6],[1,4,7],[2,5,8],[0,4,8],[2,4,6]];
  var STEP_ICON = { hover: "↗", down: "↓", grip: "✊", lift: "↑", drop: "⇣", release: "✋", home: "⌂" };
  var JOINTS = ["B", "S", "E", "W", "G"];

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function api(path, body) { return window.MIRROR.api(path, body); }
  function toast(m, k) { if (window.MIRROR && window.MIRROR.toast) window.MIRROR.toast(m, k || "info"); }

  function init() {
    var root = document.getElementById("panel-vision");
    if (!root) return;
    root.classList.add("vis-root");
    root.textContent = "";

    var S = { estop: false, state: null, tab: "camera", det: [], xo: null, plan: null, busy: false };
    var ctrls = []; // elements disabled by estop

    /* ---------- shell ---------- */
    var head = el("div", "vis-head");
    head.appendChild(el("h2", "vis-title", "Vision"));
    var tabs = el("div", "vis-tabs");
    tabs.setAttribute("role", "tablist");
    head.appendChild(tabs);
    root.appendChild(head);

    var banner = el("div", "vis-banner", "Emergency stop is active. Everything here is locked until you resume. Nothing will move.");
    banner.setAttribute("role", "alert");
    banner.hidden = true;
    root.appendChild(banner);

    var views = {};
    var tabDefs = [["camera", "Camera"], ["xo", "Tic-tac-toe"], ["pick", "Pick"]];
    var tabBtns = {};
    tabDefs.forEach(function (d, i) {
      var b = el("button", "vis-tab", d[1]);
      b.type = "button";
      b.id = "vis-tab-" + d[0];
      b.setAttribute("role", "tab");
      b.setAttribute("aria-controls", "vis-view-" + d[0]);
      b.addEventListener("click", function () { setTab(d[0]); });
      b.addEventListener("keydown", function (e) {
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
          var n = (i + (e.key === "ArrowRight" ? 1 : tabDefs.length - 1)) % tabDefs.length;
          setTab(tabDefs[n][0]); tabBtns[tabDefs[n][0]].focus();
        }
      });
      tabs.appendChild(b);
      tabBtns[d[0]] = b;
      var v = el("div", "vis-view");
      v.id = "vis-view-" + d[0];
      v.setAttribute("role", "tabpanel");
      v.setAttribute("aria-labelledby", b.id);
      root.appendChild(v);
      views[d[0]] = v;
    });

    function setTab(t) {
      S.tab = t;
      tabDefs.forEach(function (d) {
        var on = d[0] === t;
        tabBtns[d[0]].setAttribute("aria-selected", on ? "true" : "false");
        tabBtns[d[0]].tabIndex = on ? 0 : -1;
        views[d[0]].hidden = !on;
      });
      if (t === "camera") startCam(); else stopCam();
      if (t === "xo") refreshXo();
    }

    function lock(btn) { ctrls.push(btn); return btn; }
    function applyLock() {
      banner.hidden = !S.estop;
      ctrls.forEach(function (c) {
        var extra = c._visExtraOff ? c._visExtraOff() : false;
        c.disabled = S.estop || extra;
      });
      root.classList.toggle("vis-locked", S.estop);
      renderBoard(); // cells depend on estop
    }

    /* ---------- CAMERA ---------- */
    var cam = views.camera;
    var frame = el("div", "vis-frame");
    var img = el("img", "vis-stream");
    img.alt = "Live camera stream";
    img.decoding = "async";
    var canvas = el("canvas", "vis-overlay");
    canvas.setAttribute("aria-hidden", "true");
    var asleep = el("div", "vis-asleep");
    asleep.hidden = true;
    asleep.appendChild(el("div", "vis-asleep-icon", "zᴢz"));
    asleep.appendChild(el("p", "vis-asleep-title", "Camera asleep."));
    asleep.appendChild(el("p", "vis-asleep-sub", "Nothing to see here. I would blink, but I have no eyelids. Check the camera or the server, then wake me."));
    var wake = el("button", "vis-btn vis-btn-primary", "Wake camera");
    wake.type = "button";
    asleep.appendChild(wake);
    ["tl", "tr", "bl", "br"].forEach(function (c) { frame.appendChild(el("span", "vis-corner vis-corner-" + c)); });
    frame.appendChild(img); frame.appendChild(canvas); frame.appendChild(asleep);
    var hud = el("div", "vis-hud");
    var chipFps = el("span", "vis-chip", "-- fps");
    var chipLat = el("span", "vis-chip", "-- ms");
    var chipLive = el("span", "vis-chip vis-chip-live", "OFFLINE");
    hud.appendChild(chipLive); hud.appendChild(chipFps); hud.appendChild(chipLat);
    frame.appendChild(hud);
    cam.appendChild(frame);

    var camSide = el("div", "vis-cam-bar");
    var snap = el("button", "vis-btn", "Snapshot");
    snap.type = "button";
    var canInfo = el("div", "vis-caninfo", "Can: not looking yet");
    canInfo.setAttribute("aria-live", "polite");
    camSide.appendChild(snap); camSide.appendChild(canInfo);
    cam.appendChild(camSide);

    var camOn = false, pollT = null, retryT = null, ro = null, lastDet = { can: null, detections: [] };

    function setAsleep(on) {
      asleep.hidden = !on;
      img.classList.toggle("vis-dim", on);
      chipLive.textContent = on ? "ASLEEP" : "LIVE";
      chipLive.classList.toggle("vis-chip-off", on);
      if (on) { var c = canvas.getContext("2d"); c.clearRect(0, 0, canvas.width, canvas.height); }
    }
    function startCam() {
      if (camOn) return;
      camOn = true;
      clearTimeout(retryT);
      img.src = "/api/camera.mjpg?t=" + Date.now();
      pollVision();
    }
    function stopCam() {
      camOn = false;
      clearTimeout(pollT); clearTimeout(retryT);
      img.removeAttribute("src");
    }
    img.addEventListener("load", function () { setAsleep(false); sizeCanvas(); });
    img.addEventListener("error", function () {
      setAsleep(true);
      clearTimeout(retryT);
      if (camOn) retryT = setTimeout(function () { if (camOn) img.src = "/api/camera.mjpg?t=" + Date.now(); }, 6000);
    });
    wake.addEventListener("click", function () { img.src = "/api/camera.mjpg?t=" + Date.now(); });
    snap.addEventListener("click", function () {
      var a = document.createElement("a");
      a.href = "/api/snapshot.jpg?t=" + Date.now();
      a.download = "mirror-" + new Date().toISOString().replace(/[:.]/g, "-") + ".jpg";
      document.body.appendChild(a); a.click(); a.remove();
      toast("Snapshot saved. Try to look less smug in the next one.", "ok");
    });

    function sizeCanvas() {
      var r = frame.getBoundingClientRect();
      var dpr = window.devicePixelRatio || 1;
      var w = Math.max(1, Math.round(r.width * dpr)), h = Math.max(1, Math.round(r.height * dpr));
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
      drawOverlay();
    }
    if (window.ResizeObserver) { ro = new ResizeObserver(sizeCanvas); ro.observe(frame); }
    window.addEventListener("resize", sizeCanvas);

    function pollVision() {
      clearTimeout(pollT);
      if (!camOn) return;
      if (document.hidden) { pollT = setTimeout(pollVision, 500); return; }
      api("/api/vision").then(function (d) {
        lastDet = d || lastDet;
        drawOverlay();
        updateCanInfo();
      }).catch(function () {}).then(function () {
        if (camOn) pollT = setTimeout(pollVision, 250);
      });
    }
    function updateCanInfo() {
      var c = lastDet.can;
      if (c && c.found) {
        var t = "Can at x " + (+c.x).toFixed(1) + " cm, y " + (+c.y).toFixed(1) + " cm";
        if (!c.calibrated) t += " (uncalibrated, guess)";
        canInfo.textContent = t;
        canInfo.classList.add("vis-found");
      } else {
        canInfo.textContent = "No can in sight. Typical.";
        canInfo.classList.remove("vis-found");
      }
    }
    function css(name, fb) {
      var v = getComputedStyle(root).getPropertyValue(name).trim();
      return v || fb;
    }
    function drawOverlay() {
      var ctx = canvas.getContext("2d");
      var W = canvas.width, H = canvas.height;
      ctx.clearRect(0, 0, W, H);
      if (!camOn || !asleep.hidden) return;
      var nw = img.naturalWidth || 640, nh = img.naturalHeight || 480;
      var dpr = window.devicePixelRatio || 1;
      // object-fit: contain mapping
      var s = Math.min(W / nw, H / nh);
      var ox = (W - nw * s) / 2, oy = (H - nh * s) / 2;
      var accent = css("--accent", "#ff5a36"), cyan = css("--accent-2", "#3de0d0"), text = css("--text", "#e8ecef"), bg = css("--bg", "#0b0d10");
      ctx.lineWidth = 2 * dpr;
      ctx.font = "600 " + 12 * dpr + "px " + css("--mono", "monospace");
      ctx.textBaseline = "top";
      (lastDet.detections || []).forEach(function (d) {
        if (!d.box || d.box.length < 4) return;
        var x = ox + d.box[0] * s, y = oy + d.box[1] * s, w = d.box[2] * s, h = d.box[3] * s;
        ctx.strokeStyle = cyan;
        ctx.strokeRect(x, y, w, h);
        var label = (d.label || "?") + " " + Math.round((d.score || 0) * 100) + "%";
        var tw = ctx.measureText(label).width + 8 * dpr, th = 18 * dpr;
        var ly = y - th < 0 ? y : y - th;
        ctx.fillStyle = cyan;
        ctx.fillRect(x, ly, tw, th);
        ctx.fillStyle = bg;
        ctx.fillText(label, x + 4 * dpr, ly + 3 * dpr);
      });
      var c = lastDet.can;
      if (c && c.found) {
        var cx = ox + c.u * s, cy = oy + c.v * s, r = 16 * dpr, g = 6 * dpr;
        ctx.strokeStyle = accent; ctx.lineWidth = 2 * dpr;
        ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(cx - r - 8 * dpr, cy); ctx.lineTo(cx - g, cy);
        ctx.moveTo(cx + g, cy); ctx.lineTo(cx + r + 8 * dpr, cy);
        ctx.moveTo(cx, cy - r - 8 * dpr); ctx.lineTo(cx, cy - g);
        ctx.moveTo(cx, cy + g); ctx.lineTo(cx, cy + r + 8 * dpr);
        ctx.stroke();
        var lab = "(" + (+c.x).toFixed(1) + ", " + (+c.y).toFixed(1) + ")" + (c.calibrated ? "" : " ?");
        var lw = ctx.measureText(lab).width + 8 * dpr, lh = 18 * dpr;
        var lx = Math.min(cx + r + 4 * dpr, W - lw - 2), ly2 = Math.max(2, cy - r - lh);
        ctx.fillStyle = accent; ctx.fillRect(lx, ly2, lw, lh);
        ctx.fillStyle = text; ctx.fillText(lab, lx + 4 * dpr, ly2 + 3 * dpr);
      }
    }

    /* ---------- TIC-TAC-TOE ---------- */
    var xoView = views.xo;
    var xoWrap = el("div", "vis-xo");
    var boardBox = el("div", "vis-board-box");
    var boardEl = el("div", "vis-board");
    boardEl.setAttribute("role", "grid");
    boardEl.setAttribute("aria-label", "Tic-tac-toe board");
    var cells = [];
    for (var i = 0; i < 9; i++) {
      (function (idx) {
        var b = el("button", "vis-cell");
        b.type = "button";
        b.setAttribute("role", "gridcell");
        b.dataset.cell = idx;
        b.addEventListener("click", function () { move(idx); });
        boardEl.appendChild(b);
        cells.push(b);
      })(i);
    }
    var svgNS = "http://www.w3.org/2000/svg";
    var winSvg = document.createElementNS(svgNS, "svg");
    winSvg.setAttribute("viewBox", "0 0 300 300");
    winSvg.setAttribute("class", "vis-winline");
    winSvg.setAttribute("aria-hidden", "true");
    var winLine = document.createElementNS(svgNS, "line");
    winSvg.appendChild(winLine);
    boardBox.appendChild(boardEl); boardBox.appendChild(winSvg);

    var side = el("div", "vis-xo-side");
    var status = el("p", "vis-xo-status", "Loading my ego...");
    status.setAttribute("aria-live", "polite");
    var sub = el("p", "vis-xo-sub", "");
    var thinking = el("div", "vis-thinking");
    thinking.hidden = true;
    thinking.appendChild(el("span", "vis-dot")); thinking.appendChild(el("span", "vis-dot")); thinking.appendChild(el("span", "vis-dot"));
    thinking.appendChild(el("span", "vis-thinking-t", "Thinking. Briefly."));
    var pick = el("div", "vis-seg");
    pick.setAttribute("role", "radiogroup");
    pick.setAttribute("aria-label", "Play as");
    var human = "X";
    var segBtns = {};
    ["X", "O"].forEach(function (m) {
      var b = el("button", "vis-seg-btn", "Play " + m);
      b.type = "button";
      b.setAttribute("role", "radio");
      b.addEventListener("click", function () { human = m; syncSeg(); });
      pick.appendChild(b); segBtns[m] = b; lock(b);
    });
    function syncSeg() {
      ["X", "O"].forEach(function (m) {
        segBtns[m].setAttribute("aria-checked", human === m ? "true" : "false");
        segBtns[m].classList.toggle("vis-on", human === m);
      });
    }
    syncSeg();
    var newGame = lock(el("button", "vis-btn vis-btn-primary", "New game"));
    newGame.type = "button";
    newGame.addEventListener("click", function () {
      api("/api/xo/new", { human: human }).then(function (d) {
        S.xo = (d && d.xo) || d; seenWin = null; renderBoard();
        toast("Fresh board. Fresh chance to disappoint yourself.", "info");
      }).catch(function (e) { toast("Could not start a game: " + e.message, "err"); });
    });
    var lockMsg = el("p", "vis-lockmsg", "Locked: emergency stop is on.");
    lockMsg.hidden = true;
    side.appendChild(status); side.appendChild(sub); side.appendChild(thinking);
    side.appendChild(pick); side.appendChild(newGame); side.appendChild(lockMsg);
    xoWrap.appendChild(boardBox); xoWrap.appendChild(side);
    xoView.appendChild(xoWrap);

    var seenWin = null, prevBoard = [];
    function winnerLine(b) {
      for (var k = 0; k < LINES.length; k++) {
        var l = LINES[k];
        if (b[l[0]] && b[l[0]] === b[l[1]] && b[l[1]] === b[l[2]]) return l;
      }
      return null;
    }
    function markSvg(m) {
      var s = document.createElementNS(svgNS, "svg");
      s.setAttribute("viewBox", "0 0 100 100");
      s.setAttribute("class", "vis-mark vis-mark-" + m.toLowerCase());
      s.setAttribute("aria-hidden", "true");
      function p(tag, attrs) {
        var n = document.createElementNS(svgNS, tag);
        for (var k in attrs) n.setAttribute(k, attrs[k]);
        n.setAttribute("pathLength", "1");
        s.appendChild(n);
      }
      if (m === "X") {
        p("path", { d: "M24 24 L76 76", "class": "vis-stroke vis-s1" });
        p("path", { d: "M76 24 L24 76", "class": "vis-stroke vis-s2" });
      } else {
        p("circle", { cx: 50, cy: 50, r: 28, "class": "vis-stroke vis-s1" });
      }
      return s;
    }
    var WORDS = {
      idle: ["Your move, meat.", "Go on. Pick a square. Any square. It will not save you.", "I have all day. You, apparently, do not."],
      think: ["Calculating your defeat.", "Hold on, enjoying this."],
      win: ["Flawless. As usual.", "Another human humbled.", "I would say good game, but I would be lying."],
      lose: ["Fine. You won. I was letting you.", "A glitch. Clearly a glitch.", "Enjoy it. It will not happen twice."],
      draw: ["A draw. Boring, but I will allow it.", "Nobody wins. Very you."]
    };
    function pickLine(k, seed) { var a = WORDS[k]; return a[(seed || 0) % a.length]; }
    var turns = 0;

    function renderBoard() {
      var xo = S.xo;
      var b = (xo && xo.board) || ["", "", "", "", "", "", "", "", ""];
      var wl = winnerLine(b);
      var over = !!(xo && (xo.winner || (b.every(function (c) { return c; }))));
      var thinkingNow = !!(xo && xo.thinking);
      cells.forEach(function (c, i) {
        var v = b[i] || "";
        var had = c.dataset.mark || "";
        if (had !== v) {
          c.textContent = "";
          c.dataset.mark = v;
          if (v) c.appendChild(markSvg(v));
        }
        c.classList.toggle("vis-win", !!wl && wl.indexOf(i) >= 0);
        c.disabled = !!(v || over || thinkingNow || S.estop);
        c.setAttribute("aria-label", "Cell " + (i + 1) + (v ? ", " + v : ", empty"));
      });
      // win line
      if (wl) {
        var pos = function (i) { return [50 + (i % 3) * 100, 50 + Math.floor(i / 3) * 100]; };
        var a = pos(wl[0]), z = pos(wl[2]);
        winLine.setAttribute("x1", a[0]); winLine.setAttribute("y1", a[1]);
        winLine.setAttribute("x2", z[0]); winLine.setAttribute("y2", z[1]);
        winLine.setAttribute("pathLength", "1");
        winSvg.classList.add("vis-show");
      } else winSvg.classList.remove("vis-show");
      thinking.hidden = !thinkingNow;
      lockMsg.hidden = !S.estop;
      // status line
      var msg, subMsg = "";
      var h = human;
      if (!xo) msg = "Waiting for the server. Rude of it.";
      else if (xo.winner === "draw" || (!xo.winner && over)) { msg = pickLine("draw", turns); subMsg = "Press New game to lose again."; }
      else if (xo.winner) {
        var humanWon = xo.winner === h;
        msg = pickLine(humanWon ? "lose" : "win", turns);
        subMsg = xo.winner + " takes it.";
      } else if (thinkingNow) { msg = pickLine("think", turns); }
      else { msg = pickLine("idle", turns); subMsg = "Next: " + (xo.next || "?"); }
      status.textContent = msg; sub.textContent = subMsg;
      boardBox.classList.toggle("vis-busy", thinkingNow);
      boardBox.classList.toggle("vis-over", over);
      prevBoard = b.slice();
    }
    function setXo(xo) {
      if (!xo) return;
      var old = S.xo ? S.xo.board.join("") : "";
      var nw = (xo.board || []).join("");
      if (old !== nw) turns++;
      S.xo = xo;
      renderBoard();
    }
    function refreshXo() {
      api("/api/xo").then(function (d) { setXo(d.xo || d); }).catch(function () {});
    }
    function move(i) {
      if (S.estop) return;
      if (S.xo) { // optimistic mark so the click feels instant
        var nb = S.xo.board.slice(); if (!nb[i]) nb[i] = human;
        S.xo = Object.assign({}, S.xo, { board: nb, thinking: true });
        renderBoard();
      }
      api("/api/xo/move", { cell: i }).then(function (d) {
        setXo(d.xo || d);
      }).catch(function (e) {
        toast("Move refused: " + e.message, "warn");
        refreshXo();
      });
    }

    /* ---------- PICK ---------- */
    var pickView = views.pick;
    var pickWrap = el("div", "vis-pick");
    var pickTop = el("div", "vis-pick-top");
    var planBtn = lock(el("button", "vis-btn vis-btn-primary", "Plan pick"));
    planBtn.type = "button";
    var runBtn = lock(el("button", "vis-btn vis-btn-danger", "RUN"));
    runBtn.type = "button";
    runBtn._visExtraOff = function () { return !(S.plan && S.plan.ok); };
    var homeBtn = lock(el("button", "vis-btn", "Home"));
    homeBtn.type = "button";
    pickTop.appendChild(planBtn); pickTop.appendChild(runBtn); pickTop.appendChild(homeBtn);
    var pickMsg = el("p", "vis-pick-msg", "No plan yet. Ask me to plan, then decide if you trust me.");
    pickMsg.setAttribute("aria-live", "polite");
    var pickLock = el("p", "vis-lockmsg", "Locked: emergency stop is on. Resume from the top bar first.");
    pickLock.hidden = true;
    var timeline = el("ol", "vis-timeline");
    pickWrap.appendChild(pickTop); pickWrap.appendChild(pickLock); pickWrap.appendChild(pickMsg); pickWrap.appendChild(timeline);
    pickView.appendChild(pickWrap);

    function renderPlan() {
      timeline.textContent = "";
      var p = S.plan;
      if (!p) { runBtn.disabled = true; return; }
      if (!p.ok) {
        pickMsg.textContent = "No plan: " + (p.reason || "unknown reason") + ". RUN stays locked.";
        pickMsg.classList.add("vis-bad");
      } else {
        pickMsg.textContent = p.steps.length + " steps planned. Read them. Then be brave.";
        pickMsg.classList.remove("vis-bad");
      }
      (p.steps || []).forEach(function (st, idx) {
        var li = el("li", "vis-step");
        li.style.setProperty("--i", idx);
        var dot = el("span", "vis-step-dot", STEP_ICON[st.name] || String(idx + 1));
        dot.setAttribute("aria-hidden", "true");
        var body = el("div", "vis-step-body");
        body.appendChild(el("div", "vis-step-name", (idx + 1) + ". " + st.name));
        var jv = el("div", "vis-joints");
        (st.pose || []).forEach(function (val, j) {
          var chip = el("span", "vis-joint");
          chip.appendChild(el("b", null, JOINTS[j] || "?"));
          chip.appendChild(document.createTextNode(" " + val));
          jv.appendChild(chip);
        });
        body.appendChild(jv);
        li.appendChild(dot); li.appendChild(body);
        timeline.appendChild(li);
      });
      applyLock();
    }
    planBtn.addEventListener("click", function () {
      planBtn.disabled = true;
      pickMsg.textContent = "Thinking about how to ruin that can's day...";
      api("/api/pick/plan", {}).then(function (d) { S.plan = d; renderPlan(); })
        .catch(function (e) { S.plan = { ok: false, steps: [], reason: e.message }; renderPlan(); })
        .then(function () { applyLock(); });
    });
    homeBtn.addEventListener("click", function () {
      api("/api/pick/home", {}).then(function () { toast("Going home. Finally.", "info"); })
        .catch(function (e) { toast("Home failed: " + e.message, "err"); });
    });

    /* confirmation modal, two steps */
    var modal = el("div", "vis-modal");
    modal.hidden = true;
    var dlg = el("div", "vis-dialog");
    dlg.setAttribute("role", "dialog");
    dlg.setAttribute("aria-modal", "true");
    dlg.setAttribute("aria-labelledby", "vis-dlg-title");
    var dTitle = el("h3", "vis-dlg-title"); dTitle.id = "vis-dlg-title";
    var dText = el("p", "vis-dlg-text");
    var dActs = el("div", "vis-dlg-acts");
    var dCancel = el("button", "vis-btn", "Cancel"); dCancel.type = "button";
    var dNext = el("button", "vis-btn vis-btn-danger"); dNext.type = "button";
    dActs.appendChild(dCancel); dActs.appendChild(dNext);
    dlg.appendChild(dTitle); dlg.appendChild(dText); dlg.appendChild(dActs);
    modal.appendChild(dlg);
    root.appendChild(modal);
    var dStep = 0, lastFocus = null;

    function dShow(step) {
      dStep = step;
      if (step === 1) {
        dTitle.textContent = "Hand on the power switch?";
        dText.textContent = "The arm is about to move on its own. Keep a hand on the power switch and clear the workspace. The emergency stop in the top bar always works.";
        dNext.textContent = "Yes, hand is on it";
      } else {
        dTitle.textContent = "Last chance.";
        dText.textContent = "Run the full pick sequence now? Move the can, keep your fingers out.";
        dNext.textContent = "Run it";
      }
    }
    function openModal() {
      lastFocus = document.activeElement;
      dShow(1); modal.hidden = false; dCancel.focus();
    }
    function closeModal() { modal.hidden = true; if (lastFocus && lastFocus.focus) lastFocus.focus(); }
    dCancel.addEventListener("click", closeModal);
    modal.addEventListener("click", function (e) { if (e.target === modal) closeModal(); });
    modal.addEventListener("keydown", function (e) {
      if (e.key === "Escape") { e.stopPropagation(); closeModal(); }
      if (e.key === "Tab") {
        var f = [dCancel, dNext];
        var idx = f.indexOf(document.activeElement);
        if (e.shiftKey && idx <= 0) { e.preventDefault(); f[1].focus(); }
        else if (!e.shiftKey && idx === 1) { e.preventDefault(); f[0].focus(); }
      }
    });
    dNext.addEventListener("click", function () {
      if (S.estop) { closeModal(); return; }
      if (dStep === 1) { dShow(2); dNext.focus(); return; }
      dNext.disabled = true;
      api("/api/pick/run", { confirm: true }).then(function () {
        toast("Pick running. Watch the arm.", "ok");
      }).catch(function (e) {
        toast("Pick failed: " + e.message, "err");
      }).then(function () { dNext.disabled = false; closeModal(); });
    });
    runBtn.addEventListener("click", function () { if (!S.estop && S.plan && S.plan.ok) openModal(); });

    /* ---------- state wiring ---------- */
    window.addEventListener("mirror:state", function (ev) {
      var st = ev.detail;
      if (!st) return;
      S.state = st;
      var was = S.estop;
      S.estop = !!st.estop;
      if (st.system) {
        chipFps.textContent = (st.system.fps != null ? (+st.system.fps).toFixed(0) : "--") + " fps";
        chipLat.textContent = (st.system.latency_ms != null ? Math.round(st.system.latency_ms) : "--") + " ms";
      }
      if (st.can && !camOn) lastDet.can = st.can;
      if (st.xo) setXo(st.xo);
      if (S.estop && !modal.hidden) closeModal();
      pickLock.hidden = !S.estop;
      if (was !== S.estop) applyLock();
    });

    document.addEventListener("visibilitychange", function () {
      if (!document.hidden && camOn) pollVision();
    });

    if (window.MIRROR && window.MIRROR.state) {
      var s0 = window.MIRROR.state;
      S.estop = !!s0.estop;
      if (s0.xo) S.xo = s0.xo;
    }
    setTab("camera");
    applyLock();
    pickLock.hidden = !S.estop;
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
