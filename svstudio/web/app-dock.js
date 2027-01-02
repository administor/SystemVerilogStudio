// ============================================================================
// SystemVerilogStudio
// Copyright (c) 2026 Simon. All Rights Reserved By Simon.
// Author: Simon
// Version: 0.1.0
// Developed: 2026-12
// Contact: 1470240938@qq.com
// License: Non-commercial use only. Commercial use requires permission.
// Notice: Developed with the assistance of AI. Development is in progress.
// ============================================================================
/* ============================================================================
 * app-dock.js — detachable panes for SystemVerilogStudio (VSCode-style)
 *
 * Design contract (docs/INTERFACES.md §12.4):
 *  - Declarative: any element with [data-pane] becomes a detachable pane.
 *    app.js is NOT modified; this file is the only new <script> line.
 *  - ONE detach mode only: "window". A popped pane ALWAYS lives in a genuinely
 *    independent OS/browser window. There is deliberately NO in-page
 *    overlay: a DOM layer is not an independent window.
 *  - Native shell: window.pywebview.api.open_pane_window() -> webview.create_
 *    window() (WebView2 hijacks window.open into an in-place navigation).
 *  - Browser / CDP: window.open('popout.html?pane=<id>&token=<token>').
 *  - Transport: both windows are same-origin HTTP clients of the same server,
 *    so snapshots and dock/ready events go through /api/pane/* (pane_bus).
 *    Native windows have no window.opener; postMessage is a fast extra path
 *    for browser windows, never the only path.
 *  - Dock back: the ORIGINAL DOM node was never moved, only hidden. Re-docking
 *    simply removes .pane-offsite (no clone, no state loss).
 *  - Zero external dependencies, fully offline.
 * ==========================================================================*/
"use strict";

