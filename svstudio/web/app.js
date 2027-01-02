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
 * SystemVerilogStudio — frontend (VSCode-style workbench, vanilla JS)
 *  - Left sidebar: file explorer + "Open Project"
 *  - Activity bar switches the MAIN area between Editor / Metrics /
 *    Recommendations / History / Graph
 *  - Draggable splitters resize the sidebar and the bottom panel
 * ==========================================================================*/
"use strict";

const VS = "vendor/monaco-vs/vs";

// Cloud configuration (injected by config.js). Empty API_BASE => same-origin,
// which keeps the original local `127.0.0.1:8765` webapp behaviour.
const API_BASE = (window.SV_CLOUD && window.SV_CLOUD.API_BASE) || "";
const WS_BASE = (window.SV_CLOUD && window.SV_CLOUD.WS_BASE) || "";

const State = {
  root: null,
  tree: [],
  allFiles: [],
  activeView: "explorer",          // explorer | metrics | recommend | graph | search | chat
  panel: { open: true, tab: "problems" },
  models: new Map(),
  activePath: null,
  metrics: null,
  problems: [],
  diagnostics: {},   // path -> [{line,col,end_line,end_col,severity,message}]
  recommendations: [],
  graphBefore: null,
  graphNet: null,
  graphJson: null,        // 最近一次 /api/graph 响应（供分层/折叠开关重渲染）
  graphLayered: true,     // 分层布局开关（按 level 竖向分层）
  graphFold: false,       // 按文件折叠开关（group 聚类）
  decorations: [],
  dirty: new Set(),  // paths with unsaved changes
  searchQuery: "",   // last "在项目中查找" query
  simTop: "",        // last used Verilator top module
  compileOptions: "",   // free-form compile flags (txt), persisted in .svstudio
  runOptions: "",       // free-form runtime flags/plusargs (txt), persisted in .svstudio
  projectFile: "",      // associated .svstudio project file path (project-relative or absolute)
  projectFiles: [],     // top-level *.svstudio files indexed when a folder is opened
  compileLog: "",       // latest compile transcript (Compile Log bottom-panel tab)
  sourceLink: true,     // waveform double-click -> RTL source
  debug: null,          // active GUI debug session summary
  debugTime: 0,         // current debug cursor time
  debugBreakpoints: [], // [{kind:'time'|'signal'|'severity'|'phase', ...}]
  debugSignal: "",      // signal selected in waveform / hierarchy
  waveCursor: null,     // user-selected waveform A cursor (absolute ticks)
  livePause: null,      // /api/pause/start session descriptor
  liveInfo: null,       // protocol-2 INFO from the live pause service
  liveMode: false,      // true when GUI Debug is attached to a live session
  // Ask the toolchain to narrate its build (iverilog -v). Off by default —
  // a normal compile stays quiet; users chasing a build issue turn it on
  // from Run > 详细编译日志. Persisted so the choice survives a reload.
  verboseLog: localStorage.getItem('sv.verboseLog') === '1',
  lastWaveform: "",  // path of the most recent simulation waveform
  config: null,      // cached project config (.svproject.json)
  settings: null,    // global IDE preferences (/api/settings), applied on first paint
};

const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));
// Full HTML escaping (incl. quotes) — file names / log lines are frequently
// interpolated into attribute values such as value="${esc(w)}", so escaping
// only & < > left an attribute-injection surface. INTERFACES.md review P1-2.
const esc = (s) =>
  String(s == null ? "" : s).replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const sevIcon = (sev) =>
  ({ critical: "codicon-error", high: "codicon-warning", medium: "codicon-info", low: "codicon-info" }[sev] || "codicon-info");
const sevRank = { critical: 3, high: 2, medium: 1, low: 0 };

// ============ Menu definitions ============
const SV = (a) => a; // NOOP placeholder for menu actions that use named functions
// No placeholder alerts: an unknown action is a real bug, surface it in the
// status bar + console so QA can see it without a blocking modal.
function showComingSoon(msg) {
  const text = t('未知命令：') + msg;
  if (typeof setStatus === 'function') setStatus(text);
  console.warn(text);
}
// Menus are grouped by BUSINESS SCENARIO (not by technical action), so a
// verification engineer finds each capability where the workflow lives:
//   项目(project) → 编码(code) → 理解(understand) → 验证(verify) → 调试(debug)
//   → 协作(collaborate); 界面(ui) / 帮助(help) are persistent right-aligned groups.
// Regression is folded into 验证 (it is a subset of verification); smart-refactor /
// refactor-history / the three design-understanding views live under 理解.
// Keys MUST stay in sync with the buttons' data-menu in index.html.
const MENUS = {
  project: [
    { label: '新建文件', shortcut: 'Ctrl+N', action: 'newFile' },
    { sep: true },
    { label: '打开文件', shortcut: 'Ctrl+O', action: 'openFile' },
    { label: '打开文件夹', shortcut: 'Ctrl+K O', action: 'openFolder' },
    { label: '打开项目…', shortcut: 'Ctrl+Shift+O', action: 'openProjectFile' },
    { label: '最近', shortcut: '', submenu: [], isRecent: true },
    { sep: true },
    { label: '保存', shortcut: 'Ctrl+S', action: 'save' },
    { label: '保存项目…', shortcut: 'Ctrl+Alt+S', action: 'saveProjectStudio' },
    { sep: true },
    { label: '退出', shortcut: 'Alt+F4', action: 'exitApp' },
  ],
  code: [
    { label: '撤销', shortcut: 'Ctrl+Z', action: () => { if(_ed)_ed.trigger('source','undo'); } },
    { label: '重做', shortcut: 'Ctrl+Shift+Z', action: () => { if(_ed)_ed.trigger('source','redo'); } },
    { sep: true },
    { label: '剪切', shortcut: 'Ctrl+X', action: () => document.execCommand('cut') },
    { label: '复制', shortcut: 'Ctrl+C', action: () => document.execCommand('copy') },
    { label: '粘贴', shortcut: 'Ctrl+V', action: () => document.execCommand('paste') },
    { sep: true },
    { label: '查找', shortcut: 'Ctrl+F', action: () => { if(_ed)_ed.trigger('source','actions.find'); } },
    { label: '替换', shortcut: 'Ctrl+H', action: () => { if(_ed)_ed.trigger('source','editor.action.startFindReplaceAction'); } },
    { sep: true },
    { label: '格式化文档', shortcut: 'Alt+Shift+F', action: 'formatDocument' },
    { sep: true },
    // Refactoring lives under Edit: it is a source-code transformation.
    { label: '重构', shortcut: '', submenu: [
      { label: '智能重构', shortcut: 'Ctrl+Shift+A', action: () => switchView('recommend') },
      { label: '重构历史', shortcut: 'Ctrl+Alt+H', action: () => { togglePanel(true); switchPanelTab('history'); } },
      { sep: true },
      { label: '重命名符号', shortcut: 'F2', action: 'renameSymbol' },
      { label: '提取模块…', shortcut: 'Ctrl+Shift+X', action: 'extractModule' },
      { label: '提取端口…', shortcut: 'Ctrl+Shift+T', action: 'extractPort' },
    ]},
    { sep: true },
    { label: 'Vim 模式', shortcut: 'Ctrl+Alt+V', action: () => toggleVim() },
  ],
  understand: [
    { label: '文件结构', shortcut: 'Ctrl+Shift+E', action: () => openExplorer() },
    { label: '模块视图', shortcut: 'Ctrl+Shift+M', action: () => switchView('metrics') },
    { label: '设计类图', shortcut: 'Ctrl+Shift+G', action: () => switchView('graph') },
    { label: '在项目中查找', shortcut: 'Ctrl+Shift+F', action: () => switchView('search') },
  ],
  verify: [
    { label: 'Autorun (编译并运行)', shortcut: 'Ctrl+Shift+R', action: 'autorun' },
    { sep: true },
    { label: '编译 (Compile)', shortcut: 'Ctrl+Shift+B', action: 'runCompile' },
    { label: '仿真 (Simulate)', shortcut: 'F5', action: 'runSimulate' },
    { label: '运行 (Run)', shortcut: 'Ctrl+Shift+U', action: 'runAll' },
    { label: '停止', shortcut: 'Shift+F5', action: 'runStop' },
    { label: '静态检查 (Lint)', shortcut: 'Ctrl+Shift+L', action: 'runLint' },
    { label: '详细编译日志 (Verbose)', shortcut: 'Ctrl+Alt+L', action: 'toggleVerboseLog' },
    { sep: true },
    { label: '编译选项…', shortcut: '', action: 'compileOptions' },
    { label: '仿真选项…', shortcut: '', action: 'runOptions' },
    { sep: true },
    { label: '仿真配置...', shortcut: '', submenu: [
      { label: '仿真器选择', shortcut: '', action: 'runConfigSimulator' },
      { label: 'Filelist', shortcut: '', action: 'runConfigFilelist' },
      { label: '仿真参数', shortcut: '', action: 'runConfigParams' },
      { label: '保存配置', shortcut: '', action: 'runConfigSave' },
    ]},
    { sep: true },
    { label: '运行回归', shortcut: 'F6', action: 'regressRun' },
    { label: '停止回归', shortcut: 'Shift+F6', action: 'regressStop' },
    { sep: true },
    { label: '回归方式', shortcut: '', submenu: [
      { label: '本机 (Local)', shortcut: '', action: 'regressModeLocal' },
      { label: '集群 (Cluster)', shortcut: '', action: 'regressModeCluster' },
    ]},
    { sep: true },
    { label: '回归配置...', shortcut: '', submenu: [
      { label: '回归列表', shortcut: '', action: 'regressConfigList' },
      { label: '超时设置', shortcut: '', action: 'regressConfigTimeout' },
      { label: '并发数', shortcut: '', action: 'regressConfigJobs' },
      { label: '保存配置', shortcut: '', action: 'regressConfigSave' },
    ]},
    { sep: true },
    { label: '查看报告', shortcut: '', action: 'regressReport' },
    { label: '设置门禁', shortcut: '', action: 'regressGate' },
    { label: '覆盖率报告', shortcut: '', action: 'openCoverage' },
  ],
  debug: [
    { label: 'GUI 调试 (UVM)', shortcut: 'F9', action: 'debugStart' },
    { label: '波形调试', shortcut: 'Alt+W', action: 'debugWaveform' },
    { sep: true },
    { label: '单步 (下一事件)', shortcut: 'F10', action: 'debugStep' },
    { label: '继续 (至断点)', shortcut: 'F8', action: 'debugContinue' },
    { label: '完成', shortcut: 'Shift+F11', action: 'debugFinish' },
    { label: '重启调试', shortcut: 'Ctrl+Shift+F5', action: 'debugRestart' },
    { label: '在当前时刻添加断点', shortcut: 'F12', action: 'debugAddBreakpoint' },
    { sep: true },
    { label: '日志', shortcut: '', submenu: [
      { label: '编译日志', shortcut: '', action: 'showCompileLog' },
      { label: '仿真日志', shortcut: '', action: 'showSimLog' },
    ]},
  ],
  collaborate: [
    { label: 'Git', shortcut: '', submenu: [
      { label: '查看更改 (Diff)', shortcut: 'Ctrl+Alt+D', action: 'gitShowChanges' },
      { label: '提交', shortcut: 'Ctrl+Alt+C', action: 'gitCommit' },
      { label: '推送/拉取', shortcut: 'Ctrl+Alt+P', action: 'gitPushPull' },
      { label: '分支管理', shortcut: 'Ctrl+Alt+B', action: 'gitBranch' },
    ]},
    { sep: true },
    { label: '同步云端', shortcut: 'Ctrl+Alt+Y', action: 'syncCloud' },
    { sep: true },
    { label: '打开 AI 聊天', shortcut: 'Ctrl+Alt+A', action: 'openAIChat' },
  ],
  ui: [
    { label: '资源管理器', shortcut: 'Ctrl+B', action: 'toggleSidebar' },
    { label: '底部面板', shortcut: 'Ctrl+J', action: 'togglePanel' },
    { label: '命令面板', shortcut: 'Ctrl+Shift+P', action: () => openPalette('cmd') },
    { sep: true },
    { label: '布局', shortcut: '', submenu: [
      { label: '恢复默认布局', shortcut: '', action: 'layoutReset' },
      { label: '恢复到上次布局', shortcut: '', action: 'layoutRestoreLast' },
    ]},
    { sep: true },
    { label: '语言', shortcut: '', submenu: [
      { label: 'English', shortcut: '', action: 'setLangEn' },
      { label: 'Deutsch', shortcut: '', action: 'setLangDe' },
      { label: '中文', shortcut: '', action: 'setLangZh' },
    ]},
  ],
  help: [
    { label: '键盘快捷方式', shortcut: 'Ctrl+K Ctrl+S', action: 'keyboardShortcuts' },
    { label: '快捷键参考', shortcut: '', action: 'showShortcuts' },
    { label: '使用说明', shortcut: '', action: () => window.open('/') },
    { sep: true },
    { label: '外观设置…', shortcut: 'Ctrl+,', action: () => openAppearanceDialog() },
    { sep: true },
    { label: '关于 SystemVerilogStudio', shortcut: '', action: 'showAbout' },
    { label: '报告问题', shortcut: '', action: () => window.open('https://github.com/issues') },
    { label: '检查更新', shortcut: '', action: 'checkUpdate' },
  ],
};

/* ---------------- Editable keyboard shortcuts (VS Code-style) ----------------
 * Every MENUS command gets a stable id; overrides live in localStorage and are
 * applied to both the menu display and the global key dispatcher. Chords such
 * as "Ctrl+K O" are supported (prefix chord + second keystroke). */
const KB_STORE_KEY = 'svstudio.keybindings.v1';
const COMMANDS = [];
(function indexCommands() {
  const walk = (items, menuKey, path) => {
    (items || []).forEach((item, idx) => {
      if (item.sep) return;
      const id = (typeof item.action === 'string')
        ? 'act:' + item.action
        : 'menu:' + menuKey + ':' + path + idx + ':' + item.label;
      item._kbId = id;
      COMMANDS.push({ id, menuKey, item });
      if (item.submenu) walk(item.submenu, menuKey, path + idx + '>');
    });
  };
  Object.keys(MENUS).forEach(k => walk(MENUS[k], k, ''));
})();

function loadKeybindOverrides() {
  try { return JSON.parse(localStorage.getItem(KB_STORE_KEY) || '{}') || {}; }
  catch (_) { return {}; }
}
let _kbOverrides = loadKeybindOverrides();
function saveKeybindOverrides() {
  try { localStorage.setItem(KB_STORE_KEY, JSON.stringify(_kbOverrides)); } catch (_) {}
}
function getShortcut(item) {
  if (item && item._kbId && _kbOverrides[item._kbId]) return _kbOverrides[item._kbId];
  return (item && item.shortcut) || '';
}
function normCombo(s) {
  return String(s).split('+')
    .map(p => p.length === 1 ? p.toUpperCase() : p).join('+');
}
function normChords(sc) {
  return String(sc).trim().split(/\s+/).map(normCombo).join(' ');
}
function comboFromEvent(e) {
  const parts = [];
  if (e.ctrlKey) parts.push('Ctrl');
  if (e.altKey) parts.push('Alt');
  if (e.shiftKey) parts.push('Shift');
  if (e.metaKey) parts.push('Cmd');
  let key = e.key;
  if (key === ' ') key = 'Space';
  else if (key.length === 1) key = key.toUpperCase();
  parts.push(key);
  return normCombo(parts.join('+'));
}
let _kbMap = new Map(); // 'ctrl+k o' -> command entry
function rebuildKbMap() {
  _kbMap = new Map();
  COMMANDS.forEach(c => {
    const sc = getShortcut(c.item);
    if (!sc) return;
    const key = normChords(sc);
    if (!_kbMap.has(key)) _kbMap.set(key, c);
  });
}
rebuildKbMap();
let _kbChord = { prefix: '', until: 0 };
function runCommand(cmd) {
  if (!cmd) return;
  const item = cmd.item;
  closeAllMenus();
  if (typeof item.action === 'function') item.action();
  else if (typeof item.action === 'string') handleMenuAction(item.action);
}

