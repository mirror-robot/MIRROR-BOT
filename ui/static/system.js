(function () {
  'use strict';

  var SVGNS = 'http://www.w3.org/2000/svg';
  var POLL_MS = 15000, SAMPLE_MS = 500, HIST = 80;
  var BRANCHES = ['Follower_ARM', 'Follower_ARM_Dev', 'Leader_ARM', 'Leader_ARM_Dev', 'Raspi', 'Raspi_Dev', 'Rover_ESP32', 'Rover_ESP32_Dev', 'main'];
  var SPARKS = [
    { key: 'fps', label: 'FPS', unit: '', color: 'ok', dec: 1 },
    { key: 'latency_ms', label: 'Latency', unit: ' ms', color: 'warn', dec: 0 },
    { key: 'cpu', label: 'CPU', unit: ' %', color: 'accent', dec: 0 }
  ];

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function svg(tag, attrs) {
    var e = document.createElementNS(SVGNS, tag);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  }
  function ago(t) {
    if (!t) return '';
    var s = Math.max(0, Date.now() / 1000 - t);
    if (s < 90) return 'just now';
    if (s < 5400) return Math.round(s / 60) + ' min ago';
    if (s < 129600) return Math.round(s / 3600) + ' h ago';
    if (s < 86400 * 60) return Math.round(s / 86400) + ' d ago';
    return new Date(t * 1000).toLocaleDateString();
  }
  function uptime(s) {
    s = Math.floor(s || 0);
    var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
    return h ? h + 'h ' + m + 'm' : m + 'm ' + (s % 60) + 's';
  }

  function init() {
    var root = document.getElementById('panel-system');
    if (!root) return;
    root.textContent = '';

    var wrap = el('div', 'sys-wrap');

    // header
    var head = el('div', 'sys-head');
    var h = el('h2', 'sys-title', 'System');
    var upEl = el('span', 'sys-uptime', 'uptime --');
    var refresh = el('button', 'sys-refresh', 'Refresh');
    refresh.type = 'button';
    head.append(h, upEl, refresh);

    // sparklines
    var sparkRow = el('div', 'sys-sparks');
    var hist = {}, sparkEls = {};
    SPARKS.forEach(function (sp) {
      hist[sp.key] = [];
      var c = el('div', 'sys-spark sys-spark-' + sp.color);
      var top = el('div', 'sys-spark-top');
      var lab = el('span', 'sys-spark-label', sp.label);
      var val = el('span', 'sys-spark-val', '--');
      top.append(lab, val);
      var s = svg('svg', { 'class': 'sys-spark-svg', viewBox: '0 0 120 40', preserveAspectRatio: 'none', role: 'img', 'aria-label': sp.label + ' history' });
      var area = svg('path', { 'class': 'sys-spark-area', d: '' });
      var line = svg('path', { 'class': 'sys-spark-line', d: '' });
      s.append(area, line);
      var rng = el('div', 'sys-spark-range', 'waiting for data');
      c.append(top, s, rng);
      sparkRow.appendChild(c);
      sparkEls[sp.key] = { val: val, area: area, line: line, rng: rng, svg: s };
    });

    // subsystems
    var secSub = el('section', 'sys-sec');
    secSub.appendChild(el('h3', 'sys-h3', 'Subsystems'));
    var grid = el('div', 'sys-grid');
    grid.setAttribute('aria-live', 'polite');
    secSub.appendChild(grid);

    // git
    var cols = el('div', 'sys-cols');
    var secBr = el('section', 'sys-sec');
    secBr.appendChild(el('h3', 'sys-h3', 'Branch merge status'));
    var brList = el('ul', 'sys-branches');
    secBr.appendChild(brList);
    var secCm = el('section', 'sys-sec');
    secCm.appendChild(el('h3', 'sys-h3', 'Recent commits'));
    var cmList = el('ol', 'sys-commits');
    secCm.appendChild(cmList);
    cols.append(secBr, secCm);

    wrap.append(head, sparkRow, secSub, cols);
    root.appendChild(wrap);

    function note(parent, cls, text) {
      parent.textContent = '';
      var p = el('li', 'sys-note ' + cls, text);
      if (parent.tagName === 'DIV') { p = el('p', 'sys-note ' + cls, text); }
      parent.appendChild(p);
    }

    // initial loading
    note(grid, 'sys-loading', 'Poking the subsystems. Try not to hold your breath.');
    note(brList, 'sys-loading', 'Counting branches...');
    note(cmList, 'sys-loading', 'Reading the history of your mistakes...');

    // ---- render ----
    function renderSubs(list) {
      grid.textContent = '';
      if (!list || !list.length) { note(grid, 'sys-empty', 'No subsystems reported. Either everything is off or nobody is talking to me.'); return; }
      list.forEach(function (s) {
        var st = ['ok', 'warn', 'off'].indexOf(s.status) >= 0 ? s.status : 'off';
        var c = el('div', 'sys-card sys-card-' + st);
        var top = el('div', 'sys-card-top');
        var dot = el('span', 'sys-dot sys-dot-' + st);
        dot.setAttribute('aria-hidden', 'true');
        top.append(dot, el('span', 'sys-card-name', s.name || 'Unknown'),
          el('span', 'sys-card-status', st === 'ok' ? 'online' : st === 'warn' ? 'degraded' : 'offline'));
        c.append(top, el('div', 'sys-card-detail', s.detail || 'No details. Mysterious.'));
        grid.appendChild(c);
      });
    }
    function renderBranches(list) {
      brList.textContent = '';
      var map = {};
      (list || []).forEach(function (b) { map[b.name] = b; });
      var names = BRANCHES.slice();
      (list || []).forEach(function (b) { if (names.indexOf(b.name) < 0) names.push(b.name); });
      if (!list || !list.length) {
        brList.appendChild(el('li', 'sys-note sys-empty', 'No branch info. Git is giving me the silent treatment.'));
        return;
      }
      names.forEach(function (n) {
        var b = map[n];
        var li = el('li', 'sys-br ' + (b ? (b.merged ? 'sys-br-yes' : 'sys-br-no') : 'sys-br-na'));
        var mark = el('span', 'sys-br-mark', b ? (b.merged ? '✓' : '✕') : '?');
        mark.setAttribute('aria-hidden', 'true');
        li.append(mark, el('span', 'sys-br-name', n),
          el('span', 'sys-br-state', b ? (b.merged ? 'merged' : 'not merged') : 'not found'));
        brList.appendChild(li);
      });
    }
    function renderCommits(list) {
      cmList.textContent = '';
      if (!list || !list.length) {
        cmList.appendChild(el('li', 'sys-note sys-empty', 'No commits to show. A blank history. How pure.'));
        return;
      }
      list.slice(0, 20).forEach(function (c) {
        var li = el('li', 'sys-cm');
        li.append(el('span', 'sys-cm-dot'),
          el('code', 'sys-cm-hash', String(c.hash || '').slice(0, 7)),
          el('span', 'sys-cm-msg', c.msg || ''),
          el('span', 'sys-cm-t', ago(c.t)));
        cmList.appendChild(li);
      });
    }

    var inflight = false;
    function load(manual) {
      if (inflight) return;
      inflight = true;
      refresh.disabled = true;
      var p = window.MIRROR && window.MIRROR.api ? window.MIRROR.api('/api/system') : Promise.reject(new Error('Control deck core not loaded'));
      p.then(function (d) {
        renderSubs(d.subsystems);
        renderBranches(d.branches);
        renderCommits(d.commits);
        if (manual && window.MIRROR && window.MIRROR.toast) window.MIRROR.toast('System status refreshed.', 'ok');
      }).catch(function (e) {
        var msg = 'Could not read system status: ' + e.message;
        if (!grid.querySelector('.sys-card')) note(grid, 'sys-error', msg);
        if (!brList.querySelector('.sys-br')) note(brList, 'sys-error', msg);
        if (!cmList.querySelector('.sys-cm')) note(cmList, 'sys-error', msg);
        if (manual && window.MIRROR && window.MIRROR.toast) window.MIRROR.toast(msg, 'err');
      }).then(function () {
        inflight = false;
        refresh.disabled = false;
      });
    }
    refresh.addEventListener('click', function () { load(true); });
    load(false);
    setInterval(function () { if (!document.hidden) load(false); }, POLL_MS);

    // ---- sparklines ----
    function drawSpark(sp) {
      var arr = hist[sp.key], e = sparkEls[sp.key];
      if (!arr.length) return;
      var last = arr[arr.length - 1];
      e.val.textContent = last.toFixed(sp.dec) + sp.unit;
      var mn = Math.min.apply(null, arr), mx = Math.max.apply(null, arr);
      if (sp.key === 'cpu') { mn = 0; mx = Math.max(mx, 100); }
      else { mn = Math.min(mn, 0); }
      if (mx - mn < 1e-6) mx = mn + 1;
      var n = arr.length, d = '';
      for (var i = 0; i < n; i++) {
        var x = n === 1 ? 120 : (i / (HIST - 1)) * 120 + (120 - ((n - 1) / (HIST - 1)) * 120);
        var y = 37 - ((arr[i] - mn) / (mx - mn)) * 34;
        d += (i ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1);
      }
      var x0 = 120 - ((n - 1) / (HIST - 1)) * 120;
      e.line.setAttribute('d', d);
      e.area.setAttribute('d', d + 'L120 40L' + x0.toFixed(1) + ' 40Z');
      var lo = Math.min.apply(null, arr), hi = Math.max.apply(null, arr);
      e.rng.textContent = 'min ' + lo.toFixed(sp.dec) + ' · max ' + hi.toFixed(sp.dec);
    }
    var lastSample = 0;
    window.addEventListener('mirror:state', function (ev) {
      var s = ev.detail && ev.detail.system;
      if (!s) return;
      if (typeof s.uptime_s === 'number') upEl.textContent = 'uptime ' + uptime(s.uptime_s);
      var now = Date.now();
      if (now - lastSample < SAMPLE_MS) return;
      lastSample = now;
      SPARKS.forEach(function (sp) {
        var v = Number(s[sp.key]);
        if (!isFinite(v)) return;
        var a = hist[sp.key];
        a.push(v);
        if (a.length > HIST) a.shift();
        drawSpark(sp);
      });
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
