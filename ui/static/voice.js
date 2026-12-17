(function () {
  'use strict';

  var CHIPS = [
    ['Wave', 'wave'], ['Nod', 'nod'], ['Hold the can', 'hold the can'],
    ['Let go', 'let go'], ['Dance', 'dance'], ['Shrug', 'shrug']
  ];
  var MAX_MSGS = 200, MAX_LOGS = 300, BARS = 48;
  var SVGNS = 'http://www.w3.org/2000/svg';

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function clock(t) {
    var d = t ? new Date(t * 1000) : new Date();
    return d.toLocaleTimeString([], { hour12: false });
  }
  function api(path, body) {
    if (window.MIRROR && window.MIRROR.api) return window.MIRROR.api(path, body);
    return Promise.reject(new Error('Control deck core not loaded'));
  }
  function toast(msg, kind) {
    if (window.MIRROR && window.MIRROR.toast) window.MIRROR.toast(msg, kind || 'info');
  }

  function init() {
    var root = document.getElementById('panel-voice');
    if (!root) return;
    root.textContent = '';
    var reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    // ---- layout ----
    var card = el('div', 'voc-card');
    var head = el('div', 'voc-head');
    var title = el('h2', 'voc-title', 'Voice');
    var badge = el('span', 'voc-badge', 'idle');
    head.append(title, badge);

    var transcript = el('div', 'voc-transcript');
    transcript.setAttribute('role', 'log');
    transcript.setAttribute('aria-live', 'polite');
    transcript.tabIndex = 0;
    transcript.setAttribute('aria-label', 'Conversation with MIRROR');
    var empty = el('p', 'voc-empty', 'Silence. Riveting. Say something, human, or poke a chip below.');
    transcript.appendChild(empty);
    var jump = el('button', 'voc-jump', 'Jump to latest');
    jump.type = 'button';
    jump.hidden = true;
    var tWrap = el('div', 'voc-twrap');
    tWrap.append(transcript, jump);

    var chips = el('div', 'voc-chips');
    chips.setAttribute('role', 'group');
    chips.setAttribute('aria-label', 'Quick commands');
    CHIPS.forEach(function (c) {
      var b = el('button', 'voc-chip', c[0]);
      b.type = 'button';
      b.addEventListener('click', function () { say(c[1]); });
      chips.appendChild(b);
    });

    // orb + ring
    var orbWrap = el('div', 'voc-orbwrap');
    var ring = document.createElementNS(SVGNS, 'svg');
    ring.setAttribute('class', 'voc-ring');
    ring.setAttribute('viewBox', '-60 -60 120 120');
    ring.setAttribute('aria-hidden', 'true');
    var bars = [];
    for (var i = 0; i < BARS; i++) {
      var ln = document.createElementNS(SVGNS, 'line');
      ln.setAttribute('class', 'voc-bar');
      ring.appendChild(ln);
      bars.push(ln);
    }
    var orb = el('button', 'voc-orb');
    orb.type = 'button';
    orb.setAttribute('aria-pressed', 'false');
    orb.setAttribute('aria-label', 'Push to talk. Hold to listen. Space also works.');
    var orbIcon = el('span', 'voc-orb-icon', 'HOLD');
    var orbSub = el('span', 'voc-orb-sub', 'to talk');
    orb.append(orbIcon, orbSub);
    orbWrap.append(ring, orb);

    var form = el('form', 'voc-form');
    var input = el('input', 'voc-input');
    input.type = 'text';
    input.placeholder = 'Type something for MIRROR to judge...';
    input.autocomplete = 'off';
    input.setAttribute('aria-label', 'Message to MIRROR');
    var send = el('button', 'voc-send', 'Send');
    send.type = 'submit';
    form.append(input, send);

    var controls = el('div', 'voc-controls');
    var side = el('div', 'voc-side');
    side.append(form, chips);
    controls.append(orbWrap, side);

    // console
    var con = el('details', 'voc-console');
    con.open = false;
    var sum = el('summary', 'voc-console-sum');
    var sumTxt = el('span', null, 'Console');
    var sumCount = el('span', 'voc-console-count', '0');
    sum.append(sumTxt, sumCount);
    var conBody = el('div', 'voc-console-body');
    conBody.setAttribute('role', 'log');
    conBody.tabIndex = 0;
    conBody.setAttribute('aria-label', 'Live robot log');
    var conEmpty = el('p', 'voc-empty', 'No logs yet. The robot is being suspiciously well behaved.');
    conBody.appendChild(conEmpty);
    con.append(sum, conBody);

    card.append(head, tWrap, controls, con);
    root.appendChild(card);

    // ---- scrolling helpers ----
    function nearBottom(n) { return n.scrollHeight - n.scrollTop - n.clientHeight < 40; }
    function scrollEnd(n) { n.scrollTop = n.scrollHeight; }
    transcript.addEventListener('scroll', function () { jump.hidden = nearBottom(transcript); });
    jump.addEventListener('click', function () { scrollEnd(transcript); jump.hidden = true; transcript.focus({ preventScroll: true }); });

    // ---- transcript ----
    var msgCount = 0;
    function addMsg(who, text, cls) {
      if (!text) return;
      if (empty.parentNode) empty.remove();
      var stick = nearBottom(transcript);
      var m = el('div', 'voc-msg voc-msg-' + who + (cls ? ' ' + cls : ''));
      var meta = el('div', 'voc-meta', (who === 'you' ? 'YOU' : 'MIRROR') + ' · ' + clock());
      var bub = el('div', 'voc-bubble', text);
      m.append(meta, bub);
      transcript.appendChild(m);
      msgCount++;
      while (transcript.children.length > MAX_MSGS) transcript.removeChild(transcript.firstChild);
      if (stick) scrollEnd(transcript); else jump.hidden = false;
      return m;
    }

    var lastHeard = '', lastReply = '', pending = false;
    function say(text) {
      text = (text || '').trim();
      if (!text || pending) return;
      pending = true;
      send.disabled = true;
      addMsg('you', text);
      var thinking = addMsg('bot', 'thinking...', 'voc-thinking');
      api('/api/voice/say', { text: text }).then(function (r) {
        var reply = (r && r.reply) || '...';
        lastReply = reply;
        if (thinking) { thinking.classList.remove('voc-thinking'); thinking.lastChild.textContent = reply; }
      }).catch(function (e) {
        if (thinking) {
          thinking.classList.remove('voc-thinking');
          thinking.classList.add('voc-msg-err');
          thinking.lastChild.textContent = 'Could not reach the robot: ' + e.message;
        }
        toast('Voice command failed: ' + e.message, 'err');
      }).then(function () {
        pending = false;
        send.disabled = false;
        scrollIfStuck();
      });
    }
    function scrollIfStuck() { if (nearBottom(transcript)) scrollEnd(transcript); }

    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var v = input.value;
      input.value = '';
      say(v);
    });

    // ---- push to talk ----
    var listening = false, held = false, serverListening = false;
    function setListen(on) {
      if (listening === on) return;
      listening = on;
      orb.classList.toggle('voc-on', on);
      orb.setAttribute('aria-pressed', on ? 'true' : 'false');
      orbIcon.textContent = on ? 'LIVE' : 'HOLD';
      orbSub.textContent = on ? 'listening' : 'to talk';
      updateBadge();
      api('/api/voice/listen', { on: on }).catch(function (e) {
        toast('Mic switch failed: ' + e.message, 'warn');
        listening = false;
        orb.classList.remove('voc-on');
        orb.setAttribute('aria-pressed', 'false');
        orbIcon.textContent = 'HOLD';
        orbSub.textContent = 'to talk';
        updateBadge();
      });
    }
    function updateBadge() {
      var on = listening || serverListening;
      badge.textContent = on ? 'listening' : 'idle';
      badge.classList.toggle('voc-badge-on', on);
    }
    orb.addEventListener('pointerdown', function (ev) {
      if (ev.button !== undefined && ev.button !== 0) return;
      ev.preventDefault();
      try { orb.setPointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
      held = true;
      setListen(true);
    });
    function release() { if (held) { held = false; setListen(false); } }
    orb.addEventListener('pointerup', release);
    orb.addEventListener('pointercancel', release);
    orb.addEventListener('lostpointercapture', release);
    orb.addEventListener('contextmenu', function (e) { e.preventDefault(); });

    function typing(t) {
      if (!t || !t.tagName) return false;
      var n = t.tagName;
      return n === 'INPUT' || n === 'TEXTAREA' || n === 'SELECT' || n === 'BUTTON' || n === 'A' || t.isContentEditable;
    }
    var spaceHeld = false;
    document.addEventListener('keydown', function (e) {
      var onOrb = e.target === orb;
      if (e.code !== 'Space' && e.key !== ' ') return;
      if (!onOrb && typing(e.target)) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      e.preventDefault();
      if (!spaceHeld) { spaceHeld = true; setListen(true); }
    });
    document.addEventListener('keyup', function (e) {
      if (e.code === 'Space' || e.key === ' ') {
        if (spaceHeld) { e.preventDefault(); spaceHeld = false; setListen(false); }
      }
    });
    window.addEventListener('blur', function () {
      if (spaceHeld) { spaceHeld = false; }
      held = false;
      setListen(false);
    });

    // ---- waveform ----
    var level = 0, smooth = 0, phase = 0, raf = 0, running = false;
    function draw(ts) {
      raf = 0;
      var target = Math.max(0, Math.min(1, level));
      smooth += (target - smooth) * 0.25;
      phase = ts / 220;
      var active = listening || serverListening || smooth > 0.01;
      for (var i = 0; i < BARS; i++) {
        var a = (i / BARS) * Math.PI * 2;
        var wob = reduced ? 0.5 : 0.5 + 0.5 * Math.sin(a * 3 + phase) * Math.cos(a * 5 - phase * 0.7);
        var len = 3 + smooth * 14 * (0.35 + 0.65 * wob) + (listening ? 2 : 0);
        var r0 = 38;
        var r1 = r0 + len;
        var ln = bars[i];
        ln.setAttribute('x1', (Math.cos(a) * r0).toFixed(2));
        ln.setAttribute('y1', (Math.sin(a) * r0).toFixed(2));
        ln.setAttribute('x2', (Math.cos(a) * r1).toFixed(2));
        ln.setAttribute('y2', (Math.sin(a) * r1).toFixed(2));
      }
      orb.style.setProperty('--voc-scale', (1 + smooth * 0.08).toFixed(3));
      if (active && !document.hidden && !reduced) raf = requestAnimationFrame(draw);
      else running = false;
    }
    function kick() {
      if (reduced) {
        if (!raf) raf = requestAnimationFrame(function (ts) { draw(ts); });
        return;
      }
      if (!running) { running = true; raf = requestAnimationFrame(draw); }
    }
    document.addEventListener('visibilitychange', kick);
    draw(0); running = false;

    // ---- state ----
    window.addEventListener('mirror:state', function (ev) {
      var s = ev.detail || {};
      var v = s.voice;
      if (!v) return;
      level = +v.level || 0;
      serverListening = !!v.listening;
      updateBadge();
      if (serverListening !== listening) orb.classList.toggle('voc-on', serverListening || listening);
      if (v.last_heard && v.last_heard !== lastHeard) {
        lastHeard = v.last_heard;
        if (!pending) addMsg('you', v.last_heard, 'voc-heard');
      }
      if (v.last_reply && v.last_reply !== lastReply) {
        lastReply = v.last_reply;
        if (!pending) addMsg('bot', v.last_reply);
      }
      kick();
    });

    // ---- console ----
    var logCount = 0;
    window.addEventListener('mirror:log', function (ev) {
      var d = ev.detail || {};
      if (conEmpty.parentNode) conEmpty.remove();
      var stick = nearBottom(conBody);
      var lvl = ['info', 'warn', 'err', 'robot'].indexOf(d.level) >= 0 ? d.level : 'info';
      var row = el('div', 'voc-log voc-log-' + lvl);
      row.append(el('span', 'voc-log-t', clock(d.t)), el('span', 'voc-log-l', lvl), el('span', 'voc-log-x', String(d.text == null ? '' : d.text)));
      conBody.appendChild(row);
      logCount++;
      while (conBody.children.length > MAX_LOGS) conBody.removeChild(conBody.firstChild);
      sumCount.textContent = String(logCount);
      if (lvl === 'err') sumCount.classList.add('voc-console-count-err');
      if (stick) scrollEnd(conBody);
    });
    con.addEventListener('toggle', function () { if (con.open) scrollEnd(conBody); });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