/* ---------------- API ---------------- */
// All API calls are prefixed with API_BASE so the same frontend can target a
// remote cloud gateway (set window.SV_CLOUD.API_BASE / ?api=) while keeping
// full backward compatibility with the local webapp (empty prefix).
async function apiGet(p) {
  const r = await fetch(API_BASE + p);
  if (!r.ok) {
    const j = await r.json().catch(() => ({}));
    throw new Error(j.error || j.message || r.statusText);
  }
  return r.json();
}
async function apiPost(p, body) {
  const r = await fetch(API_BASE + p, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  if (!r.ok) {
    const j = await r.json().catch(() => ({}));
    throw new Error(j.error || j.message || r.statusText);
  }
  return r.json();
}
async function apiPut(p, body) {
  const r = await fetch(API_BASE + p, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  if (!r.ok) {
    const j = await r.json().catch(() => ({}));
    throw new Error(j.error || j.message || r.statusText);
  }
  return r.json();
}

/* ---------------- Cloud WebSocket (reserved, P0) ----------------
 * Real-time collaboration (cursor presence, live refactor logs) is a P2
 * feature. The gateway exposes a placeholder GET /ws. This stub is wired so
 * that setting window.SV_CLOUD.WS_BASE will later connect here without
 * touching the rest of the app. P0: no-op when WS_BASE is empty.
 */
let _cloudWs = null;
function cloudWsConnect() {
  if (!WS_BASE || _cloudWs) return;
  try {
    _cloudWs = new WebSocket(WS_BASE);
    _cloudWs.onmessage = (e) => {
      // P0: just log; real handling lands with the collaboration feature.
      console.debug("[SV_CLOUD ws]", e.data);
    };
    _cloudWs.onerror = () => { _cloudWs = null; };
  } catch (_) {
    _cloudWs = null;
  }
}

/* ---------------- Monaco ---------------- */
function initMonaco() {
  return new Promise((resolve, reject) => {
    if (window.monaco) return resolve();
    require.config({ paths: { vs: VS } });
    require(["vs/editor/editor.main"], () => {
      if (!monaco.languages.getLanguages().some((l) => l.id === "systemverilog")) {
        monaco.languages.register({ id: "systemverilog" });
        monaco.languages.setMonarchTokensProvider("systemverilog", SV_MONARCH);
      }
      resolve();
    }, reject);
  });
}

const SV_MONARCH = {
  keywords: ["module","endmodule","interface","endinterface","package","endpackage","class","endclass",
    "function","endfunction","task","endtask","begin","end","if","else","case","endcase","for","while",
    "repeat","forever","always","always_ff","always_comb","always_latch","assign","input","output","inout",
    "reg","wire","logic","bit","byte","int","integer","parameter","localparam","posedge","negedge",
    "generate","endgenerate","import","export","typedef","enum","struct","union","return","break","continue",
    "fork","join","initial","final","assert","cover","property","endproperty","program","endprogram",
    "extends","virtual","automatic"],
  typeKeywords: ["reg","wire","logic","bit","byte","int","integer","shortint","longint","real","realtime","time","signed","unsigned","string"],
  operators: ["=","<=",">=","==","!=","&&","||","!","~","&","|","^","+","-","*","/","%","?","<",">","<<",">>",">>>","->","#"],
  symbols: /[=><!~?:&|+\-*/^%]+/,
  tokenizer: {
    root: [
      [/[a-zA-Z_]\w*/, { cases: { "@keywords": "keyword", "@typeKeywords": "type", "@default": "identifier" } }],
      [/\d+\.\d+([eE][-+]?\d+)?/, "number.float"],
      [/\d+/, "number"],
      [/"([^"\\]|\\.)*$/, "string.invalid"],
      [/"/, "string", "@string"],
      [/'/, "string", "@string"],
      [/\/\/.*$/, "comment"],
      [/\/\*/, "comment", "@comment"],
      [/@symbols/, "operator"],
    ],
    string: [[/[^"]+/, "string"], [/"/, "string", "@pop"]],
    comment: [[/[^\/*]+/, "comment"], [/\*\//, "comment", "@pop"], [/[/*]/, "comment"]],
  },
};

/* ---------------- Project / tree ---------------- */
async function chooseProject() {
  // 1) Desktop shell (pywebview exe): the native folder picker is exposed via
  //    the js_api object as window.pywebview.api.pick_folder(). It shows the
  //    real Windows explorer-style dialog and returns the absolute path (or
  //    null if cancelled). NOTE: we must NOT call pywebview's
  //    webview.windows[0].create_file_dialog here — that path crashes
  //    cross-thread and silently returns null.
  try {
    if (window.pywebview && window.pywebview.api &&
        typeof window.pywebview.api.pick_folder === "function") {
      const root = await window.pywebview.api.pick_folder();
      if (root) await openProject(root);
      return; // picked or cancelled — do not fall through to manual prompt
    }
  } catch (_) { /* fall through to HTTP / manual fallback */ }

  // 2) Browser / VSCode webview fallback: ask the backend (returns {root:null}
  //    when there is no native shell), then prompt for the absolute path.
  let root = null;
  try {
    const r = await apiGet("/api/pick_folder");
    root = r && r.root;
  } catch (_) {}
  if (root) { await openProject(root); return; }
  const manual = window.prompt(t("请输入项目根目录的绝对路径："), State.root || "");
  if (manual) await openProject(manual.trim());
}

async function openProject(root) {
  try {
    // A fresh project starts with no user view interaction, so the background
    // waveform auto-open is allowed again.
    _viewTouchedByUser = false;
    const info = await apiPost("/api/open", { root });
    State.root = info.root;
    State.projectFiles = Array.isArray(info.project_files) ? info.project_files.slice() : [];
    setStatus(t('已打开：{0}（{1} 个文件）', info.root, info.files), true);
    await loadTree();
    // Restore compile/run options (and the associated project file) from the
    // project's .svstudio descriptor if one exists, so normal app restarts
    // keep the user's compile/run option txt. Top-level *.svstudio files were
    // indexed by the backend (/api/open -> project_files); pick the folder's
    // own descriptor first, otherwise the first indexed project file.
    State.projectFile = '';
    State.compileOptions = '';
    State.runOptions = '';
    try {
      const own = basename(State.root) + '.svstudio';
      const candidates = State.projectFiles.length ? State.projectFiles : [own];
      const pick = candidates.find((n) => String(n).toLowerCase() === own.toLowerCase()) || candidates[0];
      if (pick) {
        const pf = await apiPost('/api/project_file', { path: pick });
        const pd = (pf && pf.data) || {};
        if (pd.root) {
          State.projectFile = pf.path;
          State.compileOptions = pd.compileOptions || '';
          State.runOptions = pd.runOptions || '';
        }
      }
    } catch (_) {}
    await showEditor();
    // Background, non-blocking project analysis (metrics + recommendations).
    // Replaced the old `await refreshAnalysis()` which froze the UI on large
    // projects by running the full analysis synchronously on every open.
    refreshAnalysis({ announce: true });
    // If a previous simulation already produced waveforms/logs in this project,
    // surface them immediately (the user complained the waveform view stayed
    // empty). Guarded by the "自动加载最近波形" preference (checked by default).
    if ($("#waveformAuto") && $("#waveformAuto").checked) maybeOpenWaveform();
  } catch (e) {
    setStatus("打开失败：" + e.message, false);
  }
}

async function loadTree() {
  const data = await apiGet("/api/tree");
  State.tree = data.tree || [];
  State.allFiles = [];
  collectFiles(State.tree, State.allFiles);
  renderTree(State.tree, $("#explorerTree"), 0);
  $("#explorerRoot").textContent = basename(State.root);
}
function collectFiles(nodes, out) {
  for (const n of nodes) {
    if (n.type === "file") out.push(n.path);
    else if (n.children) collectFiles(n.children, out);
  }
}
function basename(p) { return p.replace(/[\\/]$/, "").split(/[\\/]/).pop(); }

function renderTree(nodes, container, depth) {
  container.innerHTML = "";
  const walk = (items, parentEl, d) => {
    for (const it of items) {
      const row = document.createElement("div");
      row.className = "tnode " + it.type;
      const isDir = it.type === "dir";
      const twist = document.createElement("span");
      twist.className = "twist codicon " + (isDir ? "codicon-chevron-right" : "");
      const icon = document.createElement("span");
      const isProjectFile = !isDir && /\.svstudio$/i.test(it.name);
      icon.className = "ic codicon " + (isDir ? "codicon-folder" : (isProjectFile ? "codicon-settings-gear" : "codicon-file-code"));
      const label = document.createElement("span");
      label.className = "label"; label.textContent = it.name;
      row.append(twist, icon, label);
      row.style.paddingLeft = 6 + d * 12 + "px";
      parentEl.appendChild(row);

      if (isDir) {
        const childWrap = document.createElement("div");
        parentEl.appendChild(childWrap);
        let expanded = false;
        row.onclick = () => {
          expanded = !expanded;
          row.classList.toggle("open", expanded);
          if (expanded && !childWrap.childElementCount && it.children) walk(it.children, childWrap, d + 1);
          childWrap.style.display = expanded ? "block" : "none";
        };
        if (d === 0) {
          expanded = true; row.classList.add("open");
          if (it.children) walk(it.children, childWrap, d + 1);
        }
      } else {
        row.onclick = () => openFile(it.path).then(showEditor);
        row.oncontextmenu = (e) => { e.preventDefault(); fileCtxMenu(e, it.path); };
      }
    }
  };
  walk(nodes, container, depth);
}

/* ---------------- Editor (multi-tab) ---------------- */
async function openFile(path) {
  if (!State.activePath && !State.models.size) $("#emptyState").classList.remove("show");
  if (State.models.has(path)) { setActiveTab(path); return; }
  const data = await apiGet("/api/file?path=" + encodeURIComponent(path));
  await initMonaco();
  const model = monaco.editor.createModel(data.content, "systemverilog");
  model.onDidChangeContent(() => {
    State.dirty.add(path);
    updateTabLabel(path);
  });
  State.models.set(path, model);
  addTab(path);
  setActiveTab(path);
  updateStatusbar();
  // NOTE: opening a file must NOT trigger a full-project metrics/recommend
  // pass — that used to run on every file click and caused the infamous
  // "打开卡顿". Project-wide analysis runs once in the background after the
  // project opens (see openProject). Here we only do a fast per-file refresh
  // of the current scope's cyclomatic complexity for the status bar.
  try { updateScopeCc(path); } catch (e) { /* best-effort */ }
}

let _ed = null;
function addTab(path) {
  const tab = document.createElement("div");
  tab.className = "tab"; tab.dataset.path = path;
  tab.innerHTML = `<span class="codicon codicon-file-code"></span><span class="tablabel"></span>
    <span class="tabclose codicon codicon-close"></span>`;
  tab.querySelector(".tablabel").textContent = basename(path);
  tab.onclick = (e) => { if (e.target.closest(".tabclose")) closeTab(path); else setActiveTab(path); };
  $("#editorTabs").appendChild(tab);
}
function setActiveTab(path) {
  State.activePath = path;
  $$(".tab").forEach((t) => t.classList.toggle("active", t.dataset.path === path));
  if (!_ed) {
    _ed = monaco.editor.create($("#editor"), {
      model: State.models.get(path), language: "systemverilog",
      theme: (State.settings && State.settings.theme) || "vs-dark",
      automaticLayout: true,
      fontSize: (State.settings && State.settings.fontSize) || 13,
      minimap: { enabled: true }, scrollBeyondLastLine: false,
      renderWhitespace: "selection", tabSize: 2,
    });
    _ed.onDidChangeCursorPosition(updateStatusbar);
    _ed.onContextMenu((e) => editorCtxMenu(e));
    // Ctrl+S / Cmd+S — save current file. Delegates to ``doSaveCurrent`` so the
    // keybinding and the 文件 > 保存 menu entry share one implementation.
    // (standalone Monaco has no built-in "editor.action.save" command.)
    _ed.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () => { doSaveCurrent(); });
    // Ctrl+Tab / Cmd+Tab — cycle through open tabs
    _ed.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.Tab, () => {
      const paths = Array.from(State.models.keys());
      if (paths.length < 2) return;
      const idx = paths.indexOf(State.activePath);
      const next = paths[(idx + 1) % paths.length];
      setActiveTab(next);
    });
    // Auto-enable Vim mode if the user opted in via settings (runs once, when
    // the single editor instance is first created).
    applyVimFromSettings();
    // F12 — go to definition (ctags-style class/module/interface/method jump)
    _ed.addCommand(monaco.KeyCode.F12, async () => {
      const pos = _ed.getPosition();
      if (pos) await gotoDefinition(pos);
    });
    // Ctrl/⌘ + Click — same as F12, for mouse-driven navigation
    _ed.onMouseDown((e) => {
      if (e.event && (e.event.ctrlKey || e.event.metaKey) && e.target && e.target.position) {
        e.event.preventDefault();
        gotoDefinition(e.target.position);
      }
    });
  } else {
    _ed.setModel(State.models.get(path));
  }
  $("#breadcrumbs").innerHTML = breadcrumbs(path);
  updateStatusbar();
  highlightProblemsFor(path);
  loadDiagnostics(path);
}
function closeTab(path) {
  if (State.dirty.has(path) && !confirm(t("“{0}”有未保存的更改。确定关闭？", basename(path)))) return;
  State.dirty.delete(path);
  const m = State.models.get(path);
  if (m) m.dispose();
  State.models.delete(path);
  const tab = $(`.tab[data-path="${cssEsc(path)}"]`);
  if (tab) tab.remove();
  if (State.activePath === path) {
    const next = State.models.keys().next();
    if (!next.done) setActiveTab(next.value);
    else { State.activePath = null; if (_ed) _ed.setModel(null); $("#emptyState").classList.add("show"); }
  }
}
function cssEsc(s) { return s.replace(/["\\]/g, "\\$&"); }
function updateTabLabel(path) {
  const tab = $(`.tab[data-path="${cssEsc(path)}"]`);
  if (!tab) return;
  const label = tab.querySelector(".tablabel");
  const name = basename(path);
  label.textContent = State.dirty.has(path) ? `● ${name}` : name;
}
function breadcrumbs(path) {
  const parts = path.split(/[\\/]/);
  return parts.map((p, i) => `<span class="crumb">${esc(p)}</span>${i < parts.length - 1 ? '<span class="crumb sep">›</span>' : ""}`).join("");
}
function updateStatusbar() {
  if (!_ed || !State.activePath) return;
  const pos = _ed.getPosition();
  $("#sbFile").innerHTML = `<span class="codicon codicon-file"></span> ${esc(basename(State.activePath))}`;
  $("#sbPos").textContent = t('行 {0}, 列 {1}', pos.lineNumber, pos.column);
  const cc = currentScopeCc(pos.lineNumber);
  $("#sbCc").textContent = "CC " + (cc == null ? "—" : cc);
}
function currentScopeCc(line) {
  if (!State.metrics) return null;
  let best = null;
  for (const [file, fm] of Object.entries(State.metrics.files)) {
    if (file !== State.activePath) continue;
    for (const s of fm.scopes) {
      if (line >= s.start_line && line <= s.end_line) {
        if (!best || s.cyclomatic > best.cyclomatic) best = s;
      }
    }
  }
  return best ? best.cyclomatic : null;
}

/* ---------------- Vim mode (monaco-vim, MIT) ---------------- */
// The IDE uses a single Monaco instance `_ed` reused across tabs via
// setModel(), so Vim mode attaches once to `_ed` and survives file switches.
let _vimHandle = null;
let _vimStatusNode = null;
let _monacoVim = null;
let _monacoVimLoading = null;

function loadMonacoVim() {
  if (_monacoVim) return Promise.resolve(_monacoVim);
  if (_monacoVimLoading) return _monacoVimLoading;
  _monacoVimLoading = new Promise((resolve, reject) => {
    // monaco-vim's UMD only sets window.MonacoVim via its GLOBAL branch.
    // vs/loader.js sets define.amd, which would otherwise make monaco-vim take
    // the AMD branch (anonymous define, no global handle). We neutralize
    // define.amd for the duration of evaluation so it falls through to the
    // global branch; window.monaco is already ready (initMonaco ran), so
    // MonacoVim captures the real monaco. We restore define.amd afterwards so
    // Monaco's own loader state is untouched.
    const hadAmd = window.define && window.define.amd;
    if (window.define) window.define.amd = false;
    const s = document.createElement("script");
    s.src = "vendor/monaco-vim.js";
    s.onload = () => {
      if (window.define) window.define.amd = hadAmd;
      _monacoVim = window.MonacoVim || null;
      resolve(_monacoVim);
    };
    s.onerror = () => {
      if (window.define) window.define.amd = hadAmd;
      reject(new Error("monaco-vim load failed"));
    };
    document.head.appendChild(s);
  });
  return _monacoVimLoading;
}

async function toggleVim() {
  await initMonaco();
  if (!_ed) { setStatus("请先打开文件再开启 Vim 模式"); return; }
  if (_vimHandle) {
    _vimHandle.dispose();
    _vimHandle = null;
    if (_vimStatusNode) _vimStatusNode.style.display = "none";
    setStatus("已退出 Vim 模式");
    return;
  }
  const MV = await loadMonacoVim();
  if (!MV) { setStatus("Vim 模式加载失败"); return; }
  if (!_vimStatusNode) {
    _vimStatusNode = document.createElement("span");
    _vimStatusNode.id = "sbVim";
    _vimStatusNode.style.marginLeft = "8px";
    _vimStatusNode.style.fontWeight = "bold";
    const right = document.querySelector("#statusbar .sb-right");
    if (right) right.appendChild(_vimStatusNode);
  }
  // initVimMode attaches to the single editor instance; persists across tabs.
  _vimHandle = MV.initVimMode(_ed, _vimStatusNode);
  _vimStatusNode.style.display = "";
  setStatus("已进入 Vim 模式 (Esc 返回普通模式)");
}

// Reflect the persisted `vim_default_on` preference: turn Vim mode on
// automatically once the editor instance exists. Safe to call repeatedly
// (guarded by `_vimHandle`) and a no-op when the preference is off or the
// editor has not been created yet. Called from setActiveTab (after `_ed` is
// created) and after loadSettings resolves, so it fires regardless of which
// finishes first.
function applyVimFromSettings() {
  if (!State.settings || !State.settings.vim_default_on) return;
  if (!_ed || _vimHandle) return;
  toggleVim();
}

/* ---------------- View switching ---------------- */
// Set once the user actively picks a view. Background automation must never
// steal focus back after that point (e.g. the async waveform auto-open racing
// a click on the Explorer icon right after the project loads).
let _viewTouchedByUser = false;
function switchView(view, fromUser = true) {
  if (fromUser) _viewTouchedByUser = true;
  // Waveform and logs live in the bottom panel as tabs, not as a full-area
  // view: opening "waveform" raises the bottom panel on its wave tab while the
  // upper source/feature area stays where it is.
  if (view === "waveform") {
    State.activeView = "waveform";
    $$("#activitybar .act").forEach((b) => b.classList.toggle("active", b.dataset.view === "waveform"));
    if (window.Dock && window.Dock.restore) window.Dock.restore("panel");
    togglePanel(true);
    switchPanelTab("wave");
    loadWaveformView();
    return;
  }
  State.activeView = view;
  $$("#activitybar .act").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  const featureViews = { metrics: "view-metrics", recommend: "view-recommend", graph: "view-graph", chat: "view-chat", search: "view-search", coverage: "view-coverage", debug: "view-debug" };
  if (featureViews[view]) {
    $("#editorArea").classList.add("hidden");
    $("#featureArea").classList.remove("hidden");
    $$(".feature-view").forEach((v) => v.classList.toggle("hidden", v.id !== featureViews[view]));
    if (view === "metrics") loadMetrics();
    if (view === "recommend") loadRecommendations();
    if (view === "graph") showGraph();
    if (view === "search") enterSearchView();
    if (view === "coverage") loadCoverage();
  } else {
    // explorer / search -> show the editor
    showEditor();
  }
}
function showEditor() {
  State.activeView = "explorer";
  $$("#activitybar .act").forEach((b) => b.classList.toggle("active", b.dataset.view === "explorer"));
  $("#editorArea").classList.remove("hidden");
  $("#featureArea").classList.add("hidden");
  if (_ed) setTimeout(() => _ed.layout(), 0);
}
// Open the file explorer (primary sidebar) and focus it. Bound to both the
// View menu "项目文件结构" (Ctrl+Shift+E) and the activity-bar explorer icon,
// so the label and the shortcut always agree on what they do.
function openExplorer() {
  const p = $("#primarySidebar");
  if (p.style.display === "none") { p.style.display = "flex"; $("#sbResizer").style.display = "block"; }
  State.activeView = "explorer";
  $$("#activitybar .act").forEach((b) => b.classList.toggle("active", b.dataset.view === "explorer"));
}

/* ---------------- Analysis: metrics -> problems ---------------- */
// Lightweight, network-free update of the status-bar cyclomatic-complexity
// indicator for the active file. Pulls from the (background-populated) project
// metrics cache so it never blocks the UI.
function updateScopeCc(path) {
  const el = document.getElementById('sbCc');
  if (!el) return;
  const fm = State.metrics && State.metrics.files && State.metrics.files[path];
  if (!fm || !fm.scopes || !fm.scopes.length) { el.textContent = 'CC —'; return; }
  const maxCc = Math.max.apply(null, fm.scopes.map((s) => s.cyclomatic || 0));
  el.textContent = 'CC ' + maxCc;
}

async function refreshAnalysis(opts = {}) {
  // Run project-wide metrics + recommendations in the background. Intentionally
  // NOT awaited by openProject so the IDE opens instantly; heavy AXI4-scale
  // projects no longer freeze the UI on open / file switch.
  // `announce` is only used on project open: an explicit refresh (e.g. after a
  // rename) must NOT overwrite the just-displayed "重命名完成" status.
  const announce = !!opts.announce;
  if (announce) setStatus('后台分析中…（复杂度度量 + 智能重构）', true);
  try { await loadMetrics(); } catch (e) { console.warn("metrics", e); }
  try { await loadRecommendations(); } catch (e) { console.warn("rec", e); }
  if (announce) setStatus('后台分析完成');
}
async function loadMetrics() {
  const data = await apiGet("/api/metrics");
  State.metrics = data;
  $("#metricsSummary").textContent = t('项目文件 {0} · 总 NLOC {1} · 总圈复杂度 {2} · 作用域 {3}',
    data.summary.files, data.summary.total_nloc, data.summary.total_cc, data.summary.scope_count);
  renderMetricsList(data);
  buildProblems(data);
}
function renderMetricsList(data) {
  const rows = [];
  for (const [file, fm] of Object.entries(data.files))
    for (const s of fm.scopes) rows.push({ file, s });
  rows.sort((a, b) => sevRank[b.s.severity] - sevRank[a.s.severity] || b.s.cyclomatic - a.s.cyclomatic);
  $("#metricsListView").innerHTML = rows.map(({ file, s }) => `
    <div class="row sev-${s.severity}" data-file="${esc(file)}" data-line="${s.start_line}">
      <span class="ric codicon ${sevIcon(s.severity)}"></span>
      <div class="rbody">
        <div class="rtitle">${esc(s.name)} <span style="color:#888">(${esc(s.kind)})</span></div>
        <div class="rmeta">CC ${s.cyclomatic} · NLOC ${s.nloc} · ${t('嵌套')} ${s.nesting} · ${t('端口')} ${s.ports} · ${t('参数')} ${s.params}</div>
        <div class="rfile">${esc(basename(file))}</div>
      </div>
    </div>`).join("");
  $$("#metricsListView .row").forEach((r) => r.onclick = () => {
    showEditor(); openFile(r.dataset.file).then(() => jumpTo(r.dataset.file, parseInt(r.dataset.line, 10), 1));
  });
  // High-severity count is shown in the view header, not as an activity-bar dot.
  if (State.activePath) updateScopeCc(State.activePath);
}
function buildProblems(data) {
  const rows = [];
  for (const [file, fm] of Object.entries(data.files))
    for (const s of fm.scopes) {
      const msg = problemMessage(s);
      if (msg) rows.push({ file, s, msg, sev: s.severity });
    }
  rows.sort((a, b) => sevRank[b.sev] - sevRank[a.sev]);
  State.problems = rows;
  $("#problemsCount").textContent = rows.length ? `(${rows.length})` : "";
  $("#sbProblems").innerHTML = `<span class="codicon codicon-warning"></span> ${rows.length}`;
  $("#problemsList").innerHTML = rows.map(({ file, s, msg, sev }) => `
    <div class="row sev-${sev}" data-file="${esc(file)}" data-line="${s.start_line}">
      <span class="ric codicon ${sevIcon(sev)}"></span>
      <div class="rbody">
        <div class="rtitle">${esc(msg)}</div>
        <div class="rfile">${esc(basename(file))}:${s.start_line} · ${esc(s.name)} (${esc(s.kind)})</div>
      </div>
    </div>`).join("");
  $$("#problemsList .row").forEach((r) => r.onclick = () => {
    showEditor(); openFile(r.dataset.file).then(() => jumpTo(r.dataset.file, parseInt(r.dataset.line, 10), 1));
  });
}
function problemMessage(s) {
  if (s.severity === "critical") return t('圈复杂度过高 ({0} > 20)，建议拆分', s.cyclomatic);
  if (s.severity === "high") return t('圈复杂度偏高 ({0} > 10)', s.cyclomatic);
  if (s.severity === "medium") return t('圈复杂度中等 ({0} > 6)', s.cyclomatic);
  if (s.nesting >= 5) return t('嵌套过深 ({0} 层)', s.nesting);
  return null;
}
function highlightProblemsFor(path) {
  if (!_ed || !State.problems.length) return;
  const decos = State.problems
    .filter((p) => p.file === path)
    .map((p) => ({ range: new monaco.Range(p.s.start_line, 1, p.s.start_line, 1),
      options: { isWholeLine: true, className: "prob-" + p.sev, glyphMarginClassName: "prob-glyph-" + p.sev } }));
  State.decorations = _ed.deltaDecorations(State.decorations, decos);
}

/* ---------------- L2: real-time diagnostics (Monaco markers) ---------------- */
async function loadDiagnostics(path) {
  if (!path) return;
  try {
    const data = await apiPost("/api/diagnostics", { path });
    State.diagnostics[path] = data.diagnostics || [];
  } catch (e) {
    State.diagnostics[path] = [];
  }
  applyDiagnostics(path);
  renderDiagnostics();
}
function applyDiagnostics(path) {
  const m = State.models.get(path);
  if (!m) return;
  const diags = State.diagnostics[path] || [];
  const markers = diags.map((d) => ({
    severity: d.severity === 1 ? monaco.MarkerSeverity.Error
                               : monaco.MarkerSeverity.Warning,
    message: d.message,
    startLineNumber: d.line, startColumn: d.col,
    endLineNumber: d.end_line, endColumn: d.end_col,
  }));
  monaco.editor.setModelMarkers(m, "svstudio-diag", markers);
}
function renderDiagnostics() {
  const all = [];
  for (const [f, ds] of Object.entries(State.diagnostics))
    for (const d of ds) all.push({ file: f, d });
  const el = $("#diagList");
  if (el) el.innerHTML = all.map(({ file, d }) => `
    <div class="row sev-${d.severity === 1 ? "critical" : "medium"}" data-file="${esc(file)}" data-line="${d.line}">
      <span class="ric codicon ${d.severity === 1 ? "codicon-error" : "codicon-warning"}"></span>
      <div class="rbody"><div class="rtitle">${esc(d.message)}</div>
      <div class="rfile">${esc(basename(file))}:${d.line}</div></div>
    </div>`).join("");
  if (el) $$("#diagList .row").forEach((r) => r.onclick = () => {
    showEditor();
    openFile(r.dataset.file).then(() => jumpTo(r.dataset.file, parseInt(r.dataset.line, 10), 1));
  });
  // Fold diagnostics into the Problems-panel count so users see one badge.
  const total = (State.problems ? State.problems.length : 0) + all.length;
  const pc = $("#problemsCount");
  if (pc) pc.textContent = total ? `(${total})` : "";
}

/* ---------------- Recommendations ---------------- */
async function loadRecommendations() {
  const data = await apiPost("/api/recommend", {});
  const recs = data.recommendations || [];
  State.recommendations = recs;
  const cnt = recs.length;
  $("#recViewCount").textContent = cnt ? t('共 {0} 条', cnt) : "";
  // Render one recommendation as a left/right split (重构前 | 重构后) with the
  // rationale exposed as a click-to-reveal annotation (批注). Clicking any code
  // line — or the "查看重构理由" button — toggles the annotation for that rec.
  const codeLines = (code) =>
    (code || "").split("\n").map((ln) =>
      `<div class="rec-line">${esc(ln) || " "}</div>`).join("");
  const renderOne = (r) => {
    const hasDiff = r.before && r.after;
    const head =
      `<div class="rec-head">
        <span class="ric codicon ${sevIcon(r.severity)}"></span>
        <span class="rec-title">${esc(r.title)}</span>
        <span class="rec-rule">${esc(t('规则'))} ${esc(r.rule)}</span>
      </div>
      <div class="rec-meta">${esc(r.file)}:${r.line} · ${esc(r.scope)} · ${esc(r.pattern)}</div>`;
    let body;
    if (hasDiff) {
      body =
        `<div class="rec-split">
          <div class="rec-col">
            <div class="rec-col-h">重构前</div>
            <div class="rec-code rec-before">${codeLines(r.before)}</div>
          </div>
          <div class="rec-col">
            <div class="rec-col-h">重构后（推荐）</div>
            <div class="rec-code rec-after">${codeLines(r.after)}</div>
          </div>
        </div>
        <div class="rec-hint">点击任意代码行查看重构理由（批注）</div>`;
    } else {
      body = `<div class="rec-desc">${esc(r.description)}</div>`;
    }
    const ann =
      `<div class="rec-annotation" id="rec-ann-${esc(r.id)}" hidden>
        <div class="rec-ann-label">重构理由（批注）</div>
        <div class="rec-ann-body">${esc(r.rationale || r.description || "—")}</div>
      </div>`;
    const actions =
      `<div class="rec-actions">
        <button class="reason-btn" data-rec="${esc(r.id)}">查看重构理由</button>
        <button class="apply-btn" data-id="${esc(r.id)}">应用此建议</button>
      </div>`;
    return `<div class="rec-card sev-${r.severity}" data-file="${esc(r.file)}" data-line="${r.line}" data-id="${esc(r.id)}">
        ${head}${body}${ann}${actions}
      </div>`;
  };
  const html = cnt ? recs.map(renderOne).join("") : `<div class="kv">未检测到需要重构的问题 👍</div>`;
  $("#recommendViewList").innerHTML = html;
  // Wire handlers. Code-line clicks reveal the rationale annotation; card
  // clicks (outside buttons/lines) jump to the issue in the editor.
  $$("#recommendViewList .rec-line").forEach((ln) => ln.onclick = (e) => {
    e.stopPropagation();
    const card = ln.closest(".rec-card");
    toggleRecAnnotation(card && card.dataset.id);
  });
  $$("#recommendViewList .reason-btn").forEach((b) => b.onclick = (e) => {
    e.stopPropagation();
    toggleRecAnnotation(b.dataset.rec);
  });
  $$("#recommendViewList .apply-btn").forEach((b) => b.onclick = (e) => {
    e.stopPropagation();
    applyRecommendation(b.dataset.id);
  });
  $$("#recommendViewList .rec-card").forEach((c) => c.onclick = () => {
    showEditor();
    openFile(c.dataset.file).then(() => jumpTo(c.dataset.file, parseInt(c.dataset.line, 10), 1));
  });
}

// Toggle the rationale annotation (批注) for a recommendation card. Revealing
// one collapses any other open annotation so the panel stays tidy.
function toggleRecAnnotation(id) {
  if (!id) return;
  const el = document.getElementById("rec-ann-" + id);
  if (!el) return;
  const willShow = el.hidden;
  $$("#recommendViewList .rec-annotation").forEach((a) => { a.hidden = true; });
  el.hidden = !willShow;
}
function applyRecommendation(id) {
  const r = State.recommendations.find((x) => String(x.id) === String(id));
  if (!r) return;
  alert(t("该建议为设计模式层面的优化指导。\n\n模式：") + r.pattern + "\n\n" +
        (r.after ? t("推荐写法已在上文展示，可手动应用到编辑器，或使用重命名(F2)等重构命令。\n") : "") +
        t("（规则 ") + r.rule + "）");
}

/* ---------------- Rename (F2) ---------------- */
async function doRename() {
  if (!_ed || !State.activePath) return setStatus("请先打开文件", false);
  const pos = _ed.getPosition();
  const model = _ed.getModel();
  const range = model.getWordAtPosition(pos);
  const word = range ? range.word : "";
  const line = pos.lineNumber, col = range ? range.startColumn : pos.column;
  const newName = prompt(t("重命名为："), word);
  if (!newName || newName === word) return;
  // Route through a cross-file preview so the user confirms before any write.
  await showRenamePreview({ file: State.activePath, line, col, newName });
}

/* ---------------- Refactor Preview (cross-file rename) ---------------- */
async function showRenamePreview(params) {
  setStatus("生成重构预览: " + params.newName);
  let data;
  try {
    data = await apiPost("/api/rename_preview", params);
  } catch (e) {
    setStatus("预览失败：" + (e && e.message ? e.message : e), false);
    return;
  }
  renderRenamePreview(data, params);
}

function renderRenamePreview(data, params) {
  const box = $("#refactorPreviewList");
  const summary = $("#rpSummary");
  if (summary) summary.textContent = data.summary || "";
  const files = data.changed || [];
  if (!files.length) {
    box.innerHTML = '<div class="kv">该位置没有可重命名的符号</div>';
  } else {
    box.innerHTML = files.map((f) => {
      const lines = (f.diff || []).map((ln) => {
        let cls = "ctx";
        if (ln.startsWith("+") && !ln.startsWith("+++")) cls = "add";
        else if (ln.startsWith("-") && !ln.startsWith("---")) cls = "rem";
        else if (ln.startsWith("@@")) cls = "hunk";
        return `<span class="dl ${cls}">${esc(ln)}</span>`;
      }).join("");
      return `<div class="rp-file">
        <div class="rp-file-head">
          <span class="codicon codicon-chevron-down chev"></span>
          <span class="codicon codicon-file-code"></span>
          <span class="rp-path">${esc(f.path)}</span>
          <span class="rp-count">+${f.added} -${f.removed}</span>
        </div>
        <pre class="rp-diff">${lines}</pre>
      </div>`;
    }).join("");
    $$("#refactorPreviewList .rp-file-head").forEach((h) => {
      h.onclick = () => { const f = h.closest(".rp-file"); if (f) f.classList.toggle("collapsed"); };
    });
  }
  const applyBtn = $("#refactorPreviewApply");
  const cancelBtn = $("#refactorPreviewCancel");
  const closeBtn = $("#refactorPreviewClose");
  if (applyBtn) { applyBtn.disabled = !files.length; applyBtn.onclick = () => applyRenamePreview(params); }
  if (cancelBtn) cancelBtn.onclick = closeRenamePreview;
  if (closeBtn) closeBtn.onclick = closeRenamePreview;
  State._renameParams = params;
  openRefactorPreview();
}

function openRefactorPreview() {
  const m = $("#refactorPreview");
  if (!m) return;
  m.classList.remove("hidden");
  // Click on the backdrop (not the box) dismisses.
  if (!m._onBackdrop) {
    m._onBackdrop = (e) => { if (e.target === m) closeRenamePreview(); };
    m.addEventListener("click", m._onBackdrop);
  }
  // Keyboard: Enter applies, Escape cancels (handler self-removes on close).
  m._onKey = (e) => {
    if (e.key === "Enter" && !$("#refactorPreviewApply").disabled) { e.preventDefault(); applyRenamePreview(State._renameParams); }
    else if (e.key === "Escape") { e.preventDefault(); closeRenamePreview(); }
  };
  document.addEventListener("keydown", m._onKey);
}

function closeRenamePreview() {
  const m = $("#refactorPreview");
  if (m) {
    m.classList.add("hidden");
    if (m._onKey) { document.removeEventListener("keydown", m._onKey); m._onKey = null; }
  }
  State._renameParams = null;
}

async function applyRenamePreview(params) {
  if (!params) return;
  try {
    const res = await apiPost("/api/rename", params);
    closeRenamePreview();
    setStatus(t('重命名完成：修改 {0} 个文件', res.changed.length), true);
    for (const f of res.changed) {
      if (State.models.has(f)) {
        const d = await apiGet("/api/file?path=" + encodeURIComponent(f));
        State.models.get(f).setValue(d.content);
      }
    }
    refreshAnalysis();
    if (typeof loadHistory === "function") loadHistory();
  } catch (e) {
    setStatus("重命名失败：" + (e && e.message ? e.message : e), false);
  }
}


/* ---------------- Graph (vis-network) ---------------- */
const KIND_COLOR = { module: "#4ec9b0", interface: "#9cdcfe", package: "#c586c0", class: "#dcdcaa", program: "#f0876b" };
function visOptions() {
  const hierarchical = State.graphLayered !== false;
  return {
    layout: hierarchical
      ? { hierarchical: { enabled: true, direction: "UD", sortMethod: "directed", nodeSpacing: 120, levelSeparation: 90 } }
      : {},
    physics: !hierarchical,
    nodes: { shape: "box", font: { color: "#ddd", size: 13 }, color: { background: "#2d2d2d", border: "#555" }, borderWidth: 1 },
    edges: { color: { color: "#666" }, smooth: { type: "cubicBezier", forceDirection: "vertical" }, arrows: "to", font: { size: 10, color: "#999" } },
  };
}
// 把同一 group（源文件）的多个节点收拢为一个聚类节点（模块折叠）
function applyGraphFold(net, gjson) {
  const groups = gjson.groups || {};
  Object.keys(groups).forEach((g) => {
    const members = groups[g];
    if (!members || members.length < 2) return;  // 单节点无需折叠
    try {
      net.cluster({
        nodes: members,
        clusterNodeProperties: {
          id: "cluster_" + g,
          label: g + " (" + members.length + ")",
          shape: "box",
          color: { background: "#1f3a5f", border: "#4ec9b0" },
          font: { color: "#ddd", size: 13 },
        },
      });
    } catch (_) { /* 已聚类或节点缺失，忽略 */ }
  });
}
function renderGraphInto(container, gjson) {
  const nodes = gjson.nodes.map((n) => ({
    id: n.id,
    label: n.label,
    level: (typeof n.level === "number") ? n.level : undefined,  // 分层布局尊重后端 level
    group: n.group || undefined,
    color: { background: "#2d2d2d", border: KIND_COLOR[n.kind] || "#888" },
    title: (n.kind + " " + n.label + (n.group ? " · " + n.group : "")).trim(),
  }));
  const edges = gjson.edges.map((e, i) => ({ id: i, from: e.from, to: e.to, label: e.label, dashes: e.kind === "extends" }));
  const data = { nodes: new vis.DataSet(nodes), edges: new vis.DataSet(edges) };
  const net = new vis.Network(container, data, visOptions());
  if (State.graphFold) applyGraphFold(net, gjson);
  return net;
}
function renderCurrentGraph(gjson) {
  State.graphJson = gjson;
  if (State.graphNet) State.graphNet.destroy();
  State.graphNet = renderGraphInto($("#graphViewCanvas"), gjson);
}
async function showGraph() {
  const g = await apiGet("/api/graph");
  renderCurrentGraph(g);
}
async function graphSnapBefore() {
  State.graphBefore = await apiGet("/api/graph");
  $("#graphDiffInfo").textContent = "已记录重构前类图，执行重命名后再点“对比”。";
}
async function graphCompare() {
  if (!State.graphBefore) return setStatus("请先点“快照(重构前)”", false);
  const after = await apiGet("/api/graph");
  const bn = new Set(State.graphBefore.nodes.map((n) => n.id));
  const an = new Set(after.nodes.map((n) => n.id));
  const be = new Set(State.graphBefore.edges.map((e) => `${e.from}->${e.to}:${e.kind}`));
  const ae = new Set(after.edges.map((e) => `${e.from}->${e.to}:${e.kind}`));
  const addedN = [...an].filter((x) => !bn.has(x));
  const removedN = [...bn].filter((x) => !an.has(x));
  const addedE = [...ae].filter((x) => !be.has(x));
  const removedE = [...be].filter((x) => !ae.has(x));
  $("#graphDiffInfo").textContent =
    t('新增节点 {0} · 移除节点 {1} · 新增边 {2} · 移除边 {3}', addedN.length, removedN.length, addedE.length, removedE.length);
  renderCurrentGraph(after);
  setStatus(t("已生成重构前后类图对比"));
}
function toggleGraphLayered() {
  State.graphLayered = !State.graphLayered;
  $("#graphLayered").classList.toggle("active", State.graphLayered);
  if (State.graphJson) renderCurrentGraph(State.graphJson);
}
function toggleGraphFold() {
  State.graphFold = !State.graphFold;
  $("#graphFold").classList.toggle("active", State.graphFold);
  if (State.graphJson) renderCurrentGraph(State.graphJson);
}

/* ---------------- History ---------------- */
async function loadHistory() {
  const data = await apiGet("/api/history");
  const render = (runs) => {
    if (!runs.length) return `<div class="kv">暂无重构历史</div>`;
    return runs.map((r) => `
      <div class="row" data-run="${r.run_id}">
        <span class="ric codicon codicon-history"></span>
        <div class="rbody">
          <div class="rtitle">#${r.run_id} · ${esc(r.op_type)}</div>
          <div class="rdesc">${esc(r.summary)}</div>
        </div>
        <button class="apply-btn undo" data-run="${r.run_id}">撤销</button>
      </div>`).join("");
  };
  $("#panelHistList").innerHTML = render(data.runs);
  $$(".undo").forEach((b) => b.onclick = async (e) => {
    e.stopPropagation();
    await apiPost("/api/undo", { run: parseInt(b.dataset.run, 10) });
    setStatus(t('已撤销 run #{0}', b.dataset.run));
    loadHistory();
    if (State.activePath) openFile(State.activePath);
  });
}

/* ---------------- Navigation ---------------- */
function jumpTo(file, line, col) {
  const go = () => { setActiveTab(file); _jump(line, col); };
  if (!State.models.has(file)) return openFile(file).then(go);
  go();
  return Promise.resolve();
}
function _jump(line, col) {
  if (!_ed) return;
  _ed.revealLineInCenter(line);
  _ed.setPosition({ lineNumber: line, column: col || 1 });
  _ed.focus();
}

/* ---------------- Go to definition ---------------- */
async function gotoDefinition(pos) {
  const path = State.activePath;
  if (!path || !pos) return;
  try {
    const res = await apiGet("/api/definition?file=" + encodeURIComponent(path) +
      "&line=" + pos.lineNumber + "&col=" + pos.column);
    if (res && res.found) {
      jumpTo(res.file, res.line, res.col);
      setStatus("跳转到 " + basename(res.file) + ":" + res.line);
    } else {
      setStatus("未找到定义（项目索引中可能未收录该符号）");
    }
  } catch (e) {
    setStatus("跳转失败：" + e.message);
  }
}

/* ---------------- Search (在项目中查找 / Find in Files) ---------------- */
function escapeRegExp(s) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function enterSearchView() {
  const input = $("#searchQuery");
  if (input) {
    input.focus();
    if (State.searchQuery && input.value.trim() !== State.searchQuery) {
      input.value = State.searchQuery;
    }
    if (State.searchQuery) doSearch();
  }
}

async function doSearch() {
  const q = $("#searchQuery").value.trim();
  const info = $("#searchInfo");
  const box = $("#searchResults");
  if (!q) { box.innerHTML = '<div class="kv">请输入查找内容</div>'; if (info) info.textContent = ""; return; }
  State.searchQuery = q;
  setStatus("搜索中: " + q);
  const ext = $("#searchExt").value.trim();
  const params = new URLSearchParams({ q });
  if (ext) params.set("ext", ext);
  let data;
  try {
    data = await apiGet("/api/search?" + params.toString());
  } catch (e) {
    setStatus("搜索失败: " + (e && e.message ? e.message : e), false);
    return;
  }
  renderSearchResults(data);
}

function renderSearchResults(data) {
  const results = data.results || [];
  const info = $("#searchInfo");
  const box = $("#searchResults");
  if (info) info.textContent = data.query ? t('匹配 {0} 处', data.count) : "";
  if (!results.length) {
    box.innerHTML = '<div class="kv">无匹配结果</div>';
    setStatus("无匹配: " + (data.query || ""));
    return;
  }
  const byFile = {};
  for (const r of results) (byFile[r.path] = byFile[r.path] || []).push(r);
  const q = (data.query || "").trim();
  const re = q ? new RegExp(escapeRegExp(q), "ig") : null;
  const html = Object.keys(byFile).sort().map((file) => {
    const items = byFile[file];
    const rows = items.map((r) => {
      let text = esc(r.text);
      if (re) text = text.replace(re, (m) => "<mark>" + m + "</mark>");
      return `<div class="search-row" data-path="${esc(file)}" data-line="${r.line}" data-col="${r.col}">
        <span class="codicon codicon-file-code"></span>
        <span class="sr-loc">${r.line}:${r.col}</span>
        <span class="sr-text">${text}</span></div>`;
    }).join("");
    return `<div class="search-group">
      <div class="search-group-head"><span class="codicon codicon-chevron-down chev"></span> ${esc(file)} <span class="cnt">${items.length}</span></div>
      ${rows}</div>`;
  }).join("");
  box.innerHTML = html;
  $$("#searchResults .search-row").forEach((row) => {
    row.onclick = () => {
      jumpTo(row.dataset.path, parseInt(row.dataset.line, 10), parseInt(row.dataset.col, 10))
        .then(showEditor);
    };
  });
  $$("#searchResults .search-group-head").forEach((h) => {
    h.onclick = () => { const g = h.closest(".search-group"); if (g) g.classList.toggle("collapsed"); };
  });
  setStatus(t('找到 {0} 处匹配 ({1} 个文件)', data.count, Object.keys(byFile).length), true);
}

/* ---------------- Replace in Files (批量替换) ---------------- */
async function doReplace() {
  const q = $("#searchQuery").value.trim();
  const replacement = $("#replaceInput").value;
  const hint = $("#replaceHint");
  if (!q) {
    setStatus("请先在上方输入查找内容", false);
    if (hint) hint.textContent = "先输入查找内容";
    return;
  }
  try {
    setStatus("替换中: " + q);
    const res = await apiPost("/api/replace", {
      q,
      replacement,
      ext: $("#searchExt").value.trim(),
      case: $("#replaceCase").checked ? 1 : 0,
    });
    const msg = t('已替换 {0} 处（{1} 个文件）', res.count, res.changed.length);
    setStatus(msg, true);
    if (hint) hint.textContent = msg;
    // Re-load any open editors whose content changed, then refresh the
    // results list so it reflects the new text.
    for (const f of res.changed) {
      if (State.models.has(f)) {
        const d = await apiGet("/api/file?path=" + encodeURIComponent(f));
        State.models.get(f).setValue(d.content);
      }
    }
    doSearch();
    if (typeof loadHistory === "function") loadHistory();
  } catch (e) {
    const err = e && e.message ? e.message : String(e);
    setStatus("替换失败：" + err, false);
    if (hint) hint.textContent = "失败：" + err;
  }
}

/* ---------------- Bottom panel ---------------- */
function togglePanel(force) {
  const open = force != null ? force : !State.panel.open;
  State.panel.open = open;
  $("#panel").classList.toggle("hidden", !open);
  if (_ed) setTimeout(() => _ed.layout(), 0);
}
function switchPanelTab(name) {
  State.panel.tab = name;
  $$(".ptab").forEach((t) => t.classList.toggle("active", t.dataset.ptab === name));
  $$(".pcontent").forEach((c) => c.classList.toggle("active", c.dataset.ptab === name));
  if (name === "history") loadHistory();
}

/* ---------------- Quick open / command palette ---------------- */
async function openPalette(mode) {
  $("#palette").classList.remove("hidden");
  const input = $("#paletteInput");
  input.value = "";
  input.placeholder = mode === "cmd" ? "键入命令… (Ctrl+Shift+P)" : "键入文件名… (Ctrl+P)";
  renderPalette(input.value, mode);
  input.focus();
  input.oninput = () => renderPalette(input.value, mode);
}
function renderPalette(q, mode) {
  const list = $("#paletteList");
  // Look the input up here rather than relying on ``openPalette``'s local
  // binding: ``renderPalette`` is also called from the ``oninput`` handler and
  // from tests, where that closure variable is not in scope.
  const input = $("#paletteInput");
  const cmds = [
    { id: "open", label: "打开项目…", icon: "codicon-folder-opened", run: chooseProject },
    { id: "metrics", label: "查看复杂度度量", icon: "codicon-pie-chart", run: () => switchView("metrics") },
    { id: "rec", label: "查看智能重构推荐", icon: "codicon-lightbulb", run: () => switchView("recommend") },
    { id: "graph", label: "查看设计类图", icon: "codicon-graph", run: () => switchView("graph") },
    { id: "history", label: "查看重构历史", icon: "codicon-history", run: () => { togglePanel(true); switchPanelTab("history"); } },
    { id: "panel", label: "切换底部面板", icon: "codicon-layout-panel", run: () => togglePanel() },
    { id: "rename", label: "重命名 (F2)", icon: "codicon-edit", run: doRename },
    { id: "extractModule", label: "提取模块…", icon: "codicon-symbol-module", run: doExtractModule },
    { id: "extractPort", label: "提取端口…", icon: "codicon-arrow-right", run: doExtractPort },
  ];
  let items = [];
  if (mode === "cmd") {
    items = cmds.filter((c) => c.label.toLowerCase().includes(q.toLowerCase()));
  } else {
    const files = State.allFiles.filter((f) => f.toLowerCase().includes(q.toLowerCase())).slice(0, 50);
    items = files.map((f) => ({ id: "file:" + f, label: basename(f), icon: "codicon-file-code", meta: f, run: () => openFile(f).then(showEditor) }));
    if (q && cmds.some((c) => c.label.toLowerCase().includes(q.toLowerCase())))
      items = cmds.filter((c) => c.label.toLowerCase().includes(q.toLowerCase())).concat(items);
  }
  list.innerHTML = items.map((it, i) =>
    `<div class="pitem ${i === 0 ? "active" : ""}" data-i="${i}">
       <span class="codicon ${it.icon}"></span><span>${esc(it.label)}</span>
       ${it.meta ? `<span class="pmeta">${esc(it.meta)}</span>` : ""}</div>`).join("") || `<div class="pitem">无匹配结果</div>`;
  const rows = $$("#paletteList .pitem");
  rows.forEach((row) => (row.onclick = () => runPalette(items, +row.dataset.i)));
  input.onkeydown = (e) => {
    const cur = rows.findIndex((r) => r.classList.contains("active"));
    if (e.key === "ArrowDown") { e.preventDefault(); if (cur < rows.length - 1) { rows[cur].classList.remove("active"); rows[cur + 1].classList.add("active"); rows[cur + 1].scrollIntoView({ block: "nearest" }); } }
    else if (e.key === "ArrowUp") { e.preventDefault(); if (cur > 0) { rows[cur].classList.remove("active"); rows[cur - 1].classList.add("active"); rows[cur - 1].scrollIntoView({ block: "nearest" }); } }
    else if (e.key === "Enter") { e.preventDefault(); runPalette(items, Math.max(0, cur)); }
    else if (e.key === "Escape") { $("#palette").classList.add("hidden"); }
  };
  function runPalette(items, i) { const it = items[i]; if (it) { $("#palette").classList.add("hidden"); it.run(); } }
}

/* ---------------- Context menus ---------------- */
function fileCtxMenu(e, path) {
  const m = $("#ctxmenu");
  m.innerHTML = `
    <div class="ctxitem" data-a="open"><span class="codicon codicon-go-to-file"></span> 打开</div>
    <div class="ctxitem" data-a="rename"><span class="codicon codicon-edit"></span> 重命名…</div>
    <div class="ctxitem" data-a="copy"><span class="codicon codicon-copy"></span> 复制路径</div>`;
  showCtx(m, e);
  $$("#ctxmenu .ctxitem").forEach((it) => it.onclick = () => {
    hideCtx();
    const a = it.dataset.a;
    if (a === "open") openFile(path).then(showEditor);
    else if (a === "rename") { openFile(path).then(() => { if (_ed) { _ed.focus(); doRename(); } }); }
    else if (a === "copy") navigator.clipboard && navigator.clipboard.writeText(path);
  });
}
function editorCtxMenu(e) {
  const m = $("#ctxmenu");
  m.innerHTML = `
    <div class="ctxitem" data-a="rename"><span class="codicon codicon-edit"></span> 重命名 (F2)</div>
    <div class="ctxitem" data-a="copy"><span class="codicon codicon-copy"></span> 复制</div>
    <div class="ctxitem" data-a="cmd"><span class="codicon codicon-terminal"></span> 命令面板</div>`;
  showCtx(m, { clientX: e.event.posx, clientY: e.event.posy });
  $$("#ctxmenu .ctxitem").forEach((it) => it.onclick = () => {
    hideCtx();
    const a = it.dataset.a;
    if (a === "rename") doRename();
    else if (a === "copy") document.execCommand && document.execCommand("copy");
    else if (a === "cmd") openPalette("cmd");
  });
}
function showCtx(m, e) {
  m.classList.remove("hidden");
  m.style.left = Math.min(e.clientX, window.innerWidth - 200) + "px";
  m.style.top = Math.min(e.clientY, window.innerHeight - 160) + "px";
}
function hideCtx() { $("#ctxmenu").classList.add("hidden"); }

/* ---------------- Resizers (draggable splitters) ---------------- */
function initResizers() {
  const sidebar = $("#primarySidebar");
  const sbHandle = $("#sbResizer");
  let sbStart = 0, sbX = 0;
  sbHandle.addEventListener("mousedown", (e) => {
    e.preventDefault();
    sbStart = sidebar.offsetWidth; sbX = e.clientX;
    document.body.classList.add("resizing");
    document.body.style.cursor = "col-resize";
    const mv = (ev) => {
      let w = sbStart + (ev.clientX - sbX);
      w = Math.max(180, Math.min(640, w));
      sidebar.style.width = w + "px";
      if (_ed) try { _ed.layout(); } catch (_) {}
      if (State.graphNet) try { State.graphNet.redraw(); } catch (_) {}
    };
    const up = () => {
      document.removeEventListener("mousemove", mv);
      document.removeEventListener("mouseup", up);
      document.body.classList.remove("resizing");
      document.body.style.cursor = "";
    };
    document.addEventListener("mousemove", mv);
    document.addEventListener("mouseup", up);
  });

  const panel = $("#panel");
  const pHandle = $("#panelResizer");
  let pStart = 0, pY = 0;
  pHandle.addEventListener("mousedown", (e) => {
    e.preventDefault();
    pStart = panel.offsetHeight; pY = e.clientY;
    document.body.classList.add("resizing");
    document.body.style.cursor = "row-resize";
    const mv = (ev) => {
      let h = pStart - (ev.clientY - pY);
      h = Math.max(80, Math.min(window.innerHeight * 0.8, h));
      panel.style.height = h + "px";
      if (_ed) try { _ed.layout(); } catch (_) {}
      if (State.graphNet) try { State.graphNet.redraw(); } catch (_) {}
    };
    const up = () => {
      document.removeEventListener("mousemove", mv);
      document.removeEventListener("mouseup", up);
      document.body.classList.remove("resizing");
      document.body.style.cursor = "";
    };
    document.addEventListener("mousemove", mv);
    document.addEventListener("mouseup", up);
  });

  window.addEventListener("resize", () => {
    if (_ed) try { _ed.layout(); } catch (_) {}
    if (State.graphNet) try { State.graphNet.redraw(); } catch (_) {}
  });
}

/* ---------------- Status ---------------- */
function setStatus(msg, isOk) {
  const pn = $("#explorerRoot");
  if (pn) pn.title = msg;
  const el = $("#sbStatus");
  if (el) {
    el.textContent = msg;
    el.className = "sb-status";
    if (isOk === true) el.classList.add("success");
    else if (isOk === false) el.classList.add("error");
  }
}

/* ---------------- Search (sidebar filter) ---------------- */
function wireSearch() {
  $("#searchInput").oninput = (e) => {
    const q = e.target.value.toLowerCase();
    const matches = State.allFiles.filter((f) => f.toLowerCase().includes(q));
    const container = $("#explorerTree");
    if (!q) { loadTree(); return; }
    container.innerHTML = matches.slice(0, 200).map((f) =>
      `<div class="tnode file" data-path="${esc(f)}"><span class="twist"></span>
        <span class="ic codicon codicon-file-code"></span><span class="label">${esc(basename(f))}</span></div>`).join("")
      || `<div class="kv">无匹配文件</div>`;
    $$("#explorerTree .tnode").forEach((n) => n.onclick = () => openFile(n.dataset.path).then(showEditor));
  };
}

/* ---------------- Wiring ---------------- */
document.addEventListener("DOMContentLoaded", async () => {
  initMonaco().catch(() => setStatus("编辑器加载失败"));
  // Load global IDE preferences up front so the first editor paint uses them.
  try { await loadSettings(); } catch (_) {}
  // If the editor was already created (e.g. an auto-opened project) before
  // settings resolved, honor the Vim opt-in now; otherwise setActiveTab will.
  applyVimFromSettings();
  try {
  $$("#activitybar .act").forEach((b) => (b.onclick = () => { if (b.dataset.view === "chat") toggleChatPanel(); else switchView(b.dataset.view); }));
  // Right-click an activity-bar icon to show/hide views (VS Code-style).
  // Visibility persists in localStorage; the gear entry stays untouchable.
  const AB_KEY = 'svstudio.activitybar.v1';
  const abHiddenSet = () => {
    try { return new Set(JSON.parse(localStorage.getItem(AB_KEY) || '[]')); }
    catch (_) { return new Set(); }
  };
  function applyActivityVisibility() {
    const hidden = abHiddenSet();
    const acts = $$('#activitybar .act');
    acts.forEach((b) => { b.style.display = hidden.has(b.dataset.view) ? 'none' : ''; });
    // Never leave the bar completely empty — restore everything instead.
    if (hidden.size && !acts.some((b) => b.style.display !== 'none')) {
      try { localStorage.removeItem(AB_KEY); } catch (_) {}
      acts.forEach((b) => { b.style.display = ''; });
    }
  }
  function activityBarCtx(e) {
    const m = $("#ctxmenu");
    const hidden = abHiddenSet();
    const acts = $$('#activitybar .act');
    m.innerHTML = acts.map((b) => {
      const off = hidden.has(b.dataset.view);
      return '<div class="ctxitem" data-view="' + esc(b.dataset.view) + '">' +
        '<span class="codicon ' + (off ? 'codicon-hide' : 'codicon-eye') + '"></span> ' +
        esc(b.title.split(' (')[0] || b.dataset.view) +
        ' <span style="float:right;color:#888">' + (off ? '隐藏' : '显示') + '</span></div>';
    }).join('') +
      '<div class="ctxitem" data-a="__reset"><span class="codicon codicon-refresh"></span> 全部显示</div>';
    showCtx(m, e);
    $$("#ctxmenu .ctxitem").forEach((it) => it.onclick = () => {
      hideCtx();
      if (it.dataset.a === '__reset') {
        try { localStorage.removeItem(AB_KEY); } catch (_) {}
      } else {
        const s = abHiddenSet();
        const v = it.dataset.view;
        if (s.has(v)) { s.delete(v); setStatus(t('已显示：{0}', v), true); }
        else { s.add(v); setStatus(t('已隐藏：{0}', v), true); }
        try { localStorage.setItem(AB_KEY, JSON.stringify([...s])); } catch (_) {}
      }
      applyActivityVisibility();
    });
  }
  const abar = $("#activitybar");
  if (abar) {
    abar.addEventListener("contextmenu", (e) => {
      e.preventDefault();
      activityBarCtx(e);
    });
  }
  applyActivityVisibility();
  $("#panelClose").onclick = () => togglePanel(false);
  $$(".ptab").forEach((t) => (t.onclick = () => switchPanelTab(t.dataset.ptab)));
    // Language quick-switch + quick actions (status bar / welcome tiles)
    const langQuick = $("#sbLangQuick");
    if (langQuick) langQuick.onchange = () => setLanguageChoice(langQuick.value);
    const wireClick = (sel, fn) => { const el = $(sel); if (el) el.onclick = fn; };
    wireClick("#welcomeOpen", chooseProject);
    wireClick("#welcomeCompile", doRunCompile);
    wireClick("#welcomeSimulate", doRunSimulate);
    wireClick("#welcomeWaveform", () => { switchView("waveform", false); loadWaveformView(); });
    wireClick("#sbCompile", doRunCompile);
    wireClick("#sbSimulate", doRunSimulate);
    wireClick("#sbWaveform", () => { switchView("waveform", false); loadWaveformView(); });
    $("#graphLayered").onclick = toggleGraphLayered;
    $("#graphFold").onclick = toggleGraphFold;
    $("#graphSnapBefore").onclick = graphSnapBefore;
    $("#graphCompare").onclick = graphCompare;
  wireSearch();
  initResizers();

  // Find in Files: button click + Enter to search
  const searchBtn = $("#searchBtn");
  if (searchBtn) searchBtn.onclick = () => doSearch();
  const searchQuery = $("#searchQuery");
  if (searchQuery) searchQuery.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); doSearch(); }
  });

  // Replace in Files: button click + Enter in the replace box
  const replaceBtn = $("#replaceBtn");
  if (replaceBtn) replaceBtn.onclick = () => doReplace();
  const replaceInput = $("#replaceInput");
  if (replaceInput) replaceInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); doReplace(); }
  });

  document.addEventListener("click", (e) => { if (!e.target.closest(".ctxmenu")) hideCtx(); });
  $("#palette").addEventListener("click", (e) => { if (e.target === $("#palette")) $("#palette").classList.add("hidden"); });

  document.addEventListener("keydown", (e) => {
    const k = e.key.toLowerCase();
    const combo = comboFromEvent(e);
    const tag = ((e.target && e.target.tagName) || "").toLowerCase();
    const inText = tag === "input" || tag === "textarea" ||
      !!(e.target && e.target.isContentEditable);
    // Editor-level bindings that are not menu commands.
    if (k === "f2") { e.preventDefault(); doRename(); return; }
    // Escape closes any open menu / context menu (and cancels a chord wait).
    if (k === "escape") {
      _kbChord = { prefix: "", until: 0 };
      closeAllMenus();
      hideCtx();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && k === "p" && !e.shiftKey && !e.altKey) {
      e.preventDefault(); openPalette("file"); return;
    }
    // Chord continuation (e.g. Ctrl+K, then O / Ctrl+S).
    if (_kbChord.prefix) {
      const full = _kbChord.prefix + " " + combo;
      _kbChord = { prefix: "", until: 0 };
      if (_kbMap.has(full)) { e.preventDefault(); runCommand(_kbMap.get(full)); return; }
      // Unknown continuation: fall through to single-combo handling below.
    }
    const withModifier = e.ctrlKey || e.altKey || e.metaKey;
    if (_kbMap.has(combo) && (!inText || withModifier)) {
      e.preventDefault(); runCommand(_kbMap.get(combo)); return;
    }
    // Chord prefix? (first chord of a multi-chord binding)
    if (!inText || withModifier) {
      for (const key of _kbMap.keys()) {
        const parts = key.split(" ");
        if (parts.length > 1 && parts[0] === combo) {
          e.preventDefault();
          _kbChord = { prefix: combo, until: Date.now() + 2500 };
          setStatus("(" + combo + ") " + t('等待第二个按键…'));
          return;
        }
      }
    }
  });

  setStatus("就绪");

  // Cloud WebSocket is reserved for P2; no-op unless WS_BASE is configured.
  cloudWsConnect();

  // Menu bar
  try {
    renderMenuBar();
  } catch(e) {
    console.error('renderMenuBar error:', e);
    setStatus('菜单加载失败: ' + e.message, false);
  }
  document.addEventListener('click', (e) => {
    if (!e.target.closest('#menubar') && !e.target.closest('.menu-dropdown') && !e.target.closest('.menu-submenu')) closeAllMenus();
  });
  // Auto-open a project the server was started with (e.g. `svstudio web
  // --root <path>` or `svstudio gui --root <path>`). A user launching the
  // IDE on a project expects its tree immediately — this is exactly what the
  // anthropomorphic GUI tests exercise. Falls back to the welcome screen when
  // no project was preloaded.
  try {
    const st = await apiGet("/api/status");
    if (st && st.root) {
      await openProject(st.root);
    } else {
      renderWelcome();
    }
  } catch (e) {
    console.error('auto-open error:', e);
    renderWelcome();
  }

  // Hidden file inputs
  $('#hiddenFileInput').onchange = async (e) => {
    const f = e.target.files && e.target.files[0];
    if (!f) return;
    // For single file open, we read it and create temp project-less view
    const text = await f.text();
    const path = f.name;
    await initMonaco();
    const model = monaco.editor.createModel(text, 'systemverilog');
    model.onDidChangeContent(() => { State.dirty.add(path); updateTabLabel(path); });
    State.models.set(path, model);
    addTab(path);
    setActiveTab(path);
    showEditor();
  };
  // NOTE: the legacy <input id="hiddenFolderInput" webkitdirectory> branch is
  // intentionally NOT wired here. Browsers/WebView2 no longer expose an absolute
  // path, so it could only ever feed a folder *name* to openProject and leave the
  // explorer empty. Project opening goes through chooseProject() -> GET
  // /api/pick_folder (native dialog) instead.
  } catch(e) {
    console.error('DOMContentLoaded error:', e);
    setStatus('初始化失败: ' + e.message, false);
  }
});

// Override openProject to save recent projects
const _origOpenProject = openProject;
openProject = async function(root) {
  await _origOpenProject(root);
  addRecentProject(root);
  renderWelcome();
  refreshGitStatus();
};

/* ============ Menu Bar Rendering ============ */
let _activeMenu = null;
function renderMenuBar() {
  const container = $('#menuDropdowns');
  if (!container) { console.error('renderMenuBar: #menuDropdowns not found!'); return; }
  container.innerHTML = '';
  const menuKeys = Object.keys(MENUS);
  console.log('renderMenuBar: keys =', menuKeys);
  menuKeys.forEach(key => {
    const items = MENUS[key];
    const div = document.createElement('div');
    div.className = 'menu-dropdown';
    if (!items || !items.length) { console.warn('renderMenuBar: empty menu', key); return; }
    div.style.display = 'none';   // ← use inline style, NOT CSS class
    div.id = 'menu-' + key;
    renderMenuItems(items, div);
    container.appendChild(div);
  });
  const btns = $$('#menubar .menu-btn');
  console.log('renderMenuBar: found', btns.length, 'menu buttons');
  btns.forEach(btn => {
    // The menubar is the pywebview drag region: menu buttons must not start a
    // window drag, so stop mousedown propagation before it reaches the body.
    btn.onmousedown = (e) => e.stopPropagation();
    btn.onclick = (e) => { e.stopPropagation(); toggleMenu(btn.dataset.menu); };
  });
}
function renderMenuItems(items, parent) {
  items.forEach(item => {
    if (item.sep) { const sep = document.createElement('div'); sep.className = 'menu-separator'; parent.appendChild(sep); return; }
    const el = document.createElement('div'); el.className = 'menu-item';
    if (item.disabled) el.classList.add('disabled');
    const label = document.createElement('span'); label.textContent = item.label; el.appendChild(label);
    if (item.isRecent) {
      const arrow = document.createElement('span'); arrow.className = 'codicon codicon-chevron-right subarrow'; el.appendChild(arrow);
      const sub = document.createElement('div'); sub.className = 'menu-submenu'; sub.id = 'menu-recent-sub'; el.appendChild(sub);
    } else if (item.submenu) {
      const arrow = document.createElement('span'); arrow.className = 'codicon codicon-chevron-right subarrow'; el.appendChild(arrow);
      const sub = document.createElement('div'); sub.className = 'menu-submenu'; renderMenuItems(item.submenu, sub); el.appendChild(sub);
    } else if (getShortcut(item)) {
      const sc = document.createElement('span'); sc.className = 'shortcut'; sc.textContent = getShortcut(item); el.appendChild(sc);
    }
    el.onclick = (e) => { e.stopPropagation(); if (item.disabled) return; closeAllMenus(); if (typeof item.action === 'function') item.action(); else if (typeof item.action === 'string') handleMenuAction(item.action); };
    parent.appendChild(el);
  });
}
function toggleMenu(name) {
  // If already open, just close
  if (_activeMenu === name) {
    closeAllMenus();
    return;
  }
  closeAllMenus();
  const dd = $('#menu-' + name); if (!dd) { console.warn('toggleMenu: #menu-'+name+' not found'); return; }
  dd.style.display = '';   // ← restore default display (block for div)
  _activeMenu = name;
  const btn = $(`[data-menu="${name}"]`); if (btn) btn.classList.add('active');
  if (btn) {
    const menuContainer = $('#menuDropdowns');
    const containerRect = menuContainer.getBoundingClientRect();
    const btnRect = btn.getBoundingClientRect();
    dd.style.top = '0px';
    dd.style.left = (btnRect.left - containerRect.left) + 'px';
  }
  if (name === 'project') populateRecentSubmenu();
}
function closeAllMenus() { $$('.menu-dropdown').forEach(d => d.style.display = 'none'); $$('.menu-btn').forEach(b => b.classList.remove('active')); _activeMenu = null; }

function handleMenuAction(action) {
  switch (action) {
    case 'newFile': doNewFile(); break;
    case 'keyboardShortcuts': showKeybindingsEditor(); break;
    case 'openFile': $('#hiddenFileInput').click(); break;
    case 'openFolder': chooseProject(); break;
    case 'openProjectFile': doOpenProjectFile(); break;
    // Ctrl+S / 文件 > 保存：有活动文件时保存文件，否则保存项目 (.svstudio)。
    case 'save': (State.activePath ? doSaveCurrent() : doSaveProjectStudio()); break;
    case 'saveProjectStudio': doSaveProjectStudio(); break;
    case 'saveAll': doSaveAll(); break;
    case 'closeFolder': doCloseFolder(); break;
    case 'closeProject': doCloseProject(); break;
    case 'exitApp': doExitApp(); break;
    case 'toggleSidebar': { const p=$('#primarySidebar');const h=p.style.display==='none';p.style.display=h?'flex':'none';$('#sbResizer').style.display=h?'block':'none'; } break;
    case 'togglePanel': togglePanel(); break;
    case 'layoutReset': if (window.Layout) window.Layout.reset(); break;
    case 'layoutRestoreLast': if (window.Layout) window.Layout.restoreLast(); break;
    case 'showShortcuts': showShortcutsDialog(); break;
    case 'showAbout': showAboutDialog(); break;
    case 'openProject': doOpenProject(); break;
    case 'saveProjectAs': doSaveProjectAs(); break;
    case 'syncCloud': doSyncCloud(); break;
    case 'autorun': doAutorun(); break;
    case 'extractModule': doExtractModule(); break;
    case 'extractPort': doExtractPort(); break;
    case 'runCompile': doRunCompile(); break;
    case 'runSimulate': doRunSimulate(); break;
    case 'runAll': doRunAll(); break;
    case 'runStop': doRunStop(); break;
    case 'runLint': doLint(); break;
    case 'toggleVerboseLog': doToggleVerboseLog(); break;
    case 'formatDocument': doFormat(); break;
    case 'openAIChat': openAIChat(); break;
    case 'regressRun': doRegressRun(); break;
    case 'regressStop': doRegressStop(); break;
    case 'regressReport': doRegressReport(); break;
    case 'openCoverage': switchView('coverage'); break;
    case 'checkUpdate': doCheckUpdate(); break;
    case 'gitShowChanges': doGitShowChanges(); break;
    case 'gitCommit': doGitCommit(); break;
    case 'gitPushPull': doGitPushPull(); break;
    case 'gitBranch': doGitBranch(); break;
    case 'debugWaveform': debugWaveform(); break;
    case 'compileOptions': showOptionsDialog('compile'); break;
    case 'runOptions': showOptionsDialog('run'); break;
    case 'debugStart': startDebug(); break;
    case 'debugStep': debugStep('next_event'); break;
    case 'debugContinue': debugStep('continue'); break;
    case 'debugFinish': debugStep('finish'); break;
    case 'debugRestart': debugStep('restart'); break;
    case 'debugAddBreakpoint': addDebugBreakpoint(); break;
    case 'renameSymbol': doRename(); break;
    case 'showCompileLog': togglePanel(true); switchPanelTab('clog'); break;
    case 'showSimLog': togglePanel(true); switchPanelTab('slog'); reloadLogs(''); break;
    case 'runConfigSimulator': doConfigSimulator(); break;
    case 'runConfigFilelist': doConfigFilelist(); break;
    case 'runConfigParams': doConfigParams(); break;
    case 'runConfigSave': doConfigSave(); break;
    case 'regressModeLocal': doConfigMode('local'); break;
    case 'regressModeCluster': doConfigMode('cluster'); break;
    case 'regressConfigList': doRegressConfigList(); break;
    case 'regressConfigTimeout': doRegressConfigTimeout(); break;
    case 'regressConfigJobs': doRegressConfigJobs(); break;
    case 'regressConfigSave': doRegressConfigSave(); break;
    case 'regressGate': doRegressGate(); break;
    case 'setLangEn': setLanguageChoice('en'); break;
    case 'setLangDe': setLanguageChoice('de'); break;
    case 'setLangZh': setLanguageChoice('zh'); break;
    default: showComingSoon(action);
  }
}

// Opens the folder picker. Delegates to chooseProject() which uses the
// backend's native folder dialog (pywebview) and falls back to a manual path
// prompt. The old browser <input webkitdirectory> approach is intentionally
// dropped: modern browsers/WebView2 no longer expose an absolute path, so the
// backend could never resolve the selected folder and the explorer stayed empty.
function doPickFolder() {
  chooseProject();
}
// Save the file in the active tab. Shared by Ctrl+S, 文件 > 保存 and the
// command palette so all three behave identically.
async function doSaveCurrent() {
  const path = State.activePath;
  if (!path) { setStatus('没有打开的文件'); return; }
  const model = State.models.get(path);
  if (!model) { setStatus('没有打开的文件'); return; }
  try {
    await apiPut('/api/save', { path, content: model.getValue() });
    State.dirty.delete(path);
    updateTabLabel(path);
    loadDiagnostics(path);
    setStatus('已保存: ' + basename(path));
  } catch (e) {
    setStatus('保存失败：' + (e && e.message ? e.message : path));
  }
}
async function doSaveAll() {
  for (const path of State.dirty) {
    const model = State.models.get(path); if (!model) continue;
    try { await apiPut('/api/save', { path, content: model.getValue() }); State.dirty.delete(path); updateTabLabel(path); loadDiagnostics(path); } catch (e) { setStatus('保存失败: '+path); }
  }
  setStatus('全部已保存');
}
function doCloseFolder() { closeAllTabs(); State.root=null; State.tree=[]; State.allFiles=[]; const er=$("#explorerRoot"); if (er) { er.textContent = t('未打开项目'); er.title = ""; } renderWelcome(); }
function doCloseProject() { doCloseFolder(); State.metrics=null; State.problems=[]; State.recommendations=[]; if(State.graphNet){State.graphNet.destroy();State.graphNet=null;} }
function doExitApp() {
  const dirty = Array.from(State.dirty);
  if (dirty.length) { for (const p of dirty) { if (confirm(t("“{0}”有未保存的更改。退出前保存？", p))) { doSaveAll(); break; } } }
  // In the native shell the window close ends the app. In a browser or an
  // app window there is no shell to close: the tab would vanish and the
  // server would keep running unseen. So ask the local server to stop, with
  // keepalive so the request survives the page unloading.
  const native = !!(window.pywebview && window.pywebview.api);
  if (!native) {
    try {
      fetch(API_BASE + '/api/shutdown', {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
        keepalive: true,
      }).catch(() => {});
    } catch (e) { /* the page is going away anyway */ }
  }
  window.close();
}
function closeAllTabs() {
  for (const p of State.models.keys()) { const m = State.models.get(p); if(m) m.dispose(); }
  State.models.clear(); $('#editorTabs').innerHTML=''; if(_ed) _ed.setModel(null); State.activePath=null; State.dirty.clear();
  $('#emptyState').classList.add('show'); showEditor();
}

/* ============ Extract refactorings (module / port) ============ */

// Map a Monaco 1-based line/column selection to UTF-8 byte offsets, which is
// the engine contract (byte spans keep edits stable against non-ASCII text).
function _selectionBytes(model, sel) {
  const toByte = (pos) => {
    const prefix = model.getValueInRange({
      startLineNumber: 1, startColumn: 1,
      endLineNumber: pos.lineNumber, endColumn: pos.column,
    });
    return new TextEncoder().encode(prefix).length;
  };
  return { start: toByte(sel.getStartPosition()), end: toByte(sel.getEndPosition()) };
}

// Generic extract dialog: text fields + live inference preview + confirm.
// `fields` is [{id,label,value,placeholder}]. Returns a Promise of values or null.
function openExtractDialog(title, subtitle, fields, previewHtml) {
  return new Promise((resolve) => {
    const old = document.getElementById("extractDialog");
    if (old) old.remove();
    const d = document.createElement("div");
    d.id = "extractDialog"; d.className = "modal";
    const inputs = fields.map((f) =>
      `<label class="ex-field"><span>${esc(f.label)}</span>
       <input id="ex-${f.id}" type="text" value="${esc(f.value || "")}" placeholder="${esc(f.placeholder || "")}" /></label>`).join("");
    d.innerHTML = `<div class="extract-box">
      <div class="rp-header"><span class="codicon codicon-symbol-module"></span> ${esc(title)}
        <button id="exClose" class="modal-x" title="关闭"><span class="codicon codicon-chrome-close"></span></button></div>
      <p class="ex-sub">${esc(subtitle)}</p>
      ${inputs}
      <div id="exPreview" class="ex-preview">${previewHtml || ""}</div>
      <div class="rp-footer"><span class="rp-note">推断为 best-effort，请核对后应用</span>
        <button id="exCancel" class="codicon-btn">取消</button>
        <button id="exApply" class="codicon-btn primary">应用</button></div>
    </div>`;
    document.body.appendChild(d);
    const close = (v) => { d.remove(); resolve(v); };
    d.querySelector("#exClose").onclick = () => close(null);
    d.querySelector("#exCancel").onclick = () => close(null);
    d.onclick = (e) => { if (e.target === d) close(null); };
    d.querySelector("#exApply").onclick = () => {
      const values = {};
      fields.forEach((f) => { values[f.id] = d.querySelector("#ex-" + f.id).value.trim(); });
      close(values);
    };
    const first = d.querySelector("input");
    if (first) first.focus();
  });
}

async function doExtractModule() {
  if (!State.activePath || !_ed) { setStatus("请先打开一个 SystemVerilog 文件"); return; }
  const model = _ed.getModel();
  const sel = _ed.getSelection();
  if (sel.isEmpty()) { setStatus("请先选中要提取的语句"); return; }
  const span = _selectionBytes(model, sel);
  const path = State.activePath;
  const draft = await openExtractDialog(
    "提取模块", "选中语句将提成为独立 module，并以命名端口实例替换。",
    [{ id: "name", label: "新模块名", value: "extracted_mod" }],
    `<div class="ex-hint">端口方向由 tree-sitter 启发式推断，应用前可在响应中查看依据。</div>`);
  if (!draft || !draft.name) return;
  try {
    const res = await apiPost("/api/extract_module", {
      file: path, start: span.start, end: span.end, newName: draft.name,
    });
    const ports = res.ports || [];
    const modelNow = State.models.get(path);
    if (modelNow) {
      const fresh = await apiGet("/api/file?path=" + encodeURIComponent(path));
      modelNow.setValue(fresh.content || "");
    }
    const summary = ports.length
      ? ports.map((p) => `${p.name}:${p.direction}`).join("  ")
      : "无端口";
    setStatus(t('提取模块完成 {0} · 端口 {1}', draft.name, summary));
    loadDiagnostics(path); refreshAnalysis();
  } catch (e) {
    setStatus("提取模块失败：" + (e && e.message ? e.message : e));
  }
}

async function doExtractPort() {
  if (!State.activePath || !_ed) { setStatus("请先打开一个 SystemVerilog 文件"); return; }
  const model = _ed.getModel();
  const sel = _ed.getSelection();
  let signal = "";
  if (!sel.isEmpty()) {
    signal = model.getValueInRange(sel).trim();
  } else {
    const pos = _ed.getPosition();
    const word = model.getWordAtPosition(pos);
    signal = word ? word.word : "";
  }
  const v = await openExtractDialog(
    "提取端口", "把模块内部信号提升为端口（方向留空则自动推断）。",
    [{ id: "signal", label: "信号名", value: signal },
     { id: "direction", label: "方向 (input/output/inout，留空自动)", value: "" }]);
  if (!v || !v.signal) return;
  try {
    const body = { file: State.activePath, signal: v.signal };
    if (v.direction) body.direction = v.direction;
    const res = await apiPost("/api/extract_port", body);
    const modelNow = State.models.get(State.activePath);
    if (modelNow) {
      const fresh = await apiGet("/api/file?path=" + encodeURIComponent(State.activePath));
      modelNow.setValue(fresh.content || "");
    }
    setStatus(t('提取端口完成 {0} ({1})', res.signal, res.direction + (res.inferred ? t('，自动推断') : "")));
    loadDiagnostics(State.activePath); refreshAnalysis();
  } catch (e) {
    setStatus("提取端口失败：" + (e && e.message ? e.message : e));
  }
}

/* ============ Menu Action Implementations ============ */

function doShowDialog(title, msg, type) {
  type = type || 'info';
  const dlg = document.getElementById('menuDialog');
  if (dlg) { dlg.remove(); }
  const d = document.createElement('div'); d.id = 'menuDialog'; d.className = 'modal menu-dialog';
  d.innerHTML = '<div class="palette-box" style="max-width:420px;padding:20px"><h3 style="margin:0 0 12px;color:#fff;font-weight:400">'+esc(title)+'</h3><p style="color:#ccc;line-height:1.6;white-space:pre-wrap">'+esc(msg)+'</p><div style="margin-top:16px;text-align:right"><button class="welcome-btn" id="menuDialogOk">确定</button></div></div>';
  document.body.appendChild(d);
  d.querySelector('#menuDialogOk').onclick = () => d.remove();
  d.onclick = (e) => { if (e.target === d) d.remove(); };
}

/* ============ Project Config (Option 1: real persistence) ============ */

async function getConfigSilent() {
  if (State.config) return State.config;
  try { State.config = await apiGet('/api/config'); }
  catch (_) { State.config = { version: "0.1.0", root: "", name: "", simulator: "", sim_params: {}, filelist: [], regress: {} }; }
  return State.config;
}

async function saveConfig(patch) {
  const r = await apiPost('/api/config', patch || {});
  if (r.config) State.config = r.config;
  return r;
}

/* ============ Global IDE Settings (appearance persistence) ============ */

async function loadSettings() {
  try { State.settings = await apiGet('/api/settings'); }
  catch (_) { State.settings = { version: "0.1.0", theme: "vs-dark", fontSize: 13, vim_default_on: false, default_simulator: "", language: "en" }; }
  // Server setting wins; default is English.
  if (window.SV_I18N) {
    const lang = (State.settings && State.settings.language) || "en";
    SV_I18N.setLanguage(lang, { announce: false });
    syncLanguageSelectors();
  }
  return State.settings;
}

async function saveSettings(patch) {
  const r = await apiPost('/api/settings', patch || {});
  if (r && typeof r === 'object') State.settings = r;
  return r;
}

function syncLanguageSelectors() {
  const cur = (window.SV_I18N && SV_I18N.lang) || (State.settings && State.settings.language) || "en";
  $$("select[data-lang-select]").forEach((sel) => { sel.value = cur; });
}

async function setLanguageChoice(lang) {
  if (window.SV_I18N) SV_I18N.setLanguage(lang);
  syncLanguageSelectors();
  try { await saveSettings({ language: lang }); } catch (_) {}
  const label = (window.SV_I18N && SV_I18N.LANG_LABELS[lang]) || lang;
  setStatus(t('界面语言已切换为：{0}', label), true);
}

// Push the current theme/fontSize into the live editor (no-op if not yet open).
function applySettingsToEditor() {
  if (!_ed || !State.settings) return;
  _ed.updateOptions({
    theme: State.settings.theme || "vs-dark",
    fontSize: State.settings.fontSize || 13,
  });
}

function openAppearanceDialog() {
  const s = State.settings || { version: "0.1.0", theme: "vs-dark", fontSize: 13, vim_default_on: false, default_simulator: "", language: "en" };
  const dlg = document.getElementById('menuDialog');
  if (dlg) dlg.remove();
  const d = document.createElement('div'); d.id = 'menuDialog'; d.className = 'modal menu-dialog';
  d.innerHTML = '<div class="palette-box" style="max-width:480px;padding:20px">'
    + '<h3 style="margin:0 0 12px;color:#fff;font-weight:400">外观设置</h3>'
    + '<div class="cfg-body">'
    + '<label style="display:block;margin:10px 0;color:#ccc">语言'
    + '  <select id="setLanguage" data-lang-select style="margin-left:8px;background:#1e1e1e;color:#fff;border:1px solid #444;padding:4px 8px">'
    + '    <option value="en">English</option>'
    + '    <option value="de">Deutsch</option>'
    + '    <option value="zh">中文</option>'
    + '  </select></label>'
    + '<label style="display:block;margin:10px 0;color:#ccc">主题'
    + '  <select id="setTheme" style="margin-left:8px;background:#1e1e1e;color:#fff;border:1px solid #444;padding:4px 8px">'
    + '    <option value="vs-dark">Dark (vs-dark)</option>'
    + '    <option value="vs">Light (vs)</option>'
    + '    <option value="hc-black">High Contrast Black</option>'
    + '    <option value="hc-light">High Contrast Light</option>'
    + '  </select></label>'
    + '<label style="display:block;margin:10px 0;color:#ccc">字号'
    + '  <input id="setFont" type="number" min="8" max="32" value="' + (s.fontSize || 13)
    + '" style="margin-left:8px;width:64px;background:#1e1e1e;color:#fff;border:1px solid #444;padding:4px 8px"></label>'
    + '<label style="display:block;margin:10px 0;color:#ccc"><input id="setVim" type="checkbox" '
    + (s.vim_default_on ? 'checked' : '') + ' style="margin-right:8px">默认开启 Vim 模式（需 monaco-vim 资源）</label>'
    + '</div>'
    + '<div style="margin-top:16px;text-align:right">'
    + '<button class="welcome-btn" id="cfgCancel" style="background:#333;margin-right:8px">取消</button>'
    + '<button class="welcome-btn" id="cfgOk">保存</button></div></div>';
  document.body.appendChild(d);
  d.querySelector('#setTheme').value = s.theme || "vs-dark";
  const langSel = d.querySelector('#setLanguage');
  if (langSel) langSel.value = (window.SV_I18N && SV_I18N.lang) || s.language || "en";
  d.querySelector('#cfgCancel').onclick = () => d.remove();
  d.onclick = (e) => { if (e.target === d) d.remove(); };
  d.querySelector('#cfgOk').onclick = async () => {
    const patch = {
      theme: d.querySelector('#setTheme').value,
      font_size: parseInt(d.querySelector('#setFont').value, 10) || 13,
      vim_default_on: d.querySelector('#setVim').checked,
      language: langSel ? langSel.value : ((State.settings && State.settings.language) || "en"),
    };
    try {
      await saveSettings(patch);
      applySettingsToEditor();
      if (window.SV_I18N) SV_I18N.setLanguage(patch.language);
      syncLanguageSelectors();
      setStatus('外观设置已保存（重启后保持）', true);
      d.remove();
    } catch (e) { setStatus('保存失败: ' + e.message, false); }
  };
}

function openConfigDialog(title, bodyHtml, onApply) {
  const dlg = document.getElementById('menuDialog');
  if (dlg) dlg.remove();
  const d = document.createElement('div'); d.id = 'menuDialog'; d.className = 'modal menu-dialog';
  d.innerHTML = '<div class="palette-box" style="max-width:520px;padding:20px">'
    + '<h3 style="margin:0 0 12px;color:#fff;font-weight:400">' + esc(title) + '</h3>'
    + '<div class="cfg-body">' + bodyHtml + '</div>'
    + '<div style="margin-top:16px;text-align:right">'
    + '<button class="welcome-btn" id="cfgCancel" style="background:#333;margin-right:8px">取消</button>'
    + '<button class="welcome-btn" id="cfgOk">保存</button></div></div>';
  document.body.appendChild(d);
  d.querySelector('#cfgCancel').onclick = () => d.remove();
  d.onclick = (e) => { if (e.target === d) d.remove(); };
  d.querySelector('#cfgOk').onclick = async () => {
    let patch;
    try { patch = await onApply(d); } catch (e) { setStatus('操作失败: ' + e.message, false); return; }
    if (patch === false) return;
    saveConfig(patch).then(() => { setStatus('配置已保存: ' + title, true); d.remove(); })
      .catch((e) => setStatus('保存失败: ' + e.message, false));
  };
  return d;
}

async function doConfigSimulator() {
  let sims;
  try { sims = await apiGet('/api/simulators'); } catch (e) { setStatus('获取仿真器失败: ' + e.message, false); return; }
  if (!sims.simulators.length) { setStatus('未注册任何仿真器适配器', false); return; }
  const opts = sims.simulators.map((s) =>
    '<option value="' + esc(s.name) + '"' + (s.name === sims.active ? ' selected' : '') + '>'
    + esc(s.display) + ' ' + (s.available ? '(可用)' : '(未安装)') + '</option>').join('');
  openConfigDialog('仿真器选择',
    '<label style="color:#bbb">活动仿真器</label>'
    + '<select id="cfgSim" style="width:100%;margin-top:6px;padding:6px;background:#1e1e1e;color:#fff;border:1px solid #444">' + opts + '</select>'
    + '<p style="color:#888;margin-top:8px;font-size:12px">保存后编译/仿真将使用所选仿真器；未安装者仅记录意图，待安装后自动生效。</p>',
    (d) => ({ simulator: d.querySelector('#cfgSim').value }));
}

async function doConfigFilelist() {
  const cfg = await getConfigSilent();
  const list = (cfg.filelist || []).join('\n');
  openConfigDialog('Filelist 配置',
    '<label style="color:#bbb">参与编译/仿真的文件（每行一个相对路径）</label>'
    + '<textarea id="cfgFl" style="width:100%;height:160px;margin-top:6px;background:#1e1e1e;color:#fff;border:1px solid #444;font-family:monospace">' + esc(list) + '</textarea>'
    + '<p style="color:#888;margin-top:8px;font-size:12px">留空则使用整个项目源文件。</p>',
    (d) => ({ filelist: d.querySelector('#cfgFl').value.split('\n').map((s) => s.trim()).filter(Boolean) }));
}

async function doConfigParams() {
  const cfg = await getConfigSilent();
  const sp = cfg.sim_params || {};
  const lang = sp.lang || '2012';
  const langs = ['2001', '2005', '2009', '2012'];
  const lopts = langs.map((l) => '<option value="' + l + '"' + (l === lang ? ' selected' : '') + '>' + l + '</option>').join('');
  const asLines = (v) => (Array.isArray(v) ? v.join('\n') : (v || ''));
  const asFlags = (v) => (Array.isArray(v) ? v.join(' ') : (v || ''));
  openConfigDialog('仿真参数',
    '<label style="color:#bbb">语言标准 (iverilog -g)</label>'
    + '<select id="cfgLang" style="width:100%;margin-top:6px;padding:6px;background:#1e1e1e;color:#fff;border:1px solid #444">' + lopts + '</select>'
    + '<label style="color:#bbb;display:block;margin-top:10px">顶层模块 top</label>'
    + '<input id="cfgTop" value="' + esc(sp.top || '') + '" style="width:100%;margin-top:6px;padding:6px;background:#1e1e1e;color:#fff;border:1px solid #444"/>'
    + '<label style="color:#bbb;display:block;margin-top:10px">UVM 测试名 (uvm_test)</label>'
    + '<input id="cfgUvmTest" value="' + esc(sp.uvm_test || '') + '" placeholder="base_test" style="width:100%;margin-top:6px;padding:6px;background:#1e1e1e;color:#fff;border:1px solid #444"/>'
    + '<label style="color:#bbb;display:block;margin-top:10px">UVM 库路径 (uvm_home)</label>'
    + '<input id="cfgUvmHome" value="' + esc(sp.uvm_home || '') + '" placeholder="(bundled)" style="width:100%;margin-top:6px;padding:6px;background:#1e1e1e;color:#fff;border:1px solid #444"/>'
    + '<label style="color:#bbb;display:block;margin-top:10px">包含目录 incdirs（每行一个）</label>'
    + '<textarea id="cfgIncdirs" style="width:100%;height:70px;margin-top:6px;background:#1e1e1e;color:#fff;border:1px solid #444;font-family:monospace">' + esc(asLines(sp.incdirs)) + '</textarea>'
    + '<label style="color:#bbb;display:block;margin-top:10px">警告豁免 waivers</label>'
    + '<input id="cfgWaivers" value="' + esc(asFlags(sp.waivers)) + '" placeholder="-Wno-lint -Wno-style" style="width:100%;margin-top:6px;padding:6px;background:#1e1e1e;color:#fff;border:1px solid #444"/>'
    + '<label style="color:#bbb;display:block;margin-top:10px">Verilator 额外参数</label>'
    + '<input id="cfgExtra" value="' + esc(asFlags(sp.verilator_extra_args)) + '" placeholder="--assert --x-assign unique" style="width:100%;margin-top:6px;padding:6px;background:#1e1e1e;color:#fff;border:1px solid #444"/>'
    + '<label style="display:block;margin-top:10px;color:#ccc"><input id="cfgTiming" type="checkbox"' + (sp.timing ? ' checked' : '') + ' style="margin-right:6px">启用 --timing</label>'
    + '<label style="display:block;margin-top:6px;color:#ccc"><input id="cfgTrace" type="checkbox"' + (sp.trace ? ' checked' : '') + ' style="margin-right:6px">生成波形 (--trace)</label>',
    (d) => {
      const lines = (sel) => d.querySelector(sel).value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
      const flags = (sel) => d.querySelector(sel).value.split(/\s+/).map((s) => s.trim()).filter(Boolean);
      const patch = {
        lang: d.querySelector('#cfgLang').value,
        top: d.querySelector('#cfgTop').value.trim(),
        uvm_test: d.querySelector('#cfgUvmTest').value.trim(),
        uvm_home: d.querySelector('#cfgUvmHome').value.trim(),
        incdirs: lines('#cfgIncdirs'),
        waivers: flags('#cfgWaivers'),
        verilator_extra_args: flags('#cfgExtra'),
        timing: d.querySelector('#cfgTiming').checked,
        trace: d.querySelector('#cfgTrace').checked,
      };
      // Empty strings/arrays clear the corresponding option.
      return { sim_params: patch };
    });
}

async function doConfigSave() {
  try { await saveConfig({}); setStatus('配置已保存到 .svproject.json', true); }
  catch (e) { setStatus('保存失败: ' + e.message, false); }
}

async function doConfigMode(mode) {
  try {
    await saveConfig({ regress: { mode } });
    setStatus('回归方式已切换为：' + (mode === 'local' ? '本机 (Local)' : '集群 (Cluster)'), true);
  } catch (e) { setStatus('切换失败: ' + e.message, false); }
}

async function doRegressConfigList() {
  const cfg = await getConfigSilent();
  const listRel = (cfg.regress && cfg.regress.list) || 'regress.list';
  let content = '';
  try { const r = await apiGet('/api/file?path=' + encodeURIComponent(listRel)); content = r.content || ''; } catch (_) {}
  openConfigDialog('回归列表',
    '<label style="color:#bbb">regress.list 路径（相对项目根）</label>'
    + '<input id="cfgListPath" value="' + esc(listRel) + '" style="width:100%;margin-top:6px;padding:6px;background:#1e1e1e;color:#fff;border:1px solid #444"/>'
    + '<label style="color:#bbb;display:block;margin-top:10px">列表内容（每行：top_module  tb.sv）</label>'
    + '<textarea id="cfgListContent" style="width:100%;height:160px;margin-top:6px;background:#1e1e1e;color:#fff;border:1px solid #444;font-family:monospace">' + esc(content) + '</textarea>',
    async (d) => {
      const path = d.querySelector('#cfgListPath').value.trim() || 'regress.list';
      const content = d.querySelector('#cfgListContent').value;
      await apiPut('/api/save', { path, content });
      return { regress: { list: path } };
    });
}

async function doRegressConfigTimeout() {
  const cfg = await getConfigSilent();
  const v = (cfg.regress && cfg.regress.timeout) != null ? cfg.regress.timeout : '';
  openConfigDialog('超时设置',
    '<label style="color:#bbb">每个测试用例的超时时间（秒，留空=不限制）</label>'
    + '<input id="cfgTO" type="number" min="1" value="' + esc(v) + '" style="width:100%;margin-top:6px;padding:6px;background:#1e1e1e;color:#fff;border:1px solid #444"/>',
    (d) => { const v = d.querySelector('#cfgTO').value.trim(); const patch = { regress: {} }; if (v) patch.regress.timeout = parseInt(v, 10); return patch; });
}

async function doRegressConfigJobs() {
  const cfg = await getConfigSilent();
  const v = (cfg.regress && cfg.regress.jobs) || 1;
  openConfigDialog('并发数',
    '<label style="color:#bbb">回归并发数（同时运行的测试用例数）</label>'
    + '<input id="cfgJobs" type="number" min="1" max="32" value="' + esc(v) + '" style="width:100%;margin-top:6px;padding:6px;background:#1e1e1e;color:#fff;border:1px solid #444"/>',
    (d) => { const v = parseInt(d.querySelector('#cfgJobs').value, 10) || 1; return { regress: { jobs: v } }; });
}

async function doRegressConfigSave() {
  try { await saveConfig({}); setStatus('回归配置已保存', true); }
  catch (e) { setStatus('保存失败: ' + e.message, false); }
}

async function doRegressGate() {
  const cfg = await getConfigSilent();
  const v = (cfg.regress && cfg.regress.gate) != null ? cfg.regress.gate : '';
  openConfigDialog('设置回归门禁',
    '<label style="color:#bbb">通过率门禁（0~1，例如 1.0 表示全部通过）</label>'
    + '<input id="cfgGate" type="number" min="0" max="1" step="0.05" value="' + esc(v) + '" style="width:100%;margin-top:6px;padding:6px;background:#1e1e1e;color:#fff;border:1px solid #444"/>'
    + '<p style="color:#888;margin-top:8px;font-size:12px">低于该通过率时，回归报告标记为门禁不通过。</p>',
    (d) => { const v = d.querySelector('#cfgGate').value.trim(); const patch = { regress: {} }; if (v !== '') patch.regress.gate = Math.max(0, Math.min(1, parseFloat(v))); return patch; });
}

async function doOpenProject() {
  if (!State.root) {
    doShowDialog('打开项目', '请先打开一个文件夹作为项目根目录。\n\nSystemVerilogStudio 项目文件 (.svproject.json) 包含项目配置信息，\n包括根目录、文件列表和仿真设置。', 'info');
    chooseProject();
    return;
  }
  setStatus('当前项目：' + State.root);
}

async function doSaveProjectAs() {
  if (!State.root) { setStatus('请先打开一个项目', false); return; }
  // "Save project as" writes a *copy* of the current project configuration.
  // It must never overwrite the live .svproject.json with a skeleton - that
  // used to wipe simulator / sim_params / filelist / regress.
  const dlg = document.getElementById('menuDialog');
  if (dlg) dlg.remove();
  const d = document.createElement('div'); d.id = 'menuDialog'; d.className = 'modal menu-dialog';
  d.innerHTML = '<div class="palette-box" style="max-width:520px;padding:20px">'
    + '<h3 style="margin:0 0 12px;color:#fff;font-weight:400">另存项目配置为</h3>'
    + '<label style="color:#bbb">目标文件（相对项目根，或绝对路径）</label>'
    + '<input id="spPath" value=".svproject.copy.json" style="width:100%;margin-top:6px;padding:6px;background:#1e1e1e;color:#fff;border:1px solid #444"/>'
    + '<p style="color:#888;margin-top:8px;font-size:12px">保存当前项目配置的一份副本；原有 .svproject.json 不会被修改。</p>'
    + '<div style="margin-top:16px;text-align:right">'
    + '<button class="welcome-btn" id="spCancel" style="background:#333;margin-right:8px">取消</button>'
    + '<button class="welcome-btn" id="spOk">保存</button></div></div>';
  document.body.appendChild(d);
  d.querySelector('#spCancel').onclick = () => d.remove();
  d.onclick = (e) => { if (e.target === d) d.remove(); };
  d.querySelector('#spOk').onclick = async () => {
    const path = (d.querySelector('#spPath').value || '').trim();
    if (!path) { setStatus('请输入目标文件路径', false); return; }
    try {
      const r = await apiPost('/api/project_save', { path: path });
      setStatus('项目配置已另存为 ' + r.saved, true);
      d.remove();
    } catch (e) {
      setStatus('另存失败: ' + e.message, false);
    }
  };
}

/* ---------------- .svstudio project files ----------------
 * A project is a small JSON file with the ".svstudio" extension that captures
 * the workspace: root folder, open files (project-relative) and the active
 * tab. Saving goes through PUT /api/save (root-relative, path-guarded);
 * opening uses POST /api/project_file, which may read from ANY location so a
 * project file can live outside the workspace it points to. */
function svstudioPayload() {
  return {
    svstudio: 1,
    root: State.root || '',
    name: State.root ? basename(State.root) : '',
    savedAt: new Date().toISOString(),
    openFiles: Array.from(State.models.keys()),
    activeFile: State.activePath || '',
    compileOptions: State.compileOptions || '',
    runOptions: State.runOptions || '',
  };
}

// Persist the free-form compile/run options into the associated .svstudio
// project file; if none exists yet create <rootname>.svstudio in the root.
async function persistOptionsToProject() {
  if (!State.root) return false;
  try {
    let path = State.projectFile;
    if (!path) {
      path = basename(State.root) + '.svstudio';
      const rel = path;
      await apiPut('/api/save', { path: rel, content: JSON.stringify(svstudioPayload(), null, 2) });
      State.projectFile = rel;
    } else {
      await apiPut('/api/project_save_file', {
        path, content: JSON.stringify(svstudioPayload(), null, 2)
      });
    }
    return true;
  } catch (e) {
    setStatus('选项保存失败: ' + e.message, false);
    return false;
  }
}

async function doSaveProjectStudio() {
  if (!State.root) { setStatus('请先打开一个项目再保存', false); return; }
  const old = document.getElementById('menuDialog');
  if (old) old.remove();
  const d = document.createElement('div'); d.id = 'menuDialog'; d.className = 'modal menu-dialog';
  d.innerHTML = '<div class="palette-box" style="max-width:520px;padding:20px">'
    + '<h3 style="margin:0 0 12px;color:#fff;font-weight:400">保存项目 (.svstudio)</h3>'
    + '<label style="color:#bbb">文件名（保存在项目根目录）</label>'
    + '<input id="spName" value="' + esc(basename(State.projectFile || (basename(State.root) + '.svstudio'))) + '" style="width:100%;margin-top:6px;padding:6px;background:#1e1e1e;color:#fff;border:1px solid #444"/>'
    + '<p style="color:#888;margin-top:8px;font-size:12px">保存根目录、打开的文件、活动标签页及编译/运行选项；缺少 .svstudio 后缀时会自动补上。</p>'
    + '<div style="margin-top:16px;text-align:right">'
    + '<button class="welcome-btn" id="spCancel" style="background:#333;margin-right:8px">取消</button>'
    + '<button class="welcome-btn" id="spOk">保存</button></div></div>';
  document.body.appendChild(d);
  const input = d.querySelector('#spName');
  input.focus(); input.select();
  const submit = async () => {
    let name = (input.value || '').trim();
    if (!name) return;
    if (!/\.svstudio$/i.test(name)) name += '.svstudio';
    try {
      await apiPut('/api/save', { path: name, content: JSON.stringify(svstudioPayload(), null, 2) });
      State.projectFile = name;
      setStatus('项目已保存：' + name, true);
      d.remove();
    } catch (e) { setStatus('保存项目失败: ' + e.message, false); }
  };
  d.querySelector('#spCancel').onclick = () => d.remove();
  d.onclick = (e) => { if (e.target === d) d.remove(); };
  d.querySelector('#spOk').onclick = submit;
  input.onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); submit(); } };
}