(function () {
  var KEY = "svstudio.dock.v2";
  var LAYOUT_KEY = "svstudio.layout.history.v1";
  var AB_KEY = "svstudio.activitybar.v1";
  var PANES = {};       // id -> {id, el, title, kind, origin, token, mode, child, ...}
  var order = [];
  var lastSeq = 0;
  var lastWindow = null;
  var pollTimer = null;
  var lastLayoutJson = "";

  /* ---------- persistence (diagnostics only; never auto-restore) -------- */
  function persisted() {
    try { return JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) { return {}; }
  }
  function savePersisted(p) {
    try { localStorage.setItem(KEY, JSON.stringify(p)); } catch (e) {}
  }
  function markPersisted(id, mode) {
    var p = persisted(); p[id] = { mode: mode }; savePersisted(p);
  }
  function unmarkPersisted(id) {
    var p = persisted(); delete p[id]; savePersisted(p);
  }
  function clearPersistedOnBoot() {
    // Independent windows are session-scoped. Re-creating them on reload
    // would either surprise the user with popups or be impossible in the
    // native shell, so every start begins with all panes docked.
    try {
      localStorage.removeItem("svstudio.dock.v1");
      localStorage.removeItem(KEY);
    } catch (e) {}
  }

  /* ---------- same-origin pane bus ------------------------------------- */
  function busGet(path, cb) {
    try {
      fetch(path, { cache: "no-store" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (j) { if (j) cb(j); })
        .catch(function () {});
    } catch (e) {}
  }
  function busPost(path, body) {
    try {
      return fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body), cache: "no-store"
      }).then(function (r) { return r.json(); }).catch(function () { return null; });
    } catch (e) { return Promise.resolve(null); }
  }
  function eventPost(type, rec) {
    if (!rec || !rec.token) return Promise.resolve(null);
    return busPost("/api/pane/event", {
      type: type, pane: rec.id, token: rec.token
    });
  }

  /* ---------- pane toolbar injection ----------------------------------- */
  function paneList() {
    return Array.prototype.slice.call(document.querySelectorAll("[data-pane]"));
  }

  function injectTools(rec) {
    var el = rec.el;
    if (getComputedStyle(el).position === "static") el.style.position = "relative";
    var bar = document.createElement("div");
    bar.className = "pane-tools";
    bar.setAttribute("data-pane-tools", rec.id);
    // Top-right window controls: minimize / maximize / close, plus the "…"
    // handle that detaches the pane into a REAL independent window (click =
    // menu, drag = tear out).
    bar.innerHTML =
      '<button class="pane-btn pane-min" type="button" title="最小化" aria-label="最小化窗格">' +
        '<span class="codicon codicon-chrome-minimize"></span></button>' +
      '<button class="pane-btn pane-max" type="button" title="最大化" aria-label="最大化窗格">' +
        '<span class="codicon codicon-chrome-maximize"></span></button>' +
      '<button class="pane-btn pane-close" type="button" title="关闭" aria-label="关闭窗格">' +
        '<span class="codicon codicon-chrome-close"></span></button>' +
      '<button class="pane-btn pane-more" type="button" title="窗格操作：拖动拖出为独立窗口" aria-label="窗格操作">' +
        '<span class="codicon codicon-ellipsis"></span></button>';
    el.appendChild(bar);
    rec.bar = bar;
    bar.addEventListener("mousedown", function (e) { e.stopPropagation(); });
    bar.querySelector(".pane-min").onclick = function (e) {
      e.stopPropagation(); toggleMinimize(rec);
    };
    bar.querySelector(".pane-max").onclick = function (e) {
      e.stopPropagation(); toggleMaximize(rec);
    };
    bar.querySelector(".pane-close").onclick = function (e) {
      e.stopPropagation(); closePane(rec);
    };
    wireMore(rec, bar.querySelector(".pane-more"));
    setToolsState(rec);
  }

  function setToolsState(rec) {
    if (!rec.bar) return;
    rec.el.classList.toggle("pane-detached", !!rec.mode);
    var minBtn = rec.bar.querySelector(".pane-min");
    var maxBtn = rec.bar.querySelector(".pane-max");
    if (minBtn) {
      minBtn.classList.toggle("active", !!rec.minimized);
      minBtn.title = rec.minimized ? "还原" : "最小化";
    }
    if (maxBtn) {
      maxBtn.classList.toggle("active", !!rec.maximized);
      maxBtn.title = rec.maximized ? "还原" : "最大化";
      var ic = maxBtn.querySelector(".codicon");
      if (ic) ic.className = "codicon " +
        (rec.maximized ? "codicon-chrome-restore" : "codicon-chrome-maximize");
    }
  }

  /* ---------- pane window controls: minimize / maximize / close --------- */
  function toggleMinimize(rec) {
    if (!rec) return false;
    if (rec.maximized) {
      rec.maximized = false;
      rec.el.classList.remove("pane-maximized");
    }
    rec.minimized = !rec.minimized;
    rec.el.classList.toggle("pane-minimized", rec.minimized);
    setToolsState(rec);
    try { window.dispatchEvent(new Event("resize")); } catch (e) {}
    return true;
  }

  function toggleMaximize(rec) {
    if (!rec) return false;
    if (rec.minimized) {
      rec.minimized = false;
      rec.el.classList.remove("pane-minimized");
    }
    rec.maximized = !rec.maximized;
    rec.el.classList.toggle("pane-maximized", rec.maximized);
    setToolsState(rec);
    try { window.dispatchEvent(new Event("resize")); } catch (e) {}
    return true;
  }

  function clearPaneWindowState(rec) {
    rec.minimized = false;
    rec.maximized = false;
    rec.el.classList.remove("pane-minimized", "pane-maximized");
    setToolsState(rec);
  }

  function closePane(rec) {
    if (!rec) return false;
    if (rec.mode) dock(rec.id);
    clearPaneWindowState(rec);
    if (rec.id === "panel") {
      if (typeof window.togglePanel === "function") window.togglePanel(false);
      else rec.el.classList.add("hidden");
      return true;
    }
    if (rec.id === "sidebar") {
      rec.el.style.display = "none";
      var rz = document.getElementById("sbResizer");
      if (rz) rz.style.display = "none";
      try { window.dispatchEvent(new Event("resize")); } catch (e) {}
      return true;
    }
    if (rec.el.classList.contains("feature-view")) {
      // Closing a feature view returns to the editor (Source) view.
      if (typeof window.switchView === "function") window.switchView("editor");
      return true;
    }
    if (rec.id === "editor") {
      // Closing the editor pane closes its open source tabs.
      if (typeof window.closeAllTabs === "function") { window.closeAllTabs(); return true; }
    }
    rec.el.classList.add("pane-closed");
    return true;
  }

  function restore(id) {
    var rec = PANES[id];
    if (!rec) return false;
    rec.el.classList.remove("pane-closed");
    rec.minimized = false;
    rec.maximized = false;
    rec.el.classList.remove("pane-minimized", "pane-maximized");
    if (rec.id === "panel") {
      if (typeof window.togglePanel === "function") window.togglePanel(true);
      else rec.el.classList.remove("hidden");
    } else if (rec.id === "sidebar") {
      rec.el.style.display = "flex";
      var rz = document.getElementById("sbResizer");
      if (rz) rz.style.display = "block";
    }
    setToolsState(rec);
    try { window.dispatchEvent(new Event("resize")); } catch (e) {}
    return true;
  }

  /* ---------- "…" button: drag = detach, click = pane menu --------------- */
  var _paneMenuEl = null;
  function closePaneMenu() {
    if (_paneMenuEl) { _paneMenuEl.remove(); _paneMenuEl = null; }
  }
  function paneMenu(rec, btn) {
    closePaneMenu();
    var m = document.createElement("div");
    m.className = "pane-menu";
    m.innerHTML = rec.mode
      ? '<div class="pane-menu-item" data-a="dock"><span class="codicon codicon-chrome-restore"></span> 嵌回主窗口</div>'
      : '<div class="pane-menu-item" data-a="pop"><span class="codicon codicon-open-preview"></span> 弹出为独立窗口</div>';
    document.body.appendChild(m);
    var r = btn.getBoundingClientRect();
    m.style.left = Math.max(4, Math.min(r.left, window.innerWidth - 190)) + "px";
    m.style.top = (r.bottom + 4) + "px";
    _paneMenuEl = m;
    m.addEventListener("mousedown", function (e) { e.stopPropagation(); });
    m.querySelector(".pane-menu-item").onclick = function () {
      var a = this.getAttribute("data-a");
      closePaneMenu();
      if (a === "pop") pop(rec.id); else dock(rec.id);
    };
  }
  document.addEventListener("mousedown", function (e) {
    var inMenu = e.target && e.target.closest && e.target.closest(".pane-menu");
    if (_paneMenuEl && !inMenu) closePaneMenu();
  });

  function wireMore(rec, btn) {
    btn.addEventListener("mousedown", function (e) {
      if (e.button !== 0) return;
      e.preventDefault(); e.stopPropagation();
      var sx = e.clientX, sy = e.clientY, moved = false, ghost = null;
      function mv(ev) {
        if (!moved && Math.abs(ev.clientX - sx) + Math.abs(ev.clientY - sy) > 8) {
          moved = true;
          ghost = document.createElement("div");
          ghost.className = "pane-drag-ghost";
          ghost.textContent = rec.title + " — 松开以拖出为独立窗口";
          document.body.appendChild(ghost);
          document.body.classList.add("dock-dragging");
        }
        if (ghost) {
          ghost.style.left = (ev.clientX + 14) + "px";
          ghost.style.top = (ev.clientY + 14) + "px";
        }
      }
      function up(ev) {
        document.removeEventListener("mousemove", mv);
        document.removeEventListener("mouseup", up);
        document.body.classList.remove("dock-dragging");
        if (ghost) ghost.remove();
        if (moved) pop(rec.id);
        else paneMenu(rec, btn);
      }
      document.addEventListener("mousemove", mv);
      document.addEventListener("mouseup", up);
    });
  }

  /* ---------- placeholder ---------------------------------------------- */
  function makePlaceholder(rec) {
    var ph = document.createElement("div");
    ph.className = "pane-placeholder";
    ph.setAttribute("data-pane-placeholder", rec.id);
    ph.innerHTML =
      '<span class="codicon codicon-open-preview"></span>' +
      '<b>' + escapeHtml(rec.title) + '</b> 已在独立窗口打开' +
      '<button type="button" class="pane-placeholder-dock">嵌回主窗口</button>';
    ph.querySelector(".pane-placeholder-dock").onclick = function () { dock(rec.id); };
    rec.placeholder = ph;
    rec.origin.parent.insertBefore(ph, rec.origin.next);
  }
  function escapeHtml(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  /* ---------- content snapshot for the detached window ------------------ */
  function snapshot(rec) {
    var el = rec.el;
    var out = { id: rec.id, title: rec.title, kind: rec.kind,
                html: "", src: "", path: "", text: "" };
    try {
      if (rec.kind === "waveform") {
        var fr = el.querySelector("iframe, #waveformFrame");
        out.src = fr ? (fr.getAttribute("src") || fr.src || "") : "";
      } else if (rec.kind === "log") {
        var pre = el.querySelector("pre, #logContent");
        out.text = pre ? (pre.textContent || "") : "";
      } else {
        out.html = el.innerHTML || "";
      }
    } catch (e) { out.html = ""; }
    return out;
  }
  function pushSnapshot(rec) {
    if (!rec.token) return Promise.resolve(null);
    return busPost("/api/pane/snapshot", {
      pane: rec.id, token: rec.token, data: snapshot(rec)
    }).then(function () { return eventPost("svstudio:snapshot", rec); });
  }

  /* ---------- open a REAL independent window ---------------------------- */
  function nativeApi() {
    var pw = window.pywebview;
    return (pw && pw.api && typeof pw.api.open_pane_window === "function") ? pw.api : null;
  }
  function newToken() {
    return Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
  }
  function notify(msg) {
    if (typeof window.setStatus === "function") window.setStatus(msg);
    else console.warn(msg);
  }

  function openBrowser(rec) {
    var child = null;
    try {
      child = window.open(rec.url, "svpane_" + rec.id,
        "width=1100,height=720,resizable=yes,scrollbars=yes");
    } catch (e) { child = null; }
    if (!child || child.closed) return false;
    rec.child = child;
    try { child.focus(); } catch (e) {}
    // Fast path for browser windows (zero polling latency). The bus remains
    // authoritative for native windows and for the dock-back signal.
    try {
      child.postMessage({ type: "svstudio:pane-data", pane: rec.id,
                          data: snapshot(rec) }, "*");
    } catch (e) {}
    return true;
  }

  function finishOpen(rec, ok, kind) {
    rec.opened = !!ok;
    rec.windowKind = ok ? kind : null;
    if (lastWindow && lastWindow.id === rec.id) {
      lastWindow.opened = rec.opened;
      lastWindow.kind = rec.windowKind;
      lastWindow.native = rec.windowKind === "native";
    }
    if (!ok && PANES[rec.id].mode === "window") {
      // NEVER degrade to an in-page overlay: roll back and say so.
      dock(rec.id);
      notify("无法打开独立窗口：请允许本程序弹出窗口，或使用桌面版后重试。");
    }
  }

  function pop(id, mode) {
    var rec = PANES[id];
    if (!rec) return false;
    if (rec.mode) dock(id);

    rec.origin = { parent: rec.el.parentNode, next: rec.el.nextSibling };
    rec.token = newToken();
    rec.url = "popout.html?pane=" + encodeURIComponent(id) +
              "&token=" + encodeURIComponent(rec.token);
    rec.fullUrl = location.origin + "/" + rec.url;
    rec.mode = "window";              // the one and only detach mode
    rec.windowKind = null;
    rec.opened = false;
    rec.child = null;
    lastWindow = { id: id, pane: id, url: rec.url, token: rec.token,
                   kind: null, native: false, opened: false };

    // Commit the detached state synchronously so the UI (and acceptance
    // tests) see a consistent state even while the native js_api is async.
    rec.el.classList.add("pane-offsite");
    makePlaceholder(rec);
    markPersisted(id, "window");
    setToolsState(rec);
    pushSnapshot(rec);
    startPolling();

    var api = nativeApi();
    if (api) {
      Promise.resolve(api.open_pane_window(id, rec.fullUrl, rec.title, 1100, 720))
        .then(function (ok) { return ok === false ? openBrowser(rec) : true; })
        .then(function (ok) { finishOpen(rec, ok !== false, ok === true ? "native" : "browser"); })
        .catch(function () {
          var ok = openBrowser(rec);
          finishOpen(rec, ok, "browser");
        });
    } else {
      var ok = openBrowser(rec);
      finishOpen(rec, ok, "browser");
    }
    return true;
  }

  /* ---------- dock back ------------------------------------------------- */
  function dock(id) {
    var rec = PANES[id];
    if (!rec) return false;
    if (rec.child) {
      try { rec.child.__svDocking = true; rec.child.close(); } catch (e) {}
      rec.child = null;
    }
    var api = nativeApi();
    if (rec.windowKind === "native" && api &&
        typeof api.close_pane_window === "function") {
      try { Promise.resolve(api.close_pane_window(id)).catch(function () {}); } catch (e) {}
    }
    // Tell the detached window to go away (it may live in another process).
    eventPost("svstudio:close", rec);

    rec.el.classList.remove("pane-offsite");
    if (rec.placeholder) { rec.placeholder.remove(); rec.placeholder = null; }
    rec.mode = null;
    rec.windowKind = null;
    rec.opened = false;
    rec.token = null;
    rec.url = null;
    rec.fullUrl = null;
    unmarkPersisted(id);
    setToolsState(rec);
    // app.js listens for window.resize to re-layout Monaco / redraw the graph.
    try { window.dispatchEvent(new Event("resize")); } catch (e) {}
    return true;
  }

  function dockAll() {
    order.forEach(function (id) { if (PANES[id].mode) dock(id); });
  }

  /* ---------- main-window side of the bus ------------------------------- */
  function startPolling() {
    if (pollTimer) return;
    pollTimer = window.setInterval(function () {
      busGet("/api/pane/events?since=" + lastSeq, function (res) {
        if (!res || !res.ok) return;
        if (typeof res.seq === "number") lastSeq = Math.max(lastSeq, res.seq);
        (res.events || []).forEach(function (ev) {
          var rec = ev && PANES[ev.pane];
          // Only current, token-scoped events count: stale events from an
          // older window must never dock a freshly opened pane.
          if (!rec || !rec.mode || !ev.token || ev.token !== rec.token) return;
          if (ev.type === "svstudio:pane-ready") pushSnapshot(rec);
          else if (ev.type === "svstudio:dock") dock(ev.pane);
          else if (ev.type === "svstudio:closed") dock(ev.pane);
          else if (ev.type === "svstudio:goto-source" &&
                   typeof window.gotoSource === "function") {
            window.gotoSource(ev.signal, ev.time);
          }
        });
      });
    }, 400);
  }

  /* ---------- browser fast path: child -> parent messages --------------- */
  window.addEventListener("message", function (e) {
    var d = e.data;
    if (!d || typeof d !== "object") return;
    var rec = PANES[d.pane];
    if (!rec || !rec.mode) return;
    if (d.type === "svstudio:pane-ready") pushSnapshot(rec);
    else if (d.type === "svstudio:dock") dock(d.pane);
  });

  /* ---------- drag-out gesture lives on the "…" button (wireMore) ------- */

  /* ---------- layout history: reset to default / restore last ----------- */
  function layoutSnapshot() {
    var sb = document.getElementById("primarySidebar");
    var pn = document.getElementById("panel");
    var active = document.querySelector("#activitybar .act.active");
    var hidden = [];
    try { hidden = JSON.parse(localStorage.getItem(AB_KEY) || "[]") || []; } catch (e) {}
    return {
      popped: order.filter(function (id) { return PANES[id] && PANES[id].mode; }),
      sidebar: !!(sb && sb.style.display !== "none"),
      sidebarWidth: (sb && sb.style.width) || "",
      panel: !!(pn && !pn.classList.contains("hidden")),
      panelHeight: (pn && pn.style.height) || "",
      view: active ? active.getAttribute("data-view") : "explorer",
      hiddenAct: hidden
    };
  }
  function layoutDefault() {
    return { popped: [], sidebar: true, sidebarWidth: "", panel: false,
             panelHeight: "", view: "explorer", hiddenAct: [] };
  }
  function loadLayoutHistory() {
    try {
      var h = JSON.parse(localStorage.getItem(LAYOUT_KEY) || "[]");
      return Array.isArray(h) ? h : [];
    } catch (e) { return []; }
  }
  function recordLayout(snap) {
    var h = loadLayoutHistory();
    var j = JSON.stringify(snap);
    if (h.length && JSON.stringify(h[h.length - 1]) === j) return;
    h.push(snap);
    if (h.length > 12) h = h.slice(-12);
    try { localStorage.setItem(LAYOUT_KEY, JSON.stringify(h)); } catch (e) {}
  }
  function applyActivityVisibility(hidden) {
    var list = hidden || [];
    Array.prototype.forEach.call(document.querySelectorAll("#activitybar .act"), function (b) {
      b.style.display = list.indexOf(b.getAttribute("data-view")) !== -1 ? "none" : "";
    });
  }
  function applyLayout(snap) {
    if (!snap) return false;
    dockAll();
    var sb = document.getElementById("primarySidebar");
    var res = document.getElementById("sbResizer");
    if (sb) {
      sb.style.display = snap.sidebar === false ? "none" : "flex";
      sb.style.width = snap.sidebarWidth || "";
    }
    if (res) res.style.display = snap.sidebar === false ? "none" : "block";
    var pn = document.getElementById("panel");
    if (pn) {
      pn.classList.toggle("hidden", snap.panel === false);
      pn.style.height = snap.panelHeight || "";
    }
    if (typeof window.togglePanel === "function") window.togglePanel(!!snap.panel);
    try { localStorage.setItem(AB_KEY, JSON.stringify(snap.hiddenAct || [])); } catch (e) {}
    applyActivityVisibility(snap.hiddenAct || []);
    if (typeof window.switchView === "function") window.switchView(snap.view || "explorer", false);
    (snap.popped || []).forEach(function (id) { if (PANES[id]) pop(id); });
    try { window.dispatchEvent(new Event("resize")); } catch (e) {}
    return true;
  }
  function layoutReset() {
    recordLayout(layoutSnapshot());
    applyLayout(layoutDefault());
    recordLayout(layoutDefault());
    lastLayoutJson = JSON.stringify(layoutDefault());
    notify(typeof window.t === "function" ? window.t("已恢复默认布局") : "已恢复默认布局");
    return true;
  }
  function layoutRestoreLast() {
    var cur = layoutSnapshot();
    var h = loadLayoutHistory();
    for (var i = h.length - 1; i >= 0; i--) {
      if (JSON.stringify(h[i]) !== JSON.stringify(cur)) {
        applyLayout(h[i]);
        recordLayout(h[i]);
        lastLayoutJson = JSON.stringify(h[i]);
        notify(typeof window.t === "function" ? window.t("已恢复到上次布局") : "已恢复到上次布局");
        return true;
      }
    }
    notify(typeof window.t === "function" ? window.t("没有可恢复的上次布局") : "没有可恢复的上次布局");
    return false;
  }

  /* ---------- VSCode UI wiring (command center, sections, gear) --------- */
  function wireUI() {
    var cc = document.getElementById("cmdCenter");
    if (cc && typeof window.openPalette === "function") {
      cc.onclick = function () { window.openPalette("cmd"); };
      // The menubar is the pywebview drag region; keep clicks on the command
      // center from starting a window drag.
      cc.onmousedown = function (e) { e.stopPropagation(); };
    }
    var gear = document.getElementById("activityGear");
    if (gear) {
      gear.onclick = function () {
        if (typeof window.openAppearanceDialog === "function") window.openAppearanceDialog();
        else if (typeof window.openPalette === "function") window.openPalette("cmd");
      };
    }
    Array.prototype.forEach.call(document.querySelectorAll(".sb-section-title"), function (t) {
      t.addEventListener("click", function () {
        var sec = t.parentNode;
        var body = sec.querySelector(".sb-section-body");
        var chev = t.querySelector(".codicon");
        if (!body) return;
        var collapsed = !body.hidden;
        body.hidden = collapsed;
        if (chev) {
          chev.classList.toggle("codicon-chevron-right", collapsed);
          chev.classList.toggle("codicon-chevron-down", !collapsed);
        }
        sec.classList.toggle("collapsed", collapsed);
      });
    });
    // NOTE: the sidebar intentionally has no "Open Editors" section (only
    // the folder tree + outline); updateOpenEditors was removed with it.
  }

  /* ---------- boot ------------------------------------------------------ */
  function register() {
    paneList().forEach(function (el) {
      var id = el.getAttribute("data-pane");
      if (!id || PANES[id]) return;
      PANES[id] = {
        id: id, el: el,
        title: el.getAttribute("data-pane-title") || id,
        kind: el.getAttribute("data-pane-kind") || "generic",
        origin: { parent: el.parentNode, next: el.nextSibling },
        child: null, mode: null, token: null, url: null, fullUrl: null,
        windowKind: null, opened: false, minimized: false, maximized: false
      };
      order.push(id);
      injectTools(PANES[id]);
    });
  }

  function boot() {
    clearPersistedOnBoot();
    register();
    wireUI();
    // Re-register if app.js injects new panes later.
    window.setInterval(register, 2500);
    // Autosave every distinct layout so "恢复到上次布局" always has a target.
    lastLayoutJson = JSON.stringify(layoutSnapshot());
    recordLayout(layoutSnapshot());
    window.setInterval(function () {
      var cur = layoutSnapshot();
      var j = JSON.stringify(cur);
      if (j !== lastLayoutJson) { lastLayoutJson = j; recordLayout(cur); }
    }, 800);
    window.Layout = {
      snapshot: layoutSnapshot,
      defaultLayout: layoutDefault,
      apply: applyLayout,
      reset: layoutReset,
      restoreLast: layoutRestoreLast
    };
    window.Dock = {
      pop: pop, dock: dock, dockAll: dockAll,
      restore: restore, close: closePane,
      minimize: function (id) {
        var r = PANES[id]; if (!r) return false;
        if (!r.minimized) toggleMinimize(r);
        return true;
      },
      maximize: function (id) {
        var r = PANES[id]; if (!r) return false;
        if (!r.maximized) toggleMaximize(r);
        return true;
      },
      isMinimized: function (id) { return !!(PANES[id] && PANES[id].minimized); },
      isMaximized: function (id) { return !!(PANES[id] && PANES[id].maximized); },
      isPopped: function (id) { return !!(PANES[id] && PANES[id].mode); },
      mode: function (id) { return PANES[id] ? PANES[id].mode : null; },
      panes: function () { return order.slice(); },
      popped: function () { return order.filter(function (id) { return !!PANES[id].mode; }); },
      windows: function () {
        return order.filter(function (id) { return !!PANES[id].mode; }).map(function (id) {
          var r = PANES[id];
          return { id: id, mode: r.mode, kind: r.windowKind,
                   token: r.token, url: r.url, opened: r.opened };
        });
      },
      lastWindow: function () { return lastWindow ? Object.assign({}, lastWindow) : null; }
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
