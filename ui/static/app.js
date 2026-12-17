/* MIRROR-BOT Control Deck shell: SSE, state, api, toasts, e-stop, shortcuts. */
(function () {
  "use strict";

  const MIRROR = (window.MIRROR = window.MIRROR || {});
  MIRROR.state = MIRROR.state || null;

  const $ = (id) => document.getElementById(id);

  /* ---------------- api ---------------- */
  MIRROR.api = async function api(path, body) {
    const opt = { headers: { Accept: "application/json" } };
    if (body !== undefined) {
      opt.method = "POST";
      opt.headers["Content-Type"] = "application/json";
      opt.body = JSON.stringify(body);
    }
    let res;
    try {
      res = await fetch(path, opt);
    } catch (e) {
      throw new Error("Network error: the server is not answering.");
    }
    let data = null;
    const text = await res.text();
    if (text) { try { data = JSON.parse(text); } catch (_) { data = { raw: text }; } }
    if (!res.ok) {
      throw new Error((data && (data.error || data.message)) || res.status + " " + res.statusText);
    }
    return data;
  };

  /* ---------------- toasts ---------------- */
  const MAX_TOASTS = 5;
  MIRROR.toast = function toast(msg, kind) {
    kind = ["info", "ok", "warn", "err"].includes(kind) ? kind : "info";
    const host = $("toasts");
    if (!host) return;
    const el = document.createElement("div");
    el.className = "toast";
    el.dataset.kind = kind;
    if (kind === "err" || kind === "warn") el.setAttribute("role", "alert");
    const m = document.createElement("div");
    m.className = "t-msg";
    m.textContent = String(msg);
    const x = document.createElement("button");
    x.className = "t-x";
    x.type = "button";
    x.setAttribute("aria-label", "Dismiss");
    x.textContent = "×";
    el.append(m, x);
    const close = () => {
      if (el.classList.contains("leaving")) return;
      el.classList.add("leaving");
      setTimeout(() => el.remove(), 230);
    };
    x.addEventListener("click", close);
    host.appendChild(el);
    while (host.children.length > MAX_TOASTS) host.firstElementChild.remove();
    setTimeout(close, kind === "err" ? 8000 : kind === "warn" ? 6000 : 3800);
  };

  /* ---------------- state + topbar ---------------- */
  let connected = false;

  function setLink(link) {
    document.body.dataset.link = link;
    const pill = $("link-pill");
    pill.dataset.link = link;
    $("link-text").textContent =
      link === "ok" ? "Live link" : link === "sim" ? "Simulated" : "Link lost";
  }

  function fmtUp(s) {
    s = Math.max(0, Math.floor(s || 0));
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
    return h ? h + "h " + m + "m" : m + "m " + (s % 60) + "s";
  }

  let stopBusy = false;
  function renderShell(st) {
    if (!connected || !st) { setLink("lost"); }
    else { setLink(st.link === "ok" || st.link === "sim" || st.link === "lost" ? st.link : "ok"); }

    const mode = st && st.mode === "live" ? "live" : "sim";
    const mb = $("mode-badge");
    mb.dataset.mode = mode;
    mb.textContent = mode === "live" ? "LIVE HW" : "SIM";

    const meta = $("top-meta");
    const sys = st && st.system;
    meta.textContent = sys && connected
      ? (sys.fps != null ? Math.round(sys.fps) + " fps" : "") +
        (sys.latency_ms != null ? " · " + Math.round(sys.latency_ms) + " ms" : "") +
        (sys.uptime_s != null ? " · up " + fmtUp(sys.uptime_s) : "")
      : "";

    const est = !!(st && st.estop);
    document.body.dataset.estop = String(est);
    const btn = $("estop");
    btn.dataset.engaged = String(est);
    btn.setAttribute("aria-pressed", String(est));
    $("estop-label").textContent = est ? "Resume" : "Emergency stop";
    $("estop-note").textContent = est
      ? "Arm is frozen. Press Resume only when the area is clear."
      : "Freezes the arm where it is. Nothing moves until you resume.";
    btn.disabled = stopBusy;
  }

  function applyState(st) {
    MIRROR.state = st;
    renderShell(st);
    document.querySelectorAll("#deck > section[aria-busy]").forEach((s) => {
      if (!s.querySelector("[data-placeholder]")) s.removeAttribute("aria-busy");
    });
    window.dispatchEvent(new CustomEvent("mirror:state", { detail: st }));
  }

  /* ---------------- SSE with backoff ---------------- */
  let es = null, retry = 0, retryTimer = null, wasLost = false;

  function connect() {
    clearTimeout(retryTimer);
    if (es) { es.close(); es = null; }
    try { es = new EventSource("/api/events"); }
    catch (_) { scheduleRetry(); return; }

    es.onopen = () => {
      const recovered = wasLost;
      connected = true; retry = 0; wasLost = false;
      if (recovered) MIRROR.toast("Link restored. Did you miss me? Don't answer.", "ok");
      if (MIRROR.state) renderShell(MIRROR.state);
    };
    es.addEventListener("state", (ev) => {
      let st;
      try { st = JSON.parse(ev.data); } catch (_) { return; }
      if (!connected) connected = true;
      applyState(st);
    });
    es.addEventListener("log", (ev) => {
      let d;
      try { d = JSON.parse(ev.data); } catch (_) { return; }
      window.dispatchEvent(new CustomEvent("mirror:log", { detail: d }));
    });
    es.onerror = () => {
      if (es) { es.close(); es = null; }
      if (connected || !wasLost) {
        if (connected) MIRROR.toast("Lost the server. Reconnecting while pretending not to care.", "warn");
      }
      connected = false; wasLost = true;
      renderShell(MIRROR.state);
      scheduleRetry();
    };
  }

  function scheduleRetry() {
    const delay = Math.min(10000, 500 * Math.pow(2, retry++)) + Math.random() * 250;
    clearTimeout(retryTimer);
    retryTimer = setTimeout(connect, delay);
  }

  /* ---------------- emergency stop ---------------- */
  async function toggleStop() {
    if (stopBusy) return;
    const engaged = !!(MIRROR.state && MIRROR.state.estop);
    stopBusy = true;
    $("estop").disabled = true;
    try {
      const st = await MIRROR.api(engaged ? "/api/resume" : "/api/stop", {});
      if (st && typeof st === "object" && "estop" in st) applyState(st);
      if (engaged) MIRROR.toast("Resumed. Motion is allowed again.", "ok");
      else MIRROR.toast("Emergency stop engaged. The arm is frozen.", "err");
    } catch (e) {
      MIRROR.toast((engaged ? "Resume failed: " : "STOP FAILED: ") + e.message +
        (engaged ? "" : " Cut power to the arm if it is moving."), "err");
    } finally {
      stopBusy = false;
      renderShell(MIRROR.state);
    }
  }

  /* ---------------- shortcuts overlay ---------------- */
  let lastFocus = null;
  function openHelp() {
    const o = $("shortcuts");
    lastFocus = document.activeElement;
    o.classList.add("open");
    $("sc-close").focus();
  }
  function closeHelp() {
    $("shortcuts").classList.remove("open");
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }
  function isTyping(t) {
    if (!t || !t.tagName) return false;
    const tag = t.tagName;
    if (tag === "TEXTAREA" || tag === "SELECT" || t.isContentEditable) return true;
    if (tag === "INPUT") {
      const ty = (t.type || "text").toLowerCase();
      return !["range", "button", "checkbox", "radio", "submit", "reset"].includes(ty);
    }
    return false;
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && $("shortcuts").classList.contains("open")) { closeHelp(); return; }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (isTyping(e.target)) return;
    if (e.key === "?" ) {
      e.preventDefault();
      $("shortcuts").classList.contains("open") ? closeHelp() : openHelp();
    } else if (e.code === "Space" || e.key === " ") {
      e.preventDefault();               // also stops buttons/page scroll reacting
      if (!e.repeat && !$("shortcuts").classList.contains("open")) toggleStop();
    }
  });
  document.addEventListener("keyup", (e) => {
    if ((e.code === "Space" || e.key === " ") && !isTyping(e.target)) e.preventDefault(); // block native click on keyup
  });

  /* ---------------- boot ---------------- */
  function boot() {
    $("estop").addEventListener("click", toggleStop);
    $("help-btn").addEventListener("click", openHelp);
    $("sc-close").addEventListener("click", closeHelp);
    $("shortcuts").addEventListener("mousedown", (e) => { if (e.target === $("shortcuts")) closeHelp(); });
    setLink("lost");
    // initial snapshot so panels get state before the first SSE tick
    MIRROR.api("/api/state").then((st) => { if (st && !MIRROR.state) applyState(st); }).catch(() => {});
    connect();
    setTimeout(() => {
      if (!MIRROR.state) MIRROR.toast("Server is being shy. Still trying.", "warn");
    }, 4000);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