async function doOpenProjectFile() {
  // 1) Native shell: real Windows file dialog filtered on *.svstudio.
  let path = null;
  try {
    if (window.pywebview && window.pywebview.api &&
        typeof window.pywebview.api.pick_project_file === 'function') {
      path = await window.pywebview.api.pick_project_file();
    }
  } catch (_) { /* fall through */ }
  // 2) Browser / CDP fallback: manual absolute path prompt.
  if (!path) {
    path = window.prompt(t('请输入 .svstudio 项目文件的绝对路径：'), '');
    if (path) path = path.trim();
  }
  if (!path) return;
  try {
    const r = await apiPost('/api/project_file', { path });
    const data = (r && r.data) || {};
    if (!data.root) throw new Error('项目文件缺少根目录字段');
    if (data.root !== State.root) {
      await openProject(data.root);
    }
    // Restore the recorded tabs (relative paths); skip missing files quietly.
    for (const p of (data.openFiles || [])) {
      try { if (!State.models.has(p)) await openFile(p); } catch (_) {}
    }
    if (data.activeFile) {
      try { await openFile(data.activeFile); } catch (_) {}
    }
    State.projectFile = data.path || path;
    State.compileOptions = data.compileOptions || '';
    State.runOptions = data.runOptions || '';
    if (State.compileOptions || State.runOptions) setStatus(t('编译 / 运行选项已恢复'), true);
    showEditor();
    setStatus(t('已打开项目：{0}', data.name || basename(data.root)), true);
  } catch (e) {
    setStatus('打开项目失败：' + e.message, false);
  }
}

async function doSyncCloud() {
  if (!State.root) { setStatus('请先打开一个项目', false); return; }
  try {
    const r = await fetch('/api/sync_snapshot', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    });
    if (!r.ok) { setStatus('快照导出失败', false); return; }
    const blob = await r.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = 'svstudio-snapshot.zip';
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    setStatus('已导出项目快照 svstudio-snapshot.zip');
  } catch (e) { setStatus('快照导出失败: ' + e.message, false); }
}

// Autorun = one click: locate Verilator (real adapter probe via /api/tools)
// then compile + simulate in one shot. No option dialogs, no top-module
// prompt unless the user configured a top in the project file.
async function doAutorun() {
  if (!State.root) { setStatus('请先打开一个项目', false); togglePanel(true); switchPanelTab('clog'); return; }
  togglePanel(true);
  switchPanelTab('clog');
  try {
    const data = await apiGet('/api/tools');
    const tools = data.tools || {};
    const paths = data.paths || {};
    if (!tools.verilator) {
      const msg = t('未找到 Verilator。请先安装 Verilator，或将其可执行文件放入内置工具目录后重试。');
      State.compileLog = msg;
      const clog = $('#compileLog');
      if (clog) clog.textContent = msg;
      setStatus(msg, false);
      doShowDialog(t('工具检查'), msg, 'info');
      return;
    }
    const vpath = paths.verilator || 'verilator';
    setStatus(t('已找到 Verilator：') + vpath + ' · ' + t('开始一键编译运行…'), true);
    await doRunAll(true);
  } catch (e) {
    doShowDialog(t('工具检查'), t('无法检测工具状态: ') + e.message, 'info');
  }
}

function doToggleVerboseLog() {
  State.verboseLog = !State.verboseLog;
  localStorage.setItem('sv.verboseLog', State.verboseLog ? '1' : '0');
  setStatus('详细编译日志：' + (State.verboseLog ? '已开启（下次编译生效）' : '已关闭'));
}

async function resolveRunTop() {
  const cfg = await getConfigSilent();
  const configured = cfg && cfg.sim_params && cfg.sim_params.top;
  if (configured) return String(configured);
  const ans = window.prompt(t('顶层模块名（留空自动探测）:'), State.simTop || '');
  if (ans === null) return null;
  State.simTop = ans.trim();
  return State.simTop;
}
function buildRunOpts(top) {
  const opts = { verbose: State.verboseLog };
  // Never send an empty top: the backend merges under project sim_params.top.
  if (top) opts.top = top;
  if (State.compileOptions) opts.compile_options = State.compileOptions;
  if (State.runOptions) opts.run_options = State.runOptions;
  return opts;
}
function optionPayload() {
  return { compile_options: State.compileOptions, run_options: State.runOptions };
}
async function refreshAfterSimulate(data) {
  const payload = data && data.data ? data.data : {};
  if (payload.waveform) {
    State.lastWaveform = payload.waveform;
    openWaveformInline(State.lastWaveform);
  }
  try { await reloadLogs(payload.log_file ? relOf(payload.log_file) : ''); } catch (_) {}
}

async function doRunCompile() {
  if (!State.root) { setStatus('请先打开一个项目', false); return; }
  const top = await resolveRunTop();
  if (top === null) return;
  setStatus('编译中...');
  try {
    const data = await apiPost('/api/compile', { opts: buildRunOpts(top), ...optionPayload() });
    renderSimResult('compile', data);
    setStatus(data.ok ? '编译成功' : (t('编译失败：') + (data.error || '')), data.ok);
  } catch (e) {
    setStatus(t('编译请求失败: ') + e.message, false);
  }
}

async function doRunSimulate() {
  if (!State.root) { setStatus('请先打开一个项目', false); return; }
  const top = await resolveRunTop();
  if (top === null) return;
  setStatus('仿真中...');
  try {
    const data = await apiPost('/api/simulate', { opts: buildRunOpts(top), ...optionPayload() });
    renderSimResult('simulate', data);
    if (data.ok) {
      setStatus('仿真完成');
      if (data.data && (data.data.waveform || data.data.log_file)) {
        setStatus('仿真完成，波形已生成');
        await refreshAfterSimulate(data);
      }
    } else {
      setStatus(t('仿真失败：') + (data.error || ''), false);
    }
  } catch (e) {
    setStatus(t('仿真请求失败: ') + e.message, false);
  }
}

function doRunStop() {
  setStatus('没有正在运行的任务');
}

// Combined "Run" = compile then simulate in one shot. Reuses the same backend
// adapter pipeline as the standalone compile/simulate actions (no hardcoded
// subprocess), and aborts the simulate step if compile fails.
async function doRunAll(auto) {
  if (!State.root) { setStatus('请先打开一个项目', false); return; }
  let top;
  if (auto) {
    // One-click Autorun: configured top if any, otherwise let the backend /
    // Verilator auto-detect it (no modal prompt).
    const cfg = await getConfigSilent();
    top = (cfg && cfg.sim_params && cfg.sim_params.top) || State.simTop || '';
  } else {
    top = await resolveRunTop();
    if (top === null) return;
  }
  setStatus('编译中...');
  try {
    const cdata = await apiPost('/api/compile', { opts: buildRunOpts(top), ...optionPayload() });
    renderSimResult('compile', cdata);
    if (!cdata.ok) {
      setStatus(t('编译失败，已中止运行：') + (cdata.error || ''), false);
      return;
    }
    setStatus('编译成功，开始仿真...');
    const sdata = await apiPost('/api/simulate', { opts: buildRunOpts(top), ...optionPayload() });
    renderSimResult('simulate', sdata);
    if (sdata.ok) {
      setStatus('运行完成');
      if (sdata.data && (sdata.data.waveform || sdata.data.log_file)) {
        setStatus('运行完成，波形已生成');
        await refreshAfterSimulate(sdata);
      }
    } else {
      setStatus(t('仿真失败：') + (sdata.error || ''), false);
    }
  } catch (e) {
    setStatus(t('运行请求失败: ') + e.message, false);
  }
}

/* ---------------- Lint (static analysis) ---------------- */
async function doLint() {
  if (!State.root) { setStatus('请先打开一个项目', false); return; }
  setStatus('静态检查中...');
  try {
    const data = await apiPost('/api/lint', { opts: {} });
    renderLint(data);
    const diags = (data.data && data.data.diagnostics) || [];
    setStatus(diags.length
      ? t('Lint 完成，发现 {0} 条提示', diags.length)
      : t('Lint 完成，无问题'), diags.length === 0);
  } catch (e) {
    setStatus('Lint 请求失败: ' + e.message, false);
  }
}

function renderLint(data) {
  togglePanel(true);
  switchPanelTab('lint');
  const diags = (data.data && data.data.diagnostics) || [];
  $("#lintCount").textContent = diags.length ? `(${diags.length})` : "";
  if (!diags.length) {
    $("#lintList").innerHTML = `<div class="kv">${esc(t('✅ 未发现问题（lint {0}）', data.ok ? t('通过') : t('返回非 0')))}</div>`;
    return;
  }
  const order = { error: 0, warning: 1, info: 2 };
  diags.sort((a, b) => ((order[a.severity]) ?? 9) - ((order[b.severity]) ?? 9));
  $("#lintList").innerHTML = diags.map((d) => `
    <div class="row sev-${esc(d.severity)}" data-file="${esc(d.file)}" data-line="${d.line}">
      <span class="ric codicon ${d.severity === 'error' ? 'codicon-error' : 'codicon-warning'}"></span>
      <div class="rbody">
        <div class="rtitle">${esc(d.message)}</div>
        <div class="rfile">${esc(basename(d.file))}:${d.line}</div>
      </div>
    </div>`).join("");
  $$("#lintList .row").forEach((r) => r.onclick = () => {
    showEditor();
    openFile(r.dataset.file).then(() => jumpTo(r.dataset.file, parseInt(r.dataset.line, 10), 1));
  });
}

function debugWaveform() {
  openWaveformPath(State.lastWaveform);
}

// Open a waveform inside the IDE's own waveform view (no external GTKWave
// needed) — the SVStudio equivalent of Verdi `-ssf <waveform.db>`. Accepts the
// most-recent sim waveform (State.lastWaveform) or any project .vcd path
// (absolute or relative to the project root).
function openWaveformInline(path) {
  if (!path) { setStatus('暂无波形，请先仿真或在列表中选择', false); return; }
  if (State.activeView !== 'waveform') switchView('waveform', false);
  const frame = $('#waveformFrame');
  if (frame) frame.src = '/api/waveform/view?path=' + encodeURIComponent(path);
  const info = $('#waveformInfo');
  if (info) info.textContent = t('波形：{0}', path);
  setStatus('已打开波形：' + path);
}

// Back-compat alias used by debugWaveform() and the simulate/regress "波形" links.
function openWaveformPath(path) {
  openWaveformInline(path);
}

// Best-effort project-relative form of an absolute path (falls back to input).
function relOf(p) {
  if (!p || !State.root) return p;
  try {
    const rel = String(p).replace(/\\/g, '/');
    const base = String(State.root).replace(/\\/g, '/').replace(/\/$/, '');
    if (rel.startsWith(base + '/')) return rel.slice(base.length + 1);
  } catch (_) {}
  return p;
}

let _waveformWired = false;
let _logAutoLoaded = false;   // auto-load the first log only once per session

// Refresh the log dropdown and load the newest (or preferred) log into the
// log pane. The backend lists logs newest-first, so logs[0] is the run that
// just finished.
async function reloadLogs(preferRel) {
  const logSel = $('#logSelect');
  const logContent = $('#logContent');
  if (!logSel) return;
  // Always (re)bind: the log tab may be populated by a simulation before the
  // waveform view has wired its first-open handlers.
  logSel.onchange = async () => {
    const p = logSel.value;
    if (!p) return;
    try {
      const d = await apiGet('/api/logs/read?path=' + encodeURIComponent(p));
      if (logContent) logContent.textContent = d.content || '';
    } catch (e) { if (logContent) logContent.textContent = t('读取日志失败: ') + e.message; }
  };
  try {
    const d = await apiGet('/api/logs/list');
    const logs = (d.logs || []);
    logSel.innerHTML = logs.length
      ? logs.map((l) => `<option value="${esc(l)}">${esc(l)}</option>`).join('')
      : '<option value="">（尚未生成仿真日志 — 运行仿真后自动出现）</option>';
    let pick = '';
    if (preferRel && logs.indexOf(preferRel) >= 0) pick = preferRel;
    else if (!_logAutoLoaded && logs.length) pick = logs[0];
    if (pick) {
      _logAutoLoaded = true;
      logSel.value = pick;
      const lp = await apiGet('/api/logs/read?path=' + encodeURIComponent(pick));
      if (logContent) logContent.textContent = lp.content || '';
    }
  } catch (e) {
    logSel.innerHTML = '<option value="">加载失败</option>';
  }
}

async function loadWaveformView() {
  const sel = $('#waveformSelect');
  const logSel = $('#logSelect');
  const frame = $('#waveformFrame');
  const logContent = $('#logContent');
  if (!sel || !logSel || !frame) return;
  if (!_waveformWired) {
    _waveformWired = true;
    $('#waveformOpen').onclick = () => { const p = sel.value; if (p) openWaveformInline(p); };
    logSel.onchange = async () => {
      const p = logSel.value;
      if (!p) return;
      try {
        const d = await apiGet('/api/logs/read?path=' + encodeURIComponent(p));
        if (logContent) logContent.textContent = d.content || '';
      } catch (e) { if (logContent) logContent.textContent = t('读取日志失败: ') + e.message; }
    };
  }
  // Populate the VCD list; auto-load the latest sim waveform (or first) on the
  // first open only, so re-clicking the icon keeps the current selection.
  try {
    const d = await apiGet('/api/waveform/list');
    const wfs = (d.waveforms || []);
    sel.innerHTML = wfs.length
      ? wfs.map((w) => `<option value="${esc(w)}">${esc(w)}</option>`).join('')
      : '<option value="">（尚未生成波形 — 运行仿真后自动出现，类似 Verdi -ssf）</option>';
    const already = frame.src && frame.src.indexOf('/api/waveform/view') >= 0;
    if (wfs.length && !already) {
      const pick = (State.lastWaveform && wfs.indexOf(relOf(State.lastWaveform)) >= 0)
        ? relOf(State.lastWaveform) : wfs[0];
      sel.value = pick;
      frame.src = '/api/waveform/view?path=' + encodeURIComponent(pick);
      const info = $('#waveformInfo');
      if (info) info.textContent = '波形：' + pick;
    }
  } catch (e) { sel.innerHTML = '<option value="">加载失败</option>'; }
  // Populate the log list; auto-load the newest log on the first open only.
  await reloadLogs('');
}

// Surface the waveform/log view on project open if waveforms already exist in
// the project (e.g. from a prior simulation). Honors the "自动加载最近波形"
// preference. Runs in the background and is a no-op when there are no .vcd yet.
async function maybeOpenWaveform() {
  try {
    const d = await apiGet('/api/waveform/list');
    const wfs = (d.waveforms || []);
    // Never hijack the view if the user already clicked somewhere while this
    // async lookup was in flight.
    if (_viewTouchedByUser) return;
    if (wfs.length && State.activeView !== 'waveform') {
      switchView('waveform', false);
      setStatus('已自动打开仿真波形与日志（项目中存在历史 .vcd）');
    }
  } catch (e) { /* no waveforms / endpoint unavailable — ignore */ }
}

let _regressJobId = null;
async function doRegressRun() {
  if (!State.root) { setStatus('请先打开一个项目', false); return; }
  setStatus('回归运行中...');
  try {
    const data = await apiPost('/api/regress', { list: 'regress.list', opts: { root: State.root }, async: true });
    if (!data.job_id) { renderRegress(data); setStatus(t('回归完成：{0}/{1} 通过', data.passed, data.total)); return; }
    _regressJobId = data.job_id;
    pollRegress(data.job_id);
  } catch (e) {
    setStatus('回归失败: ' + e.message, false);
  }
}

function pollRegress(jobId) {
  const timer = setInterval(async () => {
    try {
      const s = await apiGet('/api/regress_status?job=' + encodeURIComponent(jobId));
      if (s.status === 'running') { setStatus('回归运行中… (任务 ' + jobId.slice(0, 8) + ')'); return; }
      clearInterval(timer);
      if (s.status === 'cancelled') { setStatus('回归已取消'); renderRegress(s.result || {}); return; }
      if (s.status === 'error') { setStatus('回归出错: ' + ((s.result && s.result.error) || ''), false); return; }
      renderRegress(s.result || {});
      const r = s.result || {};
      setStatus(t('回归完成：{0}/{1} 通过', r.passed || 0, r.total || 0));
    } catch (e) {
      clearInterval(timer);
      setStatus('回归状态获取失败: ' + e.message, false);
    }
  }, 800);
}

async function doRegressStop() {
  if (!_regressJobId) { setStatus('没有正在运行的回归任务'); return; }
  try {
    const r = await apiPost('/api/regress_stop', { job_id: _regressJobId });
    if (r.ok) setStatus('已请求停止回归');
    else setStatus('停止失败：' + (r.error || ''), false);
  } catch (e) { setStatus('停止失败: ' + e.message, false); }
}

async function doRegressReport() {
  if (!State.root) { setStatus('请先打开一个项目', false); return; }
  try {
    // Probe first: a plain GET on a missing report answers 404, which the
    // browser records as a console error. The probe endpoint always answers
    // 200 so an empty state never pollutes the console.
    const probe = await apiGet('/api/regress_report?check=1');
    if (!probe || !probe.exists) {
      doShowDialog('回归报告', '尚未生成回归报告。\n\n请先运行「运行回归」生成报告。', 'info');
      return;
    }
    const r = await apiGet('/api/regress_report');
    if (typeof r === 'string' && r.indexOf('<!DOCTYPE') === -1 && r.indexOf('<html') === -1) {
      // JSON error envelope (e.g. 404 "no report yet")
      let msg = '尚未生成回归报告。';
      try { const j = JSON.parse(r); if (j.error) msg = j.error; } catch (_) {}
      doShowDialog('回归报告', msg + '\n\n请先运行「运行回归」生成报告。', 'info');
      return;
    }
    // Backend returns the HTML report directly; open it in a new tab.
    const blob = new Blob([r], { type: 'text/html' });
    const url = URL.createObjectURL(blob);
    window.open(url, '_blank');
    setStatus('已打开回归报告');
  } catch (e) {
    doShowDialog('回归报告', '无法打开回归报告: ' + e.message + '\n\n请先运行「运行回归」生成报告。', 'info');
  }
}

/* ---------------- Debug Console rendering ---------------- */
function appendDebug(html) {
  // The Debug Console exists both in the GUI Debug view (#debugConsole) and
  // in the bottom panel tab (#debugPanelConsole); keep both in sync.
  document.querySelectorAll('#debugConsole, #debugPanelConsole').forEach((dc) => {
    if (!dc) return;
    // Drop the "run a simulation to see output here" placeholder the first time
    // real output arrives, otherwise it sits on top of every transcript.
    const ph = dc.querySelector(':scope > .kv');
    if (ph) ph.remove();
    dc.innerHTML += html;
    dc.scrollTop = dc.scrollHeight;
  });
}

let _dbgBlockSeq = 0;

// Colourise a raw toolchain line. Deliberately conservative: only obvious
// error/warning markers are highlighted so ordinary output stays neutral.
function logLineClass(line) {
  const s = String(line);
  if (/(^|\W)(error|fatal|\*\* Error|%Error)(\W|:|$)/i.test(s)) return 'dbg-error';
  if (/(^|\W)(warning|\*\* Warning|%Warning)(\W|:|$)/i.test(s)) return 'dbg-warning';
  return '';
}

// Render EVERY line of a captured stream as its own console row. Blank lines
// are preserved (as &nbsp;) so the transcript matches what the tool printed —
// the previous renderer dropped stdout entirely and only showed a verdict.
function renderLogLines(text, streamClass) {
  if (!text) return '';
  const lines = String(text).replace(/\r\n?/g, '\n').split('\n');
  while (lines.length && lines[lines.length - 1] === '') lines.pop();
  return lines.map((l) =>
    `<div class="dbg-line ${streamClass} ${logLineClass(l)}">${l ? esc(l) : '&nbsp;'}</div>`
  ).join('');
}

function renderStage(st) {
  let h = `<div class="dbg-stage">▶ ${esc(st.name || 'run')}</div>`;
  if (st.command) h += `<div class="dbg-cmd">$ ${esc(st.command)}</div>`;
  if (st.cwd) h += `<div class="dbg-meta">${esc(t('工作目录：{0}', st.cwd))}</div>`;
  const body = renderLogLines(st.stdout, 'dbg-out')
    + renderLogLines(st.stderr, 'dbg-errout');
  h += body;
  if (st.note) h += `<div class="dbg-line dbg-error">${esc(st.note)}</div>`;
  if (!body && !st.note) h += `<div class="dbg-meta dbg-sub">（该阶段无输出）</div>`;
  const okStage = Number(st.exit_code) === 0;
  h += `<div class="dbg-meta ${okStage ? 'dbg-ok' : 'dbg-err'}">`
    + esc(t('退出码 {0}', st.exit_code))
    + (st.duration_ms ? esc(t(' · 耗时 {0} ms', st.duration_ms)) : '')
    + `</div>`;
  return h;
}

// Plain-text transcript for the dedicated Compile Log bottom-panel tab.
function formatSimText(kind, data) {
  const payload = (data && data.data) || {};
  const lines = [];
  const stamp = new Date().toLocaleString('zh-CN', { hour12: false });
  lines.push('[' + stamp + '] ' + (kind === 'compile' ? '编译' : '仿真') +
    (data && data.ok ? '成功' : '失败') +
    (data && data.error ? ' - ' + data.error : ''));
  if (payload.simulator) lines.push('simulator: ' + payload.simulator);
  const srcs = payload.files || [];
  if (srcs.length) lines.push('files (' + srcs.length + '):\n  ' + srcs.join('\n  '));
  const stages = payload.stages || [];
  if (stages.length) {
    for (const st of stages) {
      lines.push('');
      lines.push('== ' + (st.name || 'run') + ' ==');
      if (st.command) lines.push('$ ' + st.command);
      if (st.cwd) lines.push('cwd: ' + st.cwd);
      if (st.stdout) lines.push(String(st.stdout).replace(/\r\n?/g, '\n').replace(/\n+$/, ''));
      if (st.stderr) lines.push(String(st.stderr).replace(/\r\n?/g, '\n').replace(/\n+$/, ''));
      if (st.note) lines.push(st.note);
      lines.push('exit_code=' + st.exit_code + (st.duration_ms ? ' duration_ms=' + st.duration_ms : ''));
    }
  } else {
    if (data && data.stdout) lines.push(String(data.stdout).replace(/\r\n?/g, '\n').replace(/\n+$/, ''));
    if (data && data.stderr) lines.push(String(data.stderr).replace(/\r\n?/g, '\n').replace(/\n+$/, ''));
    if (data && data.exit_code != null) lines.push('exit_code=' + data.exit_code);
  }
  const diags = payload.diagnostics || [];
  if (diags.length) {
    lines.push('');
    lines.push('== diagnostics ==');
    for (const d of diags) {
      lines.push('[' + d.severity + '] ' + d.file + ':' + d.line + ':' + d.column + ' ' + d.message);
    }
  }
  return lines.join('\n');
}

function renderSimResult(kind, data) {
  togglePanel(true);
  const label = kind === 'compile' ? t('编译') : t('仿真');
  const blockId = 'dbgBlk' + (++_dbgBlockSeq);
  const ts = new Date().toLocaleTimeString('zh-CN', { hour12: false });
  const payload = data.data || {};
  const stages = payload.stages || [];
  const diags = payload.diagnostics || [];
  const nErr = diags.filter((d) => d.severity === 'error').length;
  const nWarn = diags.filter((d) => d.severity === 'warning').length;

  let html = `<div class="dbg-block" id="${blockId}">`;
  html += `<div class="dbg-head">[${ts}] ${esc(t('{0}结果：', label))}`
    + (data.ok ? '<span class="dbg-ok">' + esc(t('成功')) + '</span>' : '<span class="dbg-err">' + esc(t('失败')) + '</span>')
    + (data.error ? ` <span class="dbg-err">${esc(data.error)}</span>` : '')
    + ` <a href="#" class="dbg-copy" data-target="${blockId}">${esc(t('复制日志'))}</a></div>`;

  // 0) What was run: the backend that executed and the exact source list.
  //    A silent-but-successful compile still yields a meaningful transcript.
  if (payload.simulator) {
    html += `<div class="dbg-meta">${esc(t('仿真器：{0}', payload.simulator))}`
      + (payload.verbose ? esc(t('（详细日志已开启）')) : '') + `</div>`;
  }
  const srcs = payload.files || [];
  if (srcs.length) {
    html += `<div class="dbg-meta">${esc(t('输入文件（{0}）：', srcs.length))}</div>`;
    for (const f of srcs) html += `<div class="dbg-line dbg-out">${esc(f)}</div>`;
  }

  // 1) Full toolchain transcript, stage by stage (compile -> simulate).
  if (stages.length) {
    for (const st of stages) html += renderStage(st);
  } else {
    // Adapter didn't report stages (or an early failure): still print every
    // captured line rather than swallowing them.
    const body = renderLogLines(data.stdout, 'dbg-out')
      + renderLogLines(data.stderr, 'dbg-errout');
    html += body || `<div class="dbg-meta dbg-sub">（工具未输出任何日志）</div>`;
    if (data.exit_code != null) {
      html += `<div class="dbg-meta">${esc(t('退出码 {0}', data.exit_code))}</div>`;
    }
  }

  // 2) Parsed, clickable diagnostics on top of the raw transcript.
  html += `<div class="dbg-meta">${esc(t('诊断汇总：错误 {0} · 警告 {1}', nErr, nWarn))}</div>`;
  for (const d of diags) {
    html += `<div class="dbg-diag dbg-${esc(d.severity)}" data-file="${esc(d.file)}" data-line="${d.line}">`
      + `[${esc(d.severity)}] ${esc(d.file)}:${d.line}:${d.column} ${esc(d.message)}</div>`;
  }

  // 3) Artifacts produced by the run.
  if (payload.artifact) {
    html += `<div class="dbg-meta">${esc(t('产物：{0}', payload.artifact))}</div>`;
  }
  if (payload.waveform) {
    const wf = payload.waveform;
    html += `<div class="dbg-wave">${esc(t('波形：'))}<a href="#" onclick="openWaveformPath(${JSON.stringify(wf)}); return false;">${esc(wf)}</a></div>`;
  }
  html += `</div>`;

  appendDebug(html);
  document.querySelectorAll('#debugConsole .dbg-diag, #debugPanelConsole .dbg-diag').forEach((el) => {
    el.onclick = () => jumpTo(el.dataset.file, parseInt(el.dataset.line, 10), 1);
  });
  document.querySelectorAll('#debugConsole .dbg-copy, #debugPanelConsole .dbg-copy').forEach((a) => {
    a.onclick = (ev) => {
      ev.preventDefault();
      const blk = document.getElementById(a.dataset.target);
      if (!blk) return;
      const text = blk.innerText.replace(new RegExp('\\n?' + t('复制日志').replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\n?'), '\n');
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(() => setStatus(t('日志已复制到剪贴板')));
      } else {
        setStatus(t('当前浏览器不支持剪贴板 API'), false);
      }
    };
  });
  // Dedicated log tabs in the bottom panel: compile log and simulation log.
  if (kind === 'compile') {
    State.compileLog = formatSimText('compile', data);
    const clog = $('#compileLog');
    if (clog) clog.textContent = State.compileLog;
    const ci = $('#compileLogInfo');
    if (ci) ci.textContent = ts + ' · ' + (data.ok ? t('成功') : t('失败'));
    switchPanelTab('clog');
  } else {
    switchPanelTab('slog');
  }
}

function renderRegress(data) {
  let html = `<div class="dbg-head">${esc(t('回归报告：通过 {0}/{1}，失败 {2}', data.passed, data.total, data.failed))}</div>`;
  if (data.report_url) {
    html += `<div class="dbg-reg"><a href="${esc(data.report_url)}" target="_blank" rel="noopener">${esc(t('查看 HTML 报告'))}</a></div>`;
  }
  if (data.gate != null) {
    const ok = data.gate_pass ? 'dbg-ok' : 'dbg-err';
    const label = data.gate_pass ? t('通过') : t('不通过');
    html += `<div class="dbg-reg ${ok}">${esc(t('门禁（通过率≥{0}）：{1}', data.gate, label))}</div>`;
  }
  for (const r of (data.results || [])) {
    html += `<div class="dbg-reg ${r.ok ? 'dbg-ok' : 'dbg-err'}">`
      + `[${r.ok ? 'PASS' : 'FAIL'}] ${esc(r.name)} `
      + `<span class="dbg-sub">${esc(r.tb)}</span>`
      + (r.waveform ? ` <a href="#" onclick="openWaveformPath(${JSON.stringify(r.waveform)}); return false;">${esc(t('波形'))}</a>` : '')
      + (r.error ? ` <span class="dbg-sub">${esc(r.error)}</span>` : '')
      + `</div>`;
  }
  appendDebug(html);
}

/* ---------------- Verification coverage view ---------------- */
function _covPct(v) {
  var n = Number(v) || 0;
  return Math.max(0, Math.min(100, n));
}
function _covMetricsHtml(metrics, withTest) {
  return (metrics || []).map((m) => {
    var pct = _covPct(m.percent);
    var label = (withTest && m.test ? esc(m.test) + ' · ' : '') + esc(m.name || '');
    return '<div class="cov-row"><span class="cov-name">' + label + '</span>' +
      '<span class="cov-track"><span class="cov-fill" style="width:' + pct.toFixed(1) + '%"></span></span>' +
      '<span class="cov-pct">' + pct.toFixed(1) + '%</span></div>';
  }).join("");
}
function renderCoverage(data) {
  var body = $('#coverageBody'); if (!body) return;
  var info = $('#coverageInfo'); var sum = $('#coverageSummary');
  if (sum) sum.textContent = "";
  if (!data || !data.ok) {
    if (info) info.textContent = "";
    body.innerHTML = '<div class="kv" data-i18n="coverage.empty">No coverage data yet.</div>';
    return;
  }
  var runs = data.functional_runs || [];
  var code = data.code_coverage || [];
  var archived = data.archived;
  var wf = data.waveform_activity;
  if (info) {
    info.innerHTML = '<span data-i18n="coverage.simLogsCount">Simulation logs</span>: ' + runs.length +
      ' · <span data-i18n="coverage.codeCount">Code coverage files</span>: ' + code.length;
  }
  var parts = [];
  if (archived && archived.metrics && archived.metrics.length) {
    parts.push('<section class="cov-card"><div class="cov-card-title"><span class="codicon codicon-archive"></span> ' +
      '<span data-i18n="coverage.archived">Archived coverage report</span>' +
      '<span class="cov-badge">' + esc(archived.simulator || '') + (archived.seed != null ? ' · seed ' + esc(String(archived.seed)) : '') + '</span></div>' +
      '<div class="cov-sub">' + esc(archived.source || '') + '</div>' +
      _covMetricsHtml(archived.metrics, true) + '</section>');
  }
  if (wf) {
    parts.push('<section class="cov-card"><div class="cov-card-title"><span class="codicon codicon-pulse"></span> ' +
      '<span data-i18n="coverage.waveform">Waveform activity</span>' +
      '<span class="cov-badge">' + esc(wf.waveform || '') + '</span></div>' +
      '<div class="cov-row"><span class="cov-name" data-i18n="coverage.signalsToggled">Signals toggled</span>' +
      '<span class="cov-track"><span class="cov-fill" style="width:' + _covPct(wf.percent).toFixed(1) + '%"></span></span>' +
      '<span class="cov-pct">' + _covPct(wf.percent).toFixed(1) + '%</span></div>' +
      '<div class="cov-sub">' + esc(String(wf.signals_toggled || 0)) + ' / ' + esc(String(wf.signals_total || 0)) +
      ' · ' + esc(String(wf.transitions || 0)) + '</div></section>');
  }
  code.forEach((c) => {
    var byType = Object.keys(c.by_type || {}).map((k) => {
      var t = c.by_type[k];
      var pct = t.total ? (t.covered * 100 / t.total) : 0;
      return '<div class="cov-row"><span class="cov-name">' + esc(k) + '</span>' +
        '<span class="cov-track"><span class="cov-fill" style="width:' + _covPct(pct).toFixed(1) + '%"></span></span>' +
        '<span class="cov-pct">' + _covPct(pct).toFixed(1) + '% (' + t.covered + '/' + t.total + ')</span></div>';
    }).join("");
    parts.push('<section class="cov-card"><div class="cov-card-title"><span class="codicon codicon-graph-line"></span> ' +
      '<span data-i18n="coverage.code">Verilator code coverage</span>' +
      '<span class="cov-badge">' + esc(c.file || '') + '</span></div>' +
      '<div class="cov-row"><span class="cov-name" data-i18n="coverage.points">Coverage points</span>' +
      '<span class="cov-track"><span class="cov-fill" style="width:' + _covPct(c.percent).toFixed(1) + '%"></span></span>' +
      '<span class="cov-pct">' + _covPct(c.percent).toFixed(1) + '% (' + c.covered + '/' + c.total + ')</span></div>' +
      byType + '</section>');
  });
  if (runs.length) {
    var rows = runs.slice(0, 20).map((r) => {
      var max = _covPct(r.max_percent);
      return '<div class="cov-run"><div class="cov-run-head"><span class="cov-run-test">' + esc(r.test || '') + '</span>' +
        '<span class="cov-badge">' + esc(r.simulator || '?') + '</span>' +
        '<span class="cov-sub">' + esc(r.log || '') + '</span>' +
        '<span class="cov-pct">' + max.toFixed(1) + '%</span></div>' + _covMetricsHtml(r.metrics, false) + '</div>';
    }).join("");
    parts.push('<section class="cov-card"><div class="cov-card-title"><span class="codicon codicon-output"></span> ' +
      '<span data-i18n="coverage.simLogs">Simulation log coverage</span>' +
      '<span class="cov-badge">' + runs.length + '</span></div>' + rows + '</section>');
  }
  body.innerHTML = parts.length ? parts.join("") : '<div class="kv" data-i18n="coverage.empty">No coverage data yet.</div>';
}
async function loadCoverage() {
  var body = $('#coverageBody'); if (!body) return;
  body.innerHTML = '<div class="kv" data-i18n="coverage.loading">Loading coverage…</div>';
  try {
    var d = await apiGet('/api/coverage');
    renderCoverage(d);
  } catch (e) {
    body.innerHTML = '<div class="kv">' + esc(t('覆盖率加载失败：') + (e && e.message ? e.message : e)) + '</div>';
  }
  var btn = $('#coverageRefresh');
  if (btn) btn.onclick = () => loadCoverage();
}

async function doCheckUpdate() {
  try {
    const v = await apiGet('/api/version');
    doShowDialog(t('检查更新'), t('当前版本：') + (v.version || '0.1.0') + '\n\n' +
      'SystemVerilogStudio v' + (v.version || '0.1.0') + t(' 已是最新版本。\n\n') +
      t('更新日志：\n') +
      t('- 菜单栏全功能支持\n') +
      t('- Welcome 页 + 最近项目\n') +
      t('- AI Chat 助手\n') +
      '- Debug Console', 'info');
  } catch (e) {
    doShowDialog(t('检查更新'), t('无法检查更新: ') + e.message, 'info');
  }
}

async function doGitCommit() {
  if (!State.root) { setStatus('请先打开一个项目', false); return; }
  const dlg = document.getElementById('menuDialog');
  if (dlg) dlg.remove();
  const d = document.createElement('div'); d.id = 'menuDialog'; d.className = 'modal menu-dialog';
  d.innerHTML = '<div class="palette-box" style="max-width:520px;padding:20px">'
    + '<h3 style="margin:0 0 12px;color:#fff;font-weight:400">Git 提交</h3>'
    + '<label style="color:#bbb">提交信息（仅提交已暂存更改）</label>'
    + '<textarea id="gitMsg" style="width:100%;height:120px;margin-top:6px;background:#1e1e1e;color:#fff;border:1px solid #444;font-family:monospace"></textarea>'
    + '<p style="color:#888;margin-top:8px;font-size:12px">仅提交已 git add 的文件，不会自动暂存未跟踪文件。</p>'
    + '<div style="margin-top:16px;text-align:right">'
    + '<button class="welcome-btn" id="gitCancel" style="background:#333;margin-right:8px">取消</button>'
    + '<button class="welcome-btn" id="gitOk">提交</button></div></div>';
  document.body.appendChild(d);
  d.querySelector('#gitCancel').onclick = () => d.remove();
  d.onclick = (e) => { if (e.target === d) d.remove(); };
  d.querySelector('#gitOk').onclick = async () => {
    const msg = d.querySelector('#gitMsg').value.trim();
    if (!msg) { setStatus('提交信息不能为空', false); return; }
    d.querySelector('#gitOk').disabled = true;
    try {
      const r = await apiPost('/api/git_commit', { message: msg });
      if (r.ok) { setStatus('已提交：' + (r.output || '')); refreshGitStatus(); }
      else setStatus('提交失败：' + (r.error || ''), false);
    } catch (e) { setStatus('提交失败: ' + e.message, false); }
    finally { d.remove(); }
  };
}

async function refreshGitStatus() {
  const el = $('#gitStatusLine');
  if (!el) return;
  if (!State.root) { el.textContent = '未打开项目'; return; }
  try {
    const d = await apiGet('/api/git_status');
    if (!d.git) { el.textContent = '非 Git 仓库'; return; }
    el.textContent = t('⎇ {0} · {1} 处改动', d.branch || t('(无分支)'), d.changes || 0);
  } catch (e) {
    el.textContent = 'Git 状态获取失败';
  }
}

async function doGitShowChanges() {
  if (!State.root) { setStatus('请先打开一个项目', false); return; }
  try {
    const data = await apiGet('/api/git/diff');
    if (!data.git) {
      doShowDialog('Git 更改', '当前项目不是 Git 仓库。\n\n使用 git init 初始化仓库后即可查看更改差异。', 'info');
      return;
    }
    renderGitDiff(data);
    refreshGitStatus();
  } catch (e) {
    setStatus('无法获取 Git 差异: ' + e.message, false);
  }
}

function renderGitDiff(data) {
  togglePanel(true);
  switchPanelTab('git');
  const files = data.files || [];
  if (!files.length) {
    $("#gitFileList").innerHTML = `<div class="kv">${esc(t('分支：{0} · 0 处改动', data.branch || t('(无)'))) }</div>`;
    $("#gitDiff").textContent = '';
    return;
  }
  const colorOf = (xy) => ({
    M: '#d7ba7d', A: '#4ec9b0', D: '#f48771', R: '#c586c0',
    C: '#c586c0', U: '#f48771', '??': '#888',
  }[xy] || '#888');
  $("#gitFileList").innerHTML = `<div class="kv">${esc(t('分支：{0} · {1} 个文件改动', data.branch || t('(无)'), files.length))}</div>` + files.map((f, i) => `
    <div class="row git-file" data-idx="${i}">
      <span class="git-status" style="color:${colorOf(f.xy)}">${esc(f.status)}</span>
      <div class="rbody">
        <div class="rtitle">${esc(basename(f.path))}</div>
        <div class="rfile">+${f.additions} -${f.deletions} · ${esc(f.path)}</div>
      </div>
    </div>`).join("");
  const show = (idx) => {
    const f = files[idx];
    $("#gitDiff").textContent = f.diff || '(无内容差异)';
    $$("#gitFileList .git-file").forEach((r) => r.classList.toggle('active', r.dataset.idx === String(idx)));
  };
  $$("#gitFileList .git-file").forEach((r) => r.onclick = () => show(parseInt(r.dataset.idx, 10)));
  show(0);
}

async function doGitPushPull() {
  if (!State.root) { setStatus('请先打开一个项目', false); return; }
  try {
    const r = await apiPost('/api/git_push', {});
    // git push is silent on success when there is nothing new to report, so
    // fall back to a human-readable confirmation instead of a dangling colon.
    if (r.ok) setStatus('已推送：' + ((r.output || '').split('\n')[0].trim() || '远程仓库已是最新'));
    else setStatus('推送失败：' + (r.error || ''), false);
  } catch (e) { setStatus('推送失败: ' + e.message, false); }
}

async function doGitBranch() {
  if (!State.root) { setStatus('请先打开一个项目', false); return; }
  let info;
  try { info = await apiGet('/api/git_branch?action=list'); }
  catch (e) { setStatus('获取分支失败: ' + e.message, false); return; }
  const branches = (info.branches || []);
  const cur = info.current || '';
  const listHtml = branches.length
    ? branches.map((b) => '<div class="git-branch-row" data-br="' + esc(b) + '" style="padding:5px 6px;cursor:pointer;border-radius:4px;' +
        (b === cur ? 'background:#2d4a2d;color:#cfeccf' : '') + '">' +
        (b === cur ? '● ' : '○ ') + esc(b) + (b === cur ? ' <span style="opacity:.7">(当前)</span>' : '') + '</div>').join('')
    : '<div class="kv">暂无分支</div>';
  const dlg = document.getElementById('menuDialog');
  if (dlg) dlg.remove();
  const d = document.createElement('div'); d.id = 'menuDialog'; d.className = 'modal menu-dialog';
  d.innerHTML = '<div class="palette-box" style="max-width:480px;padding:20px">'
    + '<h3 style="margin:0 0 12px;color:#fff;font-weight:400">Git 分支管理</h3>'
    + '<label style="color:#bbb">点击分支切换</label>' + listHtml
    + '<label style="color:#bbb;display:block;margin-top:12px">新建分支</label>'
    + '<div style="display:flex;gap:8px;margin-top:6px">'
    + '<input id="gitNewBranch" placeholder="新分支名" style="flex:1;padding:6px;background:#1e1e1e;color:#fff;border:1px solid #444"/>'
    + '<button class="welcome-btn" id="gitBranchCreate">新建</button></div>'
    + '<div style="margin-top:16px;text-align:right"><button class="welcome-btn" id="gitBranchClose" style="background:#333">关闭</button></div></div>';
  document.body.appendChild(d);
  d.querySelector('#gitBranchClose').onclick = () => d.remove();
  d.onclick = (e) => { if (e.target === d) d.remove(); };
  d.querySelector('#gitBranchCreate').onclick = async () => {
    const name = d.querySelector('#gitNewBranch').value.trim();
    if (!name) { setStatus('分支名不能为空', false); return; }
    try {
      const r = await apiPost('/api/git_branch', { action: 'create', name });
      if (r.ok) { setStatus('已新建分支 ' + name); d.remove(); await doGitBranch(); }
      else setStatus('新建失败：' + (r.error || ''), false);
    } catch (e) { setStatus('新建失败: ' + e.message, false); }
  };
  $$('#menuDialog .git-branch-row').forEach((row) => {
    row.onclick = async () => {
      const name = row.dataset.br;
      try {
        const r = await apiPost('/api/git_branch', { action: 'checkout', name });
        if (r.ok) { setStatus('已切换到分支 ' + name); refreshGitStatus(); d.remove(); }
        else setStatus('切换失败：' + (r.error || ''), false);
      } catch (e) { setStatus('切换失败: ' + e.message, false); }
    };
  });
}

/* ============ Document Formatting ============ */
async function doFormat() {
  if (!_ed) { setStatus('请先打开一个文件', false); return; }
  const model = _ed.getModel();
  if (!model) { setStatus('无活动编辑器', false); return; }
  const text = model.getValue();
  try {
    const r = await apiPost('/api/format', { text });
    if (!r.ok) {
      setStatus('格式化失败: ' + (r.error || '未知错误'), false);
      return;
    }
    const formatted = r.data && r.data.formatted;
    if (formatted == null) { setStatus('格式化未返回内容', false); return; }
    if (r.data.changed) {
      model.setValue(formatted);
      setStatus('已格式化文档');
    } else {
      setStatus('文档已符合格式规范，无需改动');
    }
  } catch (e) {
    setStatus('格式化出错: ' + e.message, false);
  }
}

/* ============ AI Chat (one widget, two surfaces) ============ */
// The activity-bar main view (#view-chat) and the bottom-panel quick view
// (#aiChat) are both rendered by the SAME buildChatWidget and talk to the
// SAME backend route POST /api/chat -- which is contributed by the aichat
// extension through the ExtensionContext port. No duplicated chat DOM, no
// second offline-only code path. This converges the "two UIs, three entries"
// inconsistency flagged in the UX review.
function buildChatWidget(container, opts) {
  // Idempotent: build the markup once, then it is just shown/switched to.
  if (container.dataset.built) return;
  container.innerHTML = `
    <div class="view-header"><span class="codicon codicon-comment-discussion"></span> ${esc(opts.title)}${opts.subtitle ? `<span class="view-sub">${esc(opts.subtitle)}</span>` : ""}</div>
    <div class="chat-messages" id="${opts.messagesId}">
      <div class="chat-msg assistant">${esc(opts.greeting || "你好！我是 SystemVerilogStudio 的 AI 助手。我可以帮你生成代码、解释设计、提供重构建议。")}</div>
    </div>
    <div class="chat-input-row">
      <input id="${opts.inputId}" type="text" placeholder="${esc(opts.placeholder || "输入问题… (Enter 发送)")}" />
      <button id="${opts.sendId}">发送</button>
    </div>`;
  const input = $("#" + opts.inputId);
  const send = () => { const t = input.value.trim(); if (!t) return; input.value = ""; chatSend(opts.messagesId, t); };
  $("#" + opts.sendId).onclick = send;
  input.onkeydown = (e) => { if (e.key === "Enter") send(); };
  container.dataset.built = "1";
}
async function chatSend(messagesId, text) {
  const c = $("#" + messagesId); if (!c) return;
  c.innerHTML += '<div class="chat-msg user">' + esc(text) + '</div>';
  c.scrollTop = c.scrollHeight;
  // optimistic pending bubble while the backend thinks
  const pending = document.createElement("div");
  pending.className = "chat-msg assistant";
  pending.textContent = "思考中…";
  c.appendChild(pending); c.scrollTop = c.scrollHeight;
  try {
    const data = await apiPost("/api/chat", { messages: [{ role: "user", content: text }] });
    pending.remove();
    const who = data.online ? "🤖 AI" : "🤖 AI（离线）";
    c.innerHTML += '<div class="chat-msg assistant"><b>' + who + '</b><br>' + esc(data.text || "") + '</div>';
  } catch (e) {
    pending.remove();
    c.innerHTML += '<div class="chat-msg assistant">' + esc("（离线模式：未连接模型后端。" + e + "）") + '</div>';
  }
  c.scrollTop = c.scrollHeight;
}

/* Activity-bar entry: full-height main-area chat view (lazy-created). */
let _chatPanelRendered = false;
function toggleChatPanel() {
  let cv = $("#view-chat");
  if (!cv) {
    cv = document.createElement("div");
    cv.id = "view-chat"; cv.className = "feature-view chat-panel";
    $("#featureArea").appendChild(cv);
  }
  buildChatWidget(cv, {
    title: "AI 助手",
    subtitle: "",
    greeting: "你好！我是 SystemVerilogStudio 的 AI 助手。我可以帮你生成代码、解释设计、提供重构建议。请描述你的需求。",
    messagesId: "chatMessages", inputId: "chatInput", sendId: "chatSend",
  });
  _chatPanelRendered = true;
  switchView("chat");
  setTimeout(() => { const ci = $("#chatInput"); if (ci) ci.focus(); }, 100);
}

/* Bottom-panel entry: quick Q&A chat docked in the panel. */
async function openAIChat() {
  try {
    togglePanel(true);
    switchPanelTab("ai");
    const box = $("#aiChat");
    buildChatWidget(box, {
      title: "AI 助手",
      subtitle: "（面板快速问答）",
      greeting: "面板快速问答已就绪，输入问题即可。",
      messagesId: "aiChatMessages", inputId: "aiInput", sendId: "aiSend",
    });
  } catch (e) {
    setStatus("无法打开 AI 聊天: " + e.message, false);
  }
}

/* ============ Welcome Page ============ */
function renderWelcome() {
  $('#emptyState').classList.add('show');
  const list = $('#welcomeRecentList'); if(!list) return;
  const recents = loadRecentProjects();
  if(!recents.length) { list.innerHTML = '<div class="kv" style="text-align:center;padding:12px;color:#5a5a5a">' + esc(t('暂无最近项目')) + '</div>'; return; }
  list.innerHTML = recents.slice(0,10).map(r => '<div class="welcome-recent-item" data-root="'+esc(r.root)+'"><span class="codicon codicon-folder"></span><span>'+esc(r.name)+'</span><span class="rec-path">'+esc(r.root)+'</span></div>').join('');
  $$('.welcome-recent-item').forEach(el => { el.onclick = () => { openProject(el.dataset.root).then(showEditor); }; });
}
function loadRecentProjects() { try { return JSON.parse(localStorage.getItem('svStudioRecent')||'[]'); } catch(_){ return []; } }
function addRecentProject(root) {
  if(!root) return;
  const r = loadRecentProjects().filter(x => x.root !== root);
  r.unshift({root, name: basename(root), openedAt: Date.now()});
  if(r.length > 10) r.length = 10;
  localStorage.setItem('svStudioRecent', JSON.stringify(r));
}
function populateRecentSubmenu() {
  const sub = $('#menu-recent-sub'); if(!sub) return;
  const recents = loadRecentProjects();
  sub.innerHTML = '';
  if(!recents.length) { sub.innerHTML = '<div class="menu-item" style="color:#5a5a5a">暂无</div>'; return; }
  recents.forEach(r => {
    const el = document.createElement('div'); el.className = 'menu-item';
    el.innerHTML = '<span>'+esc(r.name)+'</span><span class="shortcut">'+esc(r.root)+'</span>';
    el.onclick = (e) => { e.stopPropagation(); closeAllMenus(); openProject(r.root); };
    sub.appendChild(el);
  });
}

/* ============ Dialogs ============ */
// VS Code-style "File > New File": an untitled scratch buffer in the editor.
let _untitledCount = 0;
async function doNewFile() {
  await initMonaco();
  _untitledCount++;
  const path = 'Untitled-' + _untitledCount;
  const model = monaco.editor.createModel('', 'systemverilog');
  model.onDidChangeContent(() => { State.dirty.add(path); updateTabLabel(path); });
  State.models.set(path, model);
  addTab(path);
  setActiveTab(path);
  showEditor();
}

// Native window caption buttons (min/max/close) — only shown inside the
// frameless pywebview shell; the browser / Edge app window keeps its OS frame.
function setupWindowControls() {
  const box = document.getElementById('winControls');
  if (!box) return;
  const api = (window.pywebview && window.pywebview.api) || null;
  if (!api || typeof api.window_minimize !== 'function') return;
  box.hidden = false;
  const stop = (fn) => (e) => { e.preventDefault(); e.stopPropagation(); fn(); };
  ['#winMin', '#winMax', '#winClose'].forEach(sel => {
    const btn = $(sel);
    // Keep caption-button presses out of the menubar drag region.
    btn.addEventListener('mousedown', (e) => e.stopPropagation());
  });
  $('#winMin').onclick = stop(() => api.window_minimize());
  $('#winMax').onclick = stop(() => api.window_toggle_maximize());
  $('#winClose').onclick = stop(() => api.window_close());
}
if (typeof window !== 'undefined') {
  if (window.pywebview && window.pywebview.api) setupWindowControls();
  else window.addEventListener('pywebviewready', setupWindowControls);
}

// VS Code-style editable Keyboard Shortcuts UI: click a binding, press the new
// key, done. Overrides persist in localStorage and drive both the menus and
// the global dispatcher.
function showKeybindingsEditor() {
  const old = document.getElementById('menuDialog');
  if (old) old.remove();
  const d = document.createElement('div');
  d.id = 'menuDialog';
  d.className = 'modal menu-dialog';

  const render = () => {
    const rows = COMMANDS.filter(c => c.item.shortcut || _kbOverrides[c.id]);
    let h = '<div style="padding:14px 16px 8px"><h2 style="margin:0;color:#fff">' +
      t('键盘快捷方式') + '</h2><p style="margin:6px 0 0;color:#999;font-size:12px">' +
      t('点击快捷键，然后按下新的组合键。更改保存在本机。') + '</p></div>' +
      '<div style="max-height:380px;overflow-y:auto;padding:0 16px"><table style="width:100%;border-collapse:collapse">';
    rows.forEach(c => {
      const binding = getShortcut(c.item) || '—';
      h += '<tr data-kb-row="' + c.id + '">' +
        '<td style="padding:5px 10px;color:#ccc">' + t(c.item.label) + '</td>' +
        '<td style="padding:5px 10px;text-align:right"><span class="kb-bind" data-kb-id="' + c.id + '" ' +
        'style="cursor:pointer;font-family:monospace;color:#9cdcfe;background:#333;padding:2px 8px;border-radius:2px">' +
        binding + '</span></td>' +
        '<td style="padding:5px 4px"><button class="kb-reset" data-kb-id="' + c.id + '" title="' +
        t('重置为默认') + '" style="background:none;border:none;color:#888;cursor:pointer">↺</button></td></tr>';
    });
    h += '</table></div><div style="text-align:center;padding:10px 16px 14px">' +
      '<button id="kbClose" style="padding:6px 24px;background:#0e639c;color:#fff;border:none;border-radius:2px;cursor:pointer">' +
      t('关闭') + '</button></div>';
    d.innerHTML = '<div class="palette-box" style="max-width:620px;padding:0">' + h + '</div>';

    d.querySelectorAll('.kb-bind').forEach(el => {
      el.onclick = (e) => { e.stopPropagation(); recordBinding(el); };
    });
    d.querySelectorAll('.kb-reset').forEach(el => {
      el.onclick = (e) => {
        e.stopPropagation();
        delete _kbOverrides[el.dataset.kbId];
        saveKeybindOverrides(); rebuildKbMap(); renderMenuBar(); render();
      };
    });
    d.querySelector('#kbClose').onclick = () => { cleanup(); d.remove(); };
  };

  const cleanup = () => document.removeEventListener('keydown', _onRecordKey, true);

  const _onRecordKey = (e) => {
    if (!document.querySelector('.kb-bind.kb-recording')) return;
    e.preventDefault(); e.stopPropagation();
    if (e.key === 'Escape') { render(); return; }
    if (['Control', 'Shift', 'Alt', 'Meta'].includes(e.key)) return; // wait for the real key
    const combo = comboFromEvent(e);
    const target = document.querySelector('.kb-bind.kb-recording');
    const id = target && target.dataset.kbId;
    // VS Code behavior: the new binding takes the key away from any other command.
    Object.keys(_kbOverrides).forEach(k => { if (_kbOverrides[k] === combo && k !== id) delete _kbOverrides[k]; });
    const cmd = COMMANDS.find(c => c.id === id);
    if (cmd && cmd.item.shortcut === combo) delete _kbOverrides[id]; // same as default
    else _kbOverrides[id] = combo;
    saveKeybindOverrides(); rebuildKbMap(); renderMenuBar();
    render();
  };

  function recordBinding(cell) {
    document.querySelectorAll('.kb-bind.kb-recording').forEach(el => el.classList.remove('kb-recording'));
    cell.classList.add('kb-recording');
    cell.textContent = t('按下按键…');
  }

  document.addEventListener('keydown', _onRecordKey, true);
  d.onclick = (e) => { if (e.target === d) { cleanup(); d.remove(); } };
  render();
  document.body.appendChild(d);
}

function showShortcutsDialog() {
  const sc = [
    ['Ctrl+O','打开文件'],['Ctrl+K Ctrl+O','打开文件夹'],['Ctrl+S','保存'],
    ['Ctrl+Alt+S','保存全部'],['Ctrl+Z','撤销'],
    ['Ctrl+Shift+Z','重做'],['Ctrl+F','查找'],['Ctrl+H','替换'],
    ['Ctrl+Shift+F','在项目中查找'],['F2','重命名符号'],['Ctrl+P','快速打开'],
    ['Ctrl+Shift+P','命令面板'],['Ctrl+B','切换侧栏'],['Ctrl+J','切换面板'],
    ['Ctrl+Shift+E','文件结构'],['Ctrl+Shift+M','复杂度'],['Ctrl+Shift+G','类图'],
    ['F5','仿真'],['Ctrl+Shift+B','编译'],['Shift+F5','停止'],
    ['Ctrl+Shift+R','Autorun'],['F6','运行回归'],['Shift+F6','停止回归'],
    ['Ctrl+Tab','切换文件'],
  ];
  let h = '<div style="padding:16px;max-height:400px;overflow-y:auto"><h2 style="margin:0 0 12px;color:#fff">快捷键参考</h2><table style="width:100%;border-collapse:collapse">';
  sc.forEach(([k,d]) => { h += '<tr><td style="padding:4px 12px;color:#888;font-family:monospace;text-align:right;white-space:nowrap">'+k+'</td><td style="padding:4px 12px;color:#ccc">'+d+'</td></tr>'; });
  h += '</table></div><div style="text-align:center;padding:8px 16px"><button id="scClose" style="padding:6px 24px;background:#0e639c;color:#fff;border:none;border-radius:4px;cursor:pointer">关闭</button></div>';
  // Reuse the standard #menuDialog shell so this dialog is dismissable the
  // same way as every other modal (backdrop click / Esc / global cleanup).
  const old = document.getElementById('menuDialog');
  if (old) old.remove();
  const d = document.createElement('div');
  d.id = 'menuDialog';
  d.className = 'modal menu-dialog';
  d.innerHTML = '<div class="palette-box" style="max-width:560px;padding:0">' + h + '</div>';
  document.body.appendChild(d);
  d.querySelector('#scClose').onclick = () => d.remove();
  d.onclick = (e) => { if (e.target === d) d.remove(); };
}
async function showAboutDialog() {
  // Was a native alert() -- invisible to screenshots/automation and out of
  // place in the IDE. Now uses the shared in-app modal and the real version
  // reported by the backend instead of a hardcoded string.
  let ver = '0.1.0';
  try { const r = await apiGet('/api/version'); if (r && r.version) ver = r.version; } catch (_) {}
  doShowDialog(
    t('关于 SystemVerilogStudio'),
    'SystemVerilogStudio v' + ver + '\n\n' +
    t('Verilog / SystemVerilog 全栈开发环境\n') +
    t('编辑 · 编译 · 仿真 · 静态检查 · 回归 · 波形 · 重构 · Git\n\n') +
    t('基于 svstudio 引擎，适配器化架构（iverilog / Verilator / Questa）\n') +
    t('输出件可直接交付 BES（后端实现系统）\n\n') +
    t('版权所有 © 2026 Simon · 免费非商用 · 商用需授权'));
}

/* ================= Verdi-style quick toolbar + GUI Debug =================
 * Toolbar below the menu bar gives one-click Compile / Run / Debug / Wave
 * actions plus compile & run option txt editors. The GUI Debug workbench
 * drives /api/debug/* (real VCD + UVM trace data, deterministic stepping)
 * and /api/waveform/source for waveform-double-click -> RTL source linkage.
 * ====================================================================== */
function setDebugControls(on) {
  $$('#verdiToolbar .dbg-only').forEach(b => { b.disabled = !on; });
  // Bottom status-bar quick buttons only appear once Verilog debugging starts.
  const quick = $("#sbQuick");
  if (quick) quick.classList.toggle('hidden', !on);
  const live = !!(on && State.liveMode);
  $$('.dbg-live-only').forEach(b => b.classList.toggle('hidden', !live));
  const info = $("#tbDebugInfo");
  if (info) info.textContent = on ? ('t=' + State.debugTime + (live ? ' · LIVE' : '')) : '';
}

function showOptionsDialog(which) {
  // Compile options and simulation options are edited in separate dialogs
  // (opened from their own menu items / toolbar buttons) — never both at once.
  const isRun = which === 'run';
  const old = document.getElementById('menuDialog');
  if (old) old.remove();
  const d = document.createElement('div');
  d.id = 'menuDialog'; d.className = 'modal menu-dialog';
  const title = t(isRun ? '仿真选项' : '编译选项');
  const val = isRun ? (State.runOptions || '') : (State.compileOptions || '');
  d.innerHTML = '<div class="palette-box" style="max-width:640px;padding:18px">' +
    '<h3 style="margin:0 0 8px;color:#fff;font-weight:400">' + title + '</h3>' +
    '<p style="color:#888;margin:0 0 14px;font-size:12px">' +
    t('每行一个选项；可用 # 注释，支持引号。选项会保存到当前 .svstudio 项目文件中。') + '</p>' +
    '<div style="margin-bottom:12px"><label style="display:block;color:#ccc;margin-bottom:4px;font-size:12px">' +
    title + '</label>' +
    '<textarea id="optValue" spellcheck="false" style="width:100%;height:140px;resize:vertical;' +
    'box-sizing:border-box;padding:8px;background:#1e1e1e;color:#d4d4d4;border:1px solid #007acc;font:12px monospace">' +
    esc(val) + '</textarea></div>' +
    '<div style="text-align:right">' +
    '<button id="optCancel" class="welcome-btn" style="background:#333;margin-right:8px">' + t('取消') + '</button>' +
    '<button id="optSave" class="welcome-btn">' + t('保存到项目文件') + '</button></div></div>';
  document.body.appendChild(d);
  const box = d.querySelector('#optValue');
  box.focus();
  d.querySelector('#optCancel').onclick = () => d.remove();
  d.onclick = (e) => { if (e.target === d) d.remove(); };
  d.querySelector('#optSave').onclick = async () => {
    if (isRun) State.runOptions = box.value.trim();
    else State.compileOptions = box.value.trim();
    const ok = await persistOptionsToProject();
    if (ok) setStatus(t('选项已保存到项目文件'), true);
    d.remove();
  };
}

function wireToolbar() {
  const bind = (id, fn) => { const el = $(id); if (el) el.onclick = fn; };
  bind('#tbCompile', () => doRunCompile());
  bind('#tbSimulate', () => doRunSimulate());
  bind('#tbDebug', () => startDebug());
  bind('#tbWave', () => switchView('waveform', false));
  bind('#tbStop', () => doRunStop());
  bind('#tbCompileOpts', () => showOptionsDialog('compile'));
  bind('#tbRunOpts', () => showOptionsDialog('run'));
  bind('#tbRestart', () => debugStep('restart'));
  bind('#tbBack', () => liveControl('back', { cycles: 1 }));
  bind('#tbStep', () => debugStep('next_event'));
  bind('#tbContinue', () => debugStep('continue'));
  bind('#tbRewind', () => liveRewindToCursor());
  bind('#tbFinish', () => debugStep('finish'));
  // Bottom status-bar quick buttons (visible only in debug mode).
  bind('#sbCompile', () => doRunCompile());
  bind('#sbSimulate', () => doRunSimulate());
  bind('#sbWaveform', () => switchView('waveform', false));
  bind('#sbDbgBack', () => liveControl('back', { cycles: 1 }));
  bind('#sbDbgStep', () => debugStep('next_event'));
  bind('#sbDbgResume', () => liveToggleResume());
  bind('#sbDbgBp', () => addDebugBreakpoint({ kind: 'time', time: State.debugTime }));
  const link = $('#tbSourceLink');
  if (link) link.onclick = () => {
    State.sourceLink = !State.sourceLink;
    link.classList.toggle('active', State.sourceLink);
    setStatus(State.sourceLink ? t('双击波形信号名跳转到 RTL 源码') : 'Get Source: off');
  };
  setDebugControls(false);
}

function wireDebugView() {
  bindDebug('#debugStart', () => startDebug());
  bindDebug('#debugBack', () => liveControl('back', { cycles: 1 }));
  bindDebug('#debugStep', () => debugStep('next_event'));
  bindDebug('#debugContinue', () => debugStep('continue'));
  bindDebug('#debugRewind', () => liveRewindToCursor());
  bindDebug('#debugFinish', () => debugStep('finish'));
  bindDebug('#debugAddBp', () => addDebugBreakpoint());
  bindDebug('#debugAddTimeBp', () => {
    const el = $('#debugBpTime');
    const v = el && el.value !== '' ? Number(el.value) : State.debugTime;
    addDebugBreakpoint({ kind: 'time', time: v });
  });
  bindDebug('#debugClearBps', () => liveClearBreakpoints());
}
function bindDebug(sel, fn) { const el = $(sel); if (el) el.onclick = fn; }

// Waveform double-click (inline frame OR detached popout window) -> RTL source
async function gotoSource(signal, time) {
  if (!State.sourceLink || !signal) return;
  try {
    const r = await apiGet('/api/waveform/source?signal=' + encodeURIComponent(signal));
    if (!r || !r.file) throw new Error(r && r.error ? r.error : 'not found');
    State.debugSignal = signal;
    await openFile(r.file);
    if (_ed && r.line) {
      _ed.revealLineInCenter(r.line);
      _ed.setPosition({ lineNumber: r.line, column: 1 });
      _ed.focus();
    }
    showDebugSource(r.file, r.line, signal);
    if (time != null) syncWaveformCursor(time);
    setStatus(t('已跳转源码：') + r.file + ':' + r.line, true);
  } catch (e) {
    setStatus(t('未找到信号对应的源码：') + signal, false);
  }
}
function syncWaveformCursor(time, opts) {
  const live = !!(opts && opts.live);
  try {
    const fr = $('#waveformFrame');
    if (fr && fr.contentWindow) {
      fr.contentWindow.postMessage({
        type: 'svstudio:cursor', time, live, follow: true
      }, '*');
    }
  } catch (_) {}
}

async function showDebugSource(file, line, signal) {
  const box = $('#debugSource');
  if (!box || !file) return;
  try {
    const data = await apiGet('/api/file?path=' + encodeURIComponent(file));
    const lines = String(data.content || '').split('\n');
    const target = Math.max(1, Math.min(lines.length, Number(line) || 1));
    const from = Math.max(1, target - 12), to = Math.min(lines.length, target + 18);
    let html = '<div style="color:#4ec9b0;margin-bottom:4px">' + esc(file) +
      (signal ? ' · ' + esc(signal) : '') + '</div>';
    for (let i = from; i <= to; i++) {
      html += '<div class="ds-line' + (i === target ? ' hit' : '') +
        '" data-line="' + i + '" data-file="' + esc(file) + '">' +
        '<span class="ds-num">' + i + '</span><span class="ds-code">' +
        esc(lines[i - 1]) + '</span></div>';
    }
    box.innerHTML = html;
    $$('.ds-line', box).forEach(el => {
      el.onclick = () => addDebugBreakpoint({
        kind: 'line', file: el.dataset.file, line: Number(el.dataset.line)
      });
    });
  } catch (_) { box.textContent = '无法读取源码：' + file; }
}

function renderDebugTree() {
  const box = $('#debugTree');
  if (!box) return;
  const d = State.debug;
  const hier = (d && d.summary && d.summary.hierarchy) || [];
  const walk = (nodes, depth) => {
    let html = '';
    (nodes || []).forEach(n => {
      const src = n.file ? (' · ' + esc(n.file) + ':' + n.line) : '';
      html += '<div class="dt-node" data-sig="' + esc(n.path) + '" style="padding-left:' +
        (4 + depth * 12) + 'px"><span class="codicon codicon-symbol-namespace"></span> ' +
        esc(n.name) + (n.module ? ' <span class="dt-mod">(' + esc(n.module) + ')</span>' : '') + src + '</div>';
      (n.signals || []).forEach(sig => {
        html += '<div class="dt-node dt-sig" data-sig="' + esc(sig) + '" style="padding-left:' +
          (16 + (depth + 1) * 12) + 'px"><span class="codicon codicon-symbol-variable"></span> ' +
          esc(sig.split('.').pop()) + '</div>';
      });
      html += walk(n.children, depth + 1);
    });
    return html;
  };
  box.innerHTML = walk(hier, 0) || '<div style="color:#858585">无层次信息</div>';
  $$('.dt-node', box).forEach(el => {
    el.onclick = () => {
      $$('.dt-node', box).forEach(x => x.classList.remove('active'));
      el.classList.add('active');
      gotoSource(el.dataset.sig, State.debugTime);
    };
  });
}

function renderDebugUvm(uvm) {
  const box = $('#debugUvm');
  if (!box) return;
  uvm = uvm || {};
  const rows = [];
  (uvm.phases || []).slice(-12).forEach(p =>
    rows.push('<div class="du-row du-phase">@' + p.time + ' ' + esc(p.text.slice(0, 160)) + '</div>'));
  (uvm.config || []).slice(-8).forEach(c =>
    rows.push('<div class="du-row">@' + c.time + ' ' + esc(c.text.slice(0, 160)) + '</div>'));
  (uvm.messages || []).slice(-30).forEach(m =>
    rows.push('<div class="du-row sev-' + esc(m.severity) + '">@' + m.time + ' ' +
      esc(m.severity) + ' ' + esc((m.component || '') + ' ' + m.text.slice(0, 140)) + '</div>'));
  box.innerHTML = rows.join('') || '<div style="color:#858585">无 UVM 跟踪信息（可检查 +UVM_PHASE_TRACE）</div>';
}

function renderDebugBreakpoints() {
  const box = $('#debugBreakpoints');
  if (!box) return;
  const bps = State.debugBreakpoints;
  box.innerHTML = bps.length
    ? bps.map((b, i) => '<div class="bp-row" data-i="' + i + '">' +
        esc(b.kind) + ': ' + esc(b.time != null ? b.time :
          (b.signal ? b.signal + '==' + b.value : (b.severity || b.phase || b.file + ':' + b.line))) +
        '</div>').join('')
    : '<div style="color:#858585">在工具栏点断点按钮添加时间断点</div>';
  $$('.bp-row', box).forEach(el => {
    el.onclick = async () => {
      State.debugBreakpoints.splice(Number(el.dataset.i), 1);
      try { await apiPost('/api/debug/breakpoints', { breakpoints: State.debugBreakpoints }); } catch (_) {}
      renderDebugBreakpoints();
    };
  });
}

function renderDebugState(st, logText) {
  State.debugTime = st.time;
  const tEl = $('#debugTime'), info = $('#tbDebugInfo');
  if (tEl) tEl.textContent = st.time;
  if (info) info.textContent = 't=' + st.time + ' / ' + st.end_time;
  const sigBox = $('#debugSignals');
  if (sigBox) {
    const entries = Object.entries(st.signals || {}).slice(0, 160);
    sigBox.innerHTML = entries.map(([k, v]) =>
      '<div class="debug-kv" data-sig="' + esc(k) + '"><span class="k">' + esc(k) +
      '</span><span class="v">' + esc(v) + '</span></div>').join('') ||
      '<div style="color:#858585">无信号值</div>';
    $$('.debug-kv', sigBox).forEach(el => {
      el.onclick = () => gotoSource(el.dataset.sig, st.time);
    });
  }
  const con = $('#debugConsole');
  if (con && logText != null) con.textContent = logText.slice(-30000);
  if (st.messages && st.messages.length) {
    renderDebugUvm({ messages: st.messages.slice(-30) });
  }
  syncWaveformCursor(st.time, { live: State.liveMode });
  if (st.hits && st.hits.length) {
    setStatus(t('断点已命中：') + 't=' + st.time, true);
  }
}

async function startDebug() {
  if (!State.root) { setStatus('请先打开一个项目', false); return; }
  const top = await resolveRunTop();
  if (top === null) return;
  // Stop any previous live pause session before starting a new debug build.
  if (State.liveMode) {
    try { await apiPost('/api/pause/stop', {}); } catch (_) {}
    State.liveMode = false; State.livePause = null; State.liveInfo = null;
  }
  setStatus('启动 GUI 调试（UVM 跟踪 + 实时交互）…');
  try {
    const r = await apiPost('/api/debug/start', {
      opts: buildRunOpts(top), ...optionPayload()
    });
    if (!r || !r.ok) {
      setStatus(t('调试启动失败：') + ((r && r.error) || 'unknown'), false);
      return;
    }
    State.debug = r;
    State.debugTime = 0;
    State.debugBreakpoints = [];
    switchView('debug', false);
    const sum = r.summary || {}, uvm = sum.uvm || {};
    const sEl = $('#debugSummary');
    if (sEl) sEl.textContent = (uvm.test ? 'UVM: ' + uvm.test + ' · ' : '') +
      (sum.signal_count || 0) + ' signals · ' + (sum.events || 0) + ' events · ' +
      (uvm.errors || 0) + ' errors';
    renderDebugTree();
    renderDebugUvm(uvm);
    renderDebugBreakpoints();
    renderDebugState(r.state, r.log || '');
    if (r.waveform) openWaveformInline(r.waveform);
    // Attach a real HDL-level live pause/reverse session on the very binary
    // just compiled by /api/debug/start (pause_api=True -> --vpi --public-flat-rw).
    // If the host cannot run fork()-based snapshots, GUI Debug still works in
    // offline VCD/UVM mode with the bottom debug buttons active.
    if (r.artifact) await attachLiveDebug(r.artifact, r.run_args || []);
    setDebugControls(true);
    setStatus(State.liveMode
      ? t('已启动 GUI 调试（实时反向 / 断点 / 变量 / 波形同步）')
      : t('已启动 GUI 调试（UVM 跟踪）'), true);
  } catch (e) {
    setStatus(t('调试启动失败：') + e.message, false);
  }
}

/* ---- Live HDL pause / reverse debug (Verilator fork protocol 2) -------- */
function isLiveDebug() {
  return !!(State.liveMode && State.livePause && State.livePause.alive);
}
function pauseRequest(path, body) {
  return apiPost('/api/pause/' + path, body || {});
}
function liveRunArgs() {
  const tokens = (State.runOptions || '').split(/\s+/)
    .map(s => s.trim()).filter(s => s && !s.startsWith('#'));
  return tokens;
}
async function attachLiveDebug(artifact, runArgs) {
  try {
    const lr = await pauseRequest('start', {
      artifact,
      cwd: State.root,
      start_paused: true,
      reverse: true,
      args: runArgs && runArgs.length ? runArgs : liveRunArgs(),
    });
    if (!lr || !lr.ok) {
      State.liveMode = false;
      setStatus('实时反向调试不可用（使用离线 VCD 调试）：' +
        ((lr && lr.error) || 'unknown'), false);
      return false;
    }
    State.livePause = lr.session || {};
    State.liveInfo = lr.info || {};
    State.liveMode = true;
    State.debugTime = Number((lr.status && lr.status.time) || 0);
    await refreshLiveInspection();
    return true;
  } catch (e) {
    State.liveMode = false;
    setStatus('实时反向调试不可用（使用离线 VCD 调试）：' + e.message, false);
    return false;
  }
}
function renderLiveTree(tree) {
  const box = $('#debugTree');
  if (!box || !tree) return;
  // Protocol 2 TREE returns a flat scope list with `parent`; nest it by name.
  const scopes = tree.scopes || tree.children || [];
  const byName = new Map();
  scopes.forEach(s => byName.set(s.name || s.path, Object.assign({}, s, { children: [] })));
  const roots = [];
  byName.forEach(node => {
    const p = node.parent ? byName.get(node.parent) : null;
    if (p) p.children.push(node);
    else roots.push(node);
  });
  const walk = (nodes, depth) => (nodes || []).map(n => {
    const name = n.name || n.path || '';
    const path = n.path || n.full || name;
    const vars = Number(n.vars || n.signals || 0);
    return '<div class="dt-node" data-scope="' + esc(path) + '" style="padding-left:' +
      (4 + depth * 12) + 'px"><span class="codicon codicon-symbol-' +
      (vars ? 'namespace' : 'struct') + '"></span> ' + esc(name) +
      '<span class="dt-mod">(' + esc(n.type || 'scope') + (vars ? ' · ' + vars + ' var' : '') + ')</span></div>' +
      walk(n.children, depth + 1);
  }).join('');
  box.innerHTML = walk(roots, 0) || '<div style="color:#858585">无层次信息</div>';
  $$('.dt-node', box).forEach(el => {
    el.onclick = () => {
      $$('.dt-node', box).forEach(x => x.classList.remove('active'));
      el.classList.add('active');
      showLiveVars(el.dataset.scope);
    };
  });
}
function renderLiveStack(stack) {
  const box = $('#debugStack');
  if (!box || !stack) return;
  const frames = stack.frames || stack.stack || stack.chain || [];
  let html = '';
  if (stack.bp) html += '<div class="dt-node" style="color:#f48771">● BP ' + esc(stack.bp) + '</div>';
  html += frames.map((f, i) =>
    '<div class="dt-node" style="padding-left:' + (4 + i * 10) + 'px">' +
    '<span class="codicon codicon-symbol-event"></span> #' + i + ' ' +
    esc(typeof f === 'string' ? f : (f.scope || f.name || f.instance || JSON.stringify(f))) +
    (f && f.vars ? ' <span class="dt-mod">(' + esc(f.vars) + ' var)</span>' : '') +
    '</div>').join('');
  if (stack.checkpoints != null) {
    html += '<div class="dt-node" style="color:#858585">checkpoints=' +
      esc(stack.checkpoints) + ' · snapshot_depth=' + esc(stack.depth) + '</div>';
  }
  box.innerHTML = html || '<div style="color:#858585">无堆栈信息</div>';
}
function renderLiveVars(data) {
  const box = $('#debugSignals');
  if (!box || !data) return;
  const vars = data.vars || [];
  box.innerHTML = vars.map(v =>
    '<div class="debug-kv" data-sig="' + esc(v.name || '') + '"><span class="k">' +
    esc(v.name || '') + '</span><span class="v">' +
    esc(v.value != null ? v.value : (v.bits || '')) + '</span></div>'
  ).join('') || '<div style="color:#858585">无变量值</div>';
}
function renderLiveBps(data) {
  const box = $('#debugBreakpoints');
  if (!box || !data) return;
  const bps = data.breakpoints || [];
  State.debugBreakpoints = bps;
  box.innerHTML = bps.map((b, i) =>
    '<div class="bp-row" data-id="' + esc(b.id != null ? b.id : i) + '">' +
    esc(b.kind || 'time') + ': ' + esc(b.name || 'time') +
    (b.value ? '==' + esc(b.value) : '') +
    (b.time != null ? ' @ t=' + esc(b.time) : '') + '</div>'
  ).join('') || '<div style="color:#858585">在工具栏点断点按钮添加时间/信号断点</div>';
  $$('.bp-row', box).forEach(el => {
    el.onclick = async () => {
      try { await pauseRequest('breakpoints', { op: 'del', id: Number(el.dataset.id) });
        await refreshLiveInspection(); } catch (_) {}
    };
  });
}
async function showLiveVars(scope) {
  if (!isLiveDebug() || !scope) return;
  try {
    const r = await pauseRequest('inspect', { what: 'vars', scope });
    if (r && r.ok) renderLiveVars(r);
  } catch (_) {}
}
async function refreshLiveInspection() {
  if (!isLiveDebug()) return;
  const results = await Promise.allSettled([
    pauseRequest('inspect', { what: 'tree' }),
    pauseRequest('inspect', { what: 'stack' }),
    pauseRequest('breakpoints', { op: 'list' }),
  ]);
  const tree = results[0].status === 'fulfilled' ? results[0].value : null;
  const stack = results[1].status === 'fulfilled' ? results[1].value : null;
  const bps = results[2].status === 'fulfilled' ? results[2].value : null;
  if (tree && tree.ok) {
    renderLiveTree(tree);
    const first = (tree.scopes || [])[0];
    if (first) await showLiveVars(first.path || first.name);
  }
  if (stack && stack.ok) renderLiveStack(stack);
  if (bps && bps.ok) renderLiveBps(bps);
  renderDebugState({ time: State.debugTime, signals: {} }, null);
}
function renderLiveState() {
  const tEl = $('#debugTime'), info = $('#tbDebugInfo');
  if (tEl) tEl.textContent = State.debugTime;
  if (info) info.textContent = 't=' + State.debugTime + ' · LIVE';
  syncWaveformCursor(State.debugTime, { live: true });
  refreshLiveInspection();
}
async function liveControl(cmd, body) {
  if (!isLiveDebug()) { setStatus('无实时调试会话', false); return false; }
  try {
    const r = await pauseRequest('control',
      Object.assign({ cmd, wait: true, timeout: 60 }, body || {}));
    if (!r || !r.ok) {
      setStatus('实时调试失败：' + ((r && r.error) || 'unknown'), false);
      return false;
    }
    if (r.time != null) State.debugTime = Number(r.time);
    if (r.bp) setStatus('断点已命中：' + r.bp, true);
    renderLiveState();
    return true;
  } catch (e) { setStatus('实时调试失败：' + e.message, false); return false; }
}
async function liveRewindToCursor() {
  if (!isLiveDebug()) { setStatus('无实时调试会话', false); return; }
  const target = State.waveCursor;
  if (target == null || target >= State.debugTime) {
    setStatus('请先在波形上点选一个过去的时刻（A 光标），再执行 Rewind', false);
    return;
  }
  await liveControl('rewind', { ticks: target });
}
async function liveToggleResume() {
  if (!isLiveDebug()) { setStatus('无实时调试会话', false); return; }
  try {
    const st = await pauseRequest('control', { cmd: 'status' });
    if (st && st.state === 'paused') {
      const r = await pauseRequest('control', { cmd: 'resume', wait: false });
      if (!r || !r.ok) throw new Error((r && r.error) || 'resume failed');
      setStatus('实时仿真运行中（命中断点将自动暂停）', true);
    } else {
      const r = await pauseRequest('control', { cmd: 'pause' });
      if (!r || !r.ok) throw new Error((r && r.error) || 'pause failed');
      State.debugTime = Number(r.time != null ? r.time : State.debugTime);
      renderLiveState();
      setStatus('实时仿真已暂停 t=' + State.debugTime, true);
    }
  } catch (e) { setStatus('实时控制失败：' + e.message, false); }
}
async function liveClearBreakpoints() {
  if (!isLiveDebug()) return;
  try {
    await pauseRequest('breakpoints', { op: 'clear' });
    await refreshLiveInspection();
    setStatus('已清除所有实时断点', true);
  } catch (e) { setStatus('清除断点失败：' + e.message, false); }
}

async function debugStep(action, target) {
  if (!State.debug) { await startDebug(); return; }
  if (isLiveDebug()) {
    if (action === 'next_event') { await liveControl('step', { cycles: 1 }); return; }
    if (action === 'restart') { await liveControl('rewind', { ticks: 0 }); return; }
    if (action === 'run_to' && target != null) {
      await liveControl('run_to', { ticks: target }); return;
    }
    // continue / finish: run freely until the next breakpoint or $finish.
    const r = await pauseRequest('control', { cmd: 'resume', wait: false });
    if (!r || !r.ok) { setStatus('继续运行失败', false); return; }
    setStatus('运行中…（命中断点后自动暂停并同步波形）');
    const deadline = Date.now() + 15000;
    while (Date.now() < deadline) {
      await new Promise(resolve => setTimeout(resolve, 150));
      try {
        const st = await pauseRequest('control', { cmd: 'status' });
        if (st && st.state === 'paused') {
          State.debugTime = Number(st.time != null ? st.time : State.debugTime);
          renderLiveState();
          setStatus('已在 t=' + State.debugTime + ' 暂停', true);
          return;
        }
        if (st && st.ended) break;
      } catch (_) { break; }
    }
    setStatus('实时仿真结束或未在 15s 内命中断点', false);
    return;
  }
  try {
    const q = '?action=' + encodeURIComponent(action) +
      '&time=' + encodeURIComponent(State.debugTime) +
      (target != null ? '&target=' + encodeURIComponent(target) : '');
    const st = await apiGet('/api/debug/state' + q);
    renderDebugState(st, null);
  } catch (e) { setStatus('单步失败：' + e.message, false); }
}

async function addDebugBreakpoint(bp) {
  if (!State.debug) { setStatus('请先启动 GUI 调试', false); return; }
  bp = bp || { kind: 'time', time: State.debugTime };
  if (isLiveDebug()) {
    try {
      if (bp.kind === 'time' || bp.kind == null) {
        await pauseRequest('breakpoints', { op: 'set_time', ticks: bp.time });
      } else if (bp.kind === 'signal') {
        await pauseRequest('breakpoints', {
          op: 'set_signal', signal: bp.signal,
          value: bp.value, bp_op: bp.value != null ? 'eq' : 'changed'
        });
      } else {
        setStatus('实时模式仅支持时间/信号断点（severity/phase 请用 UVM 离线调试）', false);
        return;
      }
      await refreshLiveInspection();
      setStatus('已设置实时断点', true);
    } catch (e) { setStatus('断点设置失败：' + e.message, false); }
    return;
  }
  if (!State.debugBreakpoints.some(b => JSON.stringify(b) === JSON.stringify(bp))) {
    State.debugBreakpoints.push(bp);
  }
  try {
    await apiPost('/api/debug/breakpoints', { breakpoints: State.debugBreakpoints });
    renderDebugBreakpoints();
    setStatus('已添加断点 t=' + (bp.time != null ? bp.time : bp.line), true);
  } catch (e) { setStatus('断点保存失败：' + e.message, false); }
}

// Waveform iframe -> main IDE: double-click on a signal name.
window.addEventListener('message', function (e) {
  const d = e.data;
  if (!d || typeof d !== 'object') return;
  if (d.type === 'svstudio:goto-source') gotoSource(d.signal, d.time);
  else if (d.type === 'svstudio:cursor-moved') State.waveCursor = d.time;
  else if (d.type === 'svstudio:debug-cursor') debugStep('run_to', d.time);
});

wireToolbar();
wireDebugView();
