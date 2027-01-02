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
 * i18n.js — lightweight, dependency-free localisation for the Studio UI.
 *
 *  - Default UI language: English (en).  Supported: en, de, zh.
 *  - Static markup uses data-i18n* keys (UI table, [en, de, zh]).
 *  - Dynamic JS-generated text (Chinese source) is translated in the DOM by a
 *    MutationObserver using the PHRASES table; templates with placeholders
 *    call t("中文模板 {0}", value).
 *  - User content (editor, logs, simulation output) is never translated.
 *  - Language preference: server setting (/api/settings.language) with a
 *    localStorage mirror for first paint.
 * ==========================================================================*/
(function (global) {
  "use strict";

  const SUPPORTED = ["en", "de", "zh"];
  const DEFAULT_LANG = "en";
  const LANG_LABELS = { en: "English", de: "Deutsch", zh: "中文" };

  // ---- static markup strings: key -> [en, de, zh] ------------------------
  const UI = {
    "menu.project": ["File", "Datei", "文件"],
    "menu.code": ["Edit", "Bearbeiten", "编辑"],
    "menu.understand": ["Understand", "Verstehen", "理解"],
    "menu.verify": ["Verify", "Verifizieren", "验证"],
    "menu.debug": ["Debug", "Debug", "调试"],
    "menu.collaborate": ["Collaborate", "Zusammenarbeit", "协作"],
    "menu.ui": ["View", "Ansicht", "界面"],
    "menu.help": ["Help", "Hilfe", "帮助"],

    "tb.aria": ["Quick Actions", "Schnellaktionen", "快捷工具栏"],
    "tb.compile": ["Compile", "Kompilieren", "编译"],
    "tb.simulate": ["Run", "Ausführen", "运行"],
    "tb.debug": ["Debug", "Debuggen", "调试"],
    "tb.wave": ["Wave", "Welle", "波形"],
    "tb.stop": ["Stop", "Stopp", "停止"],
    "tb.compileOpts": ["Compile Options", "Kompilieroptionen", "编译选项"],
    "tb.runOpts": ["Run Options", "Laufoptionen", "运行选项"],
    "tb.restart": ["Restart Debug", "Debug neu starten", "重启调试"],
    "tb.step": ["Step", "Schritt", "单步"],
    "tb.continue": ["Continue", "Weiter", "继续"],
    "tb.finish": ["Finish", "Beenden", "完成"],
    "tb.sourceLink": ["Get Source", "Quellcode", "跳转源码"],
    "debug.title": ["GUI Debug (Verdi-style / UVM)", "GUI-Debug (Verdi-Stil / UVM)", "GUI 调试 (Verdi 风格 / UVM)"],
    "debug.start": ["Start Debug", "Debug starten", "启动调试"],
    "debug.addBp": ["Breakpoint", "Haltepunkt", "断点"],
    "debug.hierarchy": ["Hierarchy / UVM", "Hierarchie / UVM", "层次 / UVM"],
    "debug.source": ["RTL Source", "RTL-Quellcode", "RTL 源码"],
    "debug.empty": ["Start debug or double-click a waveform signal to jump to RTL source.", "Debug starten oder Wellensignal doppelklicken, um zum RTL-Quellcode zu springen.", "启动调试或双击波形信号跳转到 Verilog 源码。"],
    "debug.signals": ["Signals @ Cursor", "Signale @ Cursor", "当前时刻信号值"],
    "debug.uvm": ["UVM Debug", "UVM-Debug", "UVM 调试"],
    "debug.breakpoints": ["Breakpoints", "Haltepunkte", "断点"],
    "debug.console": ["Debug Console", "Debug-Konsole", "调试控制台"],
    "cmdCenter.title": ["Command Center — search files and commands (Ctrl+Shift+P)",
      "Befehlszentrale — Dateien und Befehle suchen (Ctrl+Shift+P)",
      "命令中心 — 搜索文件与命令 (Ctrl+Shift+P)"],
    "cmdCenter.aria": ["Command Center", "Befehlszentrale", "命令中心"],

    "win.minimize": ["Minimize", "Minimieren", "最小化"],
    "win.maximize": ["Maximize / Restore", "Maximieren / Wiederherstellen", "最大化 / 还原"],
    "win.close": ["Close", "Schließen", "关闭"],

    "act.explorer": ["Explorer / file structure (Ctrl+Shift+E)", "Explorer / Dateistruktur (Ctrl+Shift+E)", "项目 / 文件结构 (Ctrl+Shift+E)"],
    "act.metrics": ["Module view / complexity metrics (Ctrl+Shift+M)", "Modulansicht / Komplexitätsmetriken (Ctrl+Shift+M)", "模块视图 / 复杂度度量 (Ctrl+Shift+M)"],
    "act.recommend": ["Refactoring recommendations", "Refactoring-Empfehlungen", "智能重构推荐"],
    "act.graph": ["Design graph (Ctrl+Shift+G)", "Entwurfsgraph (Ctrl+Shift+G)", "设计类图 (Ctrl+Shift+G)"],
    "act.search": ["Find in project (Ctrl+Shift+F)", "Im Projekt suchen (Ctrl+Shift+F)", "在项目中查找 (Ctrl+Shift+F)"],
    "act.waveform": ["Simulation wave & log (Verdi-style -ssf)", "Simulationswellen & Protokoll (Verdi-Stil -ssf)", "仿真波形与日志 (类似 Verdi -ssf 打开波形库)"],
    "act.debug": ["GUI Debug (Verdi-style, UVM)", "GUI-Debug (Verdi-Stil, UVM)", "GUI 调试 (Verdi 风格 / UVM)"],
    "act.coverage": ["Verification coverage report", "Abdeckungsbericht der Verifikation", "验证覆盖率报告"],
    "act.chat": ["AI Assistant (Ctrl+Shift+C)", "KI-Assistent (Ctrl+Shift+C)", "AI 助手 (Ctrl+Shift+C)"],
    "act.gear": ["Manage / appearance settings", "Verwalten / Erscheinungsbild", "管理 / 外观设置"],

    "sidebar.title": ["Explorer", "Explorer", "资源管理器"],
    "sidebar.emptyRoot": ["No project open", "Kein Projekt geöffnet", "未打开项目"],
    "sidebar.openEditors": ["Open Editors", "Geöffnete Editoren", "打开的编辑器"],
    "sidebar.noOpenFiles": ["No open files", "Keine geöffneten Dateien", "暂无打开的文件"],

    "sidebar.projectFiles": ["Project Files", "Projektdateien", "项目文件"],
    "sidebar.filter": ["Filter files…", "Dateien filtern…", "筛选文件名…"],
    "sidebar.outline": ["Outline", "Gliederung", "大纲"],
    "sidebar.outlineEmpty": ["Symbol outline appears after opening a file", "Symbolgliederung erscheint nach dem Öffnen einer Datei", "打开文件后显示符号大纲"],
    "sidebar.resize": ["Drag to resize", "Zum Größenändern ziehen", "拖动调整宽度"],

    "editor.pane": ["Editor", "Editor", "编辑器"],
    "welcome.subtitle": ["Full-stack Verilog / SystemVerilog development environment", "Vollständige Verilog-/SystemVerilog-Entwicklungsumgebung", "Verilog / SystemVerilog 全栈开发环境"],
    "welcome.hint": ["Use <b>File → Open Folder</b> or <b>Ctrl+K O</b> to get started",
      "Mit <b>Datei → Ordner öffnen</b> oder <b>Ctrl+K O</b> starten",
      "使用 <b>文件 → 打开文件夹</b> 或 <b>Ctrl+K O</b> 开始"],
    "welcome.recent": ["Recent Projects", "Zuletzt verwendete Projekte", "最近项目"],
    "welcome.shortcuts": ["Shortcuts", "Tastenkürzel", "快捷键"],
    "welcome.shortcutsList": ["F2 Rename · Ctrl+P Quick Open · Ctrl+S Save · Ctrl+Shift+P Command Palette · F5 Simulate",
      "F2 Umbenennen · Ctrl+P Schnell öffnen · Ctrl+S Speichern · Ctrl+Shift+P Befehlspalette · F5 Simulieren",
      "F2 重命名 · Ctrl+P 快速打开 · Ctrl+S 保存 · Ctrl+Shift+P 命令面板 · F5 仿真"],
    "welcome.openFolder": ["Open Folder", "Ordner öffnen", "打开文件夹"],
    "welcome.compile": ["Compile", "Kompilieren", "编译"],
    "welcome.simulate": ["Simulate", "Simulieren", "仿真"],
    "welcome.waveform": ["Waveform & Log", "Wellenform & Log", "波形与日志"],

    "metrics.title": ["Complexity Metrics", "Komplexitätsmetriken", "复杂度度量"],
    "recommend.title": ["Refactoring Recommendations", "Refactoring-Empfehlungen", "智能重构推荐"],
    "graph.title": ["Design Graph", "Entwurfsgraph", "设计类图"],
    "graph.layered": ["Layered layout", "Ebenen-Layout", "分层"],
    "graph.layered.title": ["Layered layout: on/off (vertical layers by level)", "Ebenen-Layout: ein/aus (vertikale Ebenen nach Level)", "分层布局：开/关（按 level 竖向分层）"],
    "graph.fold": ["Fold by file", "Nach Datei falten", "折叠"],
    "graph.fold.title": ["Fold by file: collapse modules/packages/classes of one file into a node", "Nach Datei falten: Module/Pakete/Klassen einer Datei zu einem Knoten zusammenfassen", "按文件折叠：将同一文件的模块/包/类收拢为一个节点"],
    "graph.snapBefore": ["Snapshot (before)", "Schnappschuss (vorher)", "快照(前)"],
    "graph.snapBefore.title": ["Snapshot before refactoring", "Schnappschuss vor dem Refactoring", "快照(重构前)"],
    "graph.compare": ["Compare (after)", "Vergleichen (nachher)", "对比(后)"],
    "graph.compare.title": ["Compare after refactoring", "Nach dem Refactoring vergleichen", "对比(重构后)"],
    "search.title": ["Find in Project", "Im Projekt suchen", "在项目中查找"],
    "search.placeholder": ["Search text…", "Suchtext…", "输入查找内容…"],
    "search.ext": ["*.sv,*.svh", "*.sv,*.svh", "*.sv,*.svh"],
    "search.btn": ["Find", "Suchen", "查找"],
    "search.replaceTitle": ["Replace all matches", "Alle Treffer ersetzen", "将全部匹配项替换"],
    "search.replacePlaceholder": ["Replace with…", "Ersetzen durch…", "替换为…"],
    "search.case": ["Match case", "Groß-/Kleinschreibung", "区分大小写"],
    "wave.title": ["Simulation Waveform & Log", "Simulationswellenform & Protokoll", "仿真波形与日志"],
    "coverage.title": ["Coverage", "Abdeckung", "覆盖率"],
    "coverage.refresh": ["Refresh", "Aktualisieren", "刷新"],
    "coverage.refreshTitle": ["Refresh coverage report", "Abdeckungsbericht aktualisieren", "刷新覆盖率报告"],
    "coverage.loading": ["Loading coverage…", "Abdeckung wird geladen…", "加载覆盖率中…"],
    "coverage.empty": ["No coverage data yet. Run a simulation/regression, or provide logs / coverage.dat / regression_results.json in the project.", "Noch keine Abdeckungsdaten. Starten Sie eine Simulation/Regression oder stellen Sie Protokolle / coverage.dat / regression_results.json im Projekt bereit.", "暂无覆盖率数据：请先运行仿真/回归，或在项目中生成日志、coverage.dat 或 regression_results.json。"],
    "coverage.archived": ["Archived coverage report", "Archivierter Abdeckungsbericht", "归档覆盖率报告"],
    "coverage.simLogs": ["Simulation log coverage", "Abdeckung der Simulationsprotokolle", "仿真日志覆盖率"],
    "coverage.simLogsCount": ["Simulation logs", "Simulationsprotokolle", "仿真日志"],
    "coverage.codeCount": ["Code coverage files", "Codeabdeckungsdateien", "代码覆盖率文件"],
    "coverage.waveform": ["Waveform activity", "Wellenform-Aktivität", "波形翻转活动"],
    "coverage.code": ["Verilator code coverage", "Verilator-Codeabdeckung", "Verilator 代码覆盖率"],
    "coverage.signalsToggled": ["Signals toggled", "Umgeschaltete Signale", "翻转信号"],
    "coverage.points": ["Coverage points", "Abdeckungspunkte", "覆盖点"],
    "wave.select": ["Select a waveform library (.vcd)", "Wellenbibliothek auswählen (.vcd)", "选择要打开的波形库 (.vcd)"],
    "wave.open": ["Open Waveform", "Wellenform öffnen", "打开波形"],
    "wave.open.title": ["Open selected waveform (Verdi-style -ssf)", "Ausgewählte Wellenform öffnen (Verdi-Stil -ssf)", "打开选中波形 (类似 Verdi -ssf)"],
    "wave.auto": ["Auto-load latest waveform", "Neueste Wellenform automatisch laden", "自动加载最近波形"],
    "wave.none": ["No waveform selected", "Keine Wellenform ausgewählt", "未选择波形"],
    "wave.pane": ["Simulation Waveform", "Simulationswellenform", "仿真波形"],
    "log.pane": ["Simulation Log", "Simulationsprotokoll", "仿真日志"],
    "log.compile": ["Compile Log", "Kompilierprotokoll", "编译日志"],
    "log.select": ["Select a simulation log (.log)", "Simulationsprotokoll auswählen (.log)", "选择仿真日志 (.log)"],
    "log.empty": ["No log loaded yet", "Noch kein Protokoll geladen", "尚未加载日志"],

    "panel.resize": ["Drag to resize height", "Zum Größenändern ziehen", "拖动调整高度"],
    "panel.title": ["Bottom Panel", "Unteres Panel", "底部面板"],
    "panel.problems": ["Problems", "Probleme", "问题"],
    "panel.history": ["History", "Verlauf", "历史"],
    "panel.debug": ["Debug", "Debug", "Debug"],
    "panel.lint": ["Lint", "Lint", "Lint"],
    "panel.wave": ["Waveform", "Wellenform", "波形"],
    "panel.compileLog": ["Compile Log", "Kompilierprotokoll", "编译日志"],
    "panel.simLog": ["Sim Log", "Simulationsprotokoll", "仿真日志"],
    "panel.git": ["Git", "Git", "Git"],
    "panel.ai": ["AI", "KI", "AI"],
    "panel.close": ["Close panel", "Panel schließen", "关闭面板"],
    "problems.diag": ["Diagnostics (live)", "Diagnose (live)", "诊断 (实时)"],
    "problems.diagEmpty": ["Syntax/type diagnostics appear here after opening or saving a file (and are underlined in the editor).",
      "Syntax-/Typdiagnosen erscheinen hier nach dem Öffnen oder Speichern einer Datei (und werden im Editor markiert).",
      "打开或保存文件后，语法/类型诊断将显示在此（并标注在编辑器内）"],
    "debug.consoleEmpty": ["Debug Console — run a simulation to see signals and waveform output here",
      "Debug-Konsole — starten Sie eine Simulation, um hier Signale und Wellenformausgaben zu sehen",
      "调试控制台 — 运行仿真后在此查看信号和波形输出"],
    "lint.empty": ["Run Lint (Verify menu → Lint) to see static analysis results here",
      "Führen Sie Lint aus (Menü Verifizieren → Lint), um statische Analyseergebnisse hier zu sehen",
      "运行 Lint（Run 菜单 → 静态检查）后在此查看静态检查结果"],
    "git.loading": ["Loading Git repository status…", "Git-Repository-Status wird geladen…", "Git 仓库状态加载中…"],
    "ai.panelEmpty": ["AI assistant panel is contributed by an extension (ExtensionContext, not hardcoded). Click AI → Open AI Chat to load.",
      "Das KI-Assistenten-Panel wird von einer Erweiterung bereitgestellt (ExtensionContext, nicht fest verdrahtet). Klicken Sie auf KI → KI-Chat öffnen.",
      "AI 助手面板由扩展贡献（ExtensionContext 接入，非硬编码）。点击菜单 AI → 打开 AI 聊天 加载。"],

    "status.mainBranch": ["main", "main", "主分支"],
    "status.noFile": ["No file", "Keine Datei", "无文件"],
    "status.lineCol": ["Ln 1, Col 1", "Z. 1, Sp. 1", "行 1, 列 1"],
    "status.ccTitle": ["Cyclomatic complexity of current scope", "Zyklomatische Komplexität des aktuellen Bereichs", "当前作用域圈复杂度"],
    "status.problemsTitle": ["Problem count", "Anzahl der Probleme", "问题数"],
    "status.language": ["Language", "Sprache", "语言"],

    "palette.placeholder": ["Type a file name or command… (Ctrl+P files / Ctrl+Shift+P commands)",
      "Dateinamen oder Befehl eingeben… (Ctrl+P Dateien / Ctrl+Shift+P Befehle)",
      "键入文件名或命令… (Ctrl+P 文件 / Ctrl+Shift+P 命令)"],
    "refactor.previewTitle": ["Refactor Preview · Cross-file Rename", "Refactoring-Vorschau · Dateiübergreifendes Umbenennen", "重构预览 · 跨文件重命名"],
    "refactor.previewClose": ["Close", "Schließen", "关闭"],
    "refactor.previewNote": ["Applied in one batch and recorded in undo history", "In einem Stapel angewendet und im Rückgängig-Verlauf gespeichert", "确认后批量落盘，并写入撤销历史"],
    "refactor.cancel": ["Cancel", "Abbrechen", "取消"],
    "refactor.apply": ["Apply (A)", "Anwenden (A)", "应用 (A)"],
  };

  // ---- dynamic phrases: Chinese source -> [en, de] ------------------------
  const PHRASES = {
    "未知命令：": ["Unknown command: ", "Unbekannter Befehl: "],
    "中文": ["中文", "中文"],
    "打开文件": ["Open File", "Datei öffnen"],
    "打开文件夹": ["Open Folder", "Ordner öffnen"],
    "新建文件": ["New File", "Neue Datei"],
    "键盘快捷方式": ["Keyboard Shortcuts", "Tastenkombinationen"],
    "重置为默认": ["Reset to default", "Auf Standard zur\u00fccksetzen"],
    "按下按键\u2026": ["Press desired key combination\u2026", "Gew\u00fcnschte Tastenkombination dr\u00fccken\u2026"],
    "等待第二个按键\u2026": ["waiting for second key of chord\u2026", "warte auf zweiten Teil der Kombination\u2026"],
    "点击快捷键，然后按下新的组合键。更改保存在本机。": ["Click a keybinding, then press the new combination. Changes are stored locally.", "Klicken Sie auf eine Tastenkombination und dr\u00fccken Sie die neue Kombination. \u00c4nderungen werden lokal gespeichert."],
    "打开项目": ["Open Project", "Projekt öffnen"],
    "最近": ["Recent", "Zuletzt"],
    "保存": ["Save", "Speichern"],
    "保存全部": ["Save All", "Alle speichern"],
    "另存项目为": ["Save Project As", "Projekt speichern unter"],
    "关闭文件夹": ["Close Folder", "Ordner schließen"],
    "关闭项目": ["Close Project", "Projekt schließen"],
    "退出": ["Exit", "Beenden"],
    "撤销": ["Undo", "Rückgängig"],
    "重做": ["Redo", "Wiederholen"],
    "剪切": ["Cut", "Ausschneiden"],
    "复制": ["Copy", "Kopieren"],
    "粘贴": ["Paste", "Einfügen"],
    "查找": ["Find", "Suchen"],
    "替换": ["Replace", "Ersetzen"],
    "格式化文档": ["Format Document", "Dokument formatieren"],
    "Vim 模式": ["Vim Mode", "Vim-Modus"],
    "文件结构": ["File Structure", "Dateistruktur"],
    "模块视图": ["Module View", "Modulansicht"],
    "设计类图": ["Design Graph", "Entwurfsgraph"],
    "在项目中查找": ["Find in Project", "Im Projekt suchen"],
    "智能重构": ["Smart Refactoring", "Intelligentes Refactoring"],
    "重构历史": ["Refactoring History", "Refactoring-Verlauf"],
    "提取模块…": ["Extract Module…", "Modul extrahieren…"],
    "提取端口…": ["Extract Port…", "Port extrahieren…"],
    "编译 (Compile)": ["Compile", "Kompilieren"],
    "仿真 (Simulate)": ["Simulate", "Simulieren"],
    "运行 (Run)": ["Run", "Ausführen"],
    "停止": ["Stop", "Stopp"],
    "静态检查 (Lint)": ["Lint", "Lint (statische Prüfung)"],
    "详细编译日志 (Verbose)": ["Verbose Build Log", "Ausführliches Build-Protokoll"],
    "仿真配置...": ["Simulation Settings…", "Simulationseinstellungen…"],
    "仿真器选择": ["Simulator", "Simulator auswählen"],
    "Filelist": ["Filelist", "Dateiliste"],
    "仿真参数": ["Simulation Parameters", "Simulationsparameter"],
    "保存配置": ["Save Configuration", "Konfiguration speichern"],
    "运行回归": ["Run Regression", "Regression starten"],
    "停止回归": ["Stop Regression", "Regression stoppen"],
    "回归方式": ["Regression Mode", "Regressionsmodus"],
    "本机 (Local)": ["Local", "Lokal"],
    "集群 (Cluster)": ["Cluster", "Cluster"],
    "回归配置...": ["Regression Settings…", "Regressionseinstellungen…"],
    "回归列表": ["Regression List", "Regressionsliste"],
    "超时设置": ["Timeout", "Zeitlimit"],
    "并发数": ["Concurrency", "Parallelität"],
    "查看报告": ["View Report", "Bericht anzeigen"],
    "覆盖率报告": ["Coverage Report", "Abdeckungsbericht"],
    "设置门禁": ["Set Pass Gate", "Bestehensgrenze festlegen"],
    "波形调试": ["Waveform Debug", "Wellenform-Debug"],
    "查看更改 (Diff)": ["View Changes (Diff)", "Änderungen anzeigen (Diff)"],
    "提交": ["Commit", "Commit"],
    "推送/拉取": ["Push / Pull", "Push / Pull"],
    "分支管理": ["Branches", "Branches verwalten"],
    "同步云端": ["Sync Cloud", "Cloud synchronisieren"],
    "打开 AI 聊天": ["Open AI Chat", "KI-Chat öffnen"],
    "资源管理器": ["Explorer", "Explorer"],
    "底部面板": ["Bottom Panel", "Unteres Panel"],
    "命令面板": ["Command Palette", "Befehlspalette"],
    "快捷键参考": ["Keyboard Shortcuts", "Tastenkürzel"],
    "使用说明": ["Documentation", "Dokumentation"],
    "外观设置…": ["Preferences…", "Einstellungen…"],
    "语言": ["Language", "Sprache"],
    "关于 SystemVerilogStudio": ["About SystemVerilogStudio", "Über SystemVerilogStudio"],
    "报告问题": ["Report Issue", "Problem melden"],
    "检查更新": ["Check for Updates", "Nach Updates suchen"],

    "请输入项目根目录的绝对路径：": ["Enter the absolute path of the project root:", "Absoluten Pfad des Projektstamms eingeben:"],
    "打开失败：": ["Open failed: ", "Öffnen fehlgeschlagen: "],
    "请先打开文件再开启 Vim 模式": ["Open a file before enabling Vim mode", "Öffnen Sie zuerst eine Datei, bevor Sie den Vim-Modus aktivieren"],
    "已退出 Vim 模式": ["Vim mode disabled", "Vim-Modus deaktiviert"],
    "Vim 模式加载失败": ["Failed to load Vim mode", "Vim-Modus konnte nicht geladen werden"],
    "已进入 Vim 模式 (Esc 返回普通模式)": ["Vim mode enabled (Esc returns to normal mode)", "Vim-Modus aktiviert (Esc kehrt in den Normalmodus zurück)"],
    "后台分析中…（复杂度度量 + 智能重构）": ["Analyzing in background… (complexity metrics + recommendations)", "Analyse im Hintergrund… (Komplexitätsmetriken + Empfehlungen)"],
    "后台分析完成": ["Background analysis complete", "Hintergrundanalyse abgeschlossen"],
    "未检测到需要重构的问题 👍": ["No refactoring issues detected 👍", "Keine Refactoring-Probleme gefunden 👍"],
    "该建议为设计模式层面的优化指导。\n\n模式：": ["This suggestion is design-pattern-level guidance.\n\nPattern: ", "Dieser Vorschlag ist eine Empfehlung auf Design-Pattern-Ebene.\n\nMuster: "],
    "推荐写法已在上文展示，可手动应用到编辑器，或使用重命名(F2)等重构命令。\n": ["The recommended form is shown above; apply it manually or use rename (F2) and other refactoring commands.\n", "Die empfohlene Schreibweise ist oben dargestellt; wenden Sie sie manuell an oder nutzen Sie Umbenennen (F2) und andere Refactoring-Befehle.\n"],
    "（规则 ": [" (rule ", " (Regel "],
    "规则": ["Rule", "Regel"],
    "嵌套": ["Nesting", "Verschachtelung"],
    "端口": ["Ports", "Ports"],
    "参数": ["Params", "Parameter"],
    "，自动推断": [" (inferred)", " (abgeleitet)"],
    "返回非 0": ["returned non-zero", "Rückgabewert ungleich 0"],
    "推断为 best-effort，请核对后应用": ["Inferred on a best-effort basis — review before applying", "Best-Effort-Ableitung — vor dem Anwenden prüfen"],
    "应用": ["Apply", "Anwenden"],
    "(无)": ["(none)", "(keine)"],
    "请先打开文件": ["Open a file first", "Öffnen Sie zuerst eine Datei"],
    "重命名为：": ["Rename to:", "Umbenennen in:"],
    "生成重构预览: ": ["Generating refactor preview: ", "Refactoring-Vorschau wird erzeugt: "],
    "预览失败：": ["Preview failed: ", "Vorschau fehlgeschlagen: "],
    "该位置没有可重命名的符号": ["No renameable symbol at this position", "An dieser Position gibt es kein umbenennbares Symbol"],
    "重命名失败：": ["Rename failed: ", "Umbenennen fehlgeschlagen: "],
    "已记录重构前类图，执行重命名后再点“对比”。": ["Pre-refactoring graph snapshot saved. Rename, then click “Compare”.", "Graph-Schnappschuss vor dem Refactoring gespeichert. Nach dem Umbenennen auf „Vergleichen“ klicken."],
    "请先点“快照(重构前)”": ["Click “Snapshot (before)” first", "Klicken Sie zuerst auf „Schnappschuss (vorher)“"],
    "已生成重构前后类图对比": ["Before/after design graph comparison generated", "Vorher/Nachher-Vergleich des Entwurfsgraphen erstellt"],
    "暂无重构历史": ["No refactoring history yet", "Noch kein Refactoring-Verlauf"],
    "已撤销 run #": ["Undid run #", "Lauf # rückgängig gemacht: "],
    "跳转到 ": ["Jumped to ", "Gesprungen zu "],
    "未找到定义（项目索引中可能未收录该符号）": ["Definition not found (symbol may not be indexed)", "Definition nicht gefunden (Symbol ist möglicherweise nicht indexiert)"],
    "跳转失败：": ["Jump failed: ", "Sprung fehlgeschlagen: "],
    "请输入查找内容": ["Enter search text", "Suchtext eingeben"],
    "搜索中: ": ["Searching: ", "Suche läuft: "],
    "搜索失败: ": ["Search failed: ", "Suche fehlgeschlagen: "],
    "匹配 ": ["Matches ", "Treffer "],
    " 处": ["", ""],
    "无匹配结果": ["No matches", "Keine Treffer"],
    "无匹配: ": ["No matches: ", "Keine Treffer: "],
    "请先在上方输入查找内容": ["Enter search text above first", "Geben Sie zuerst oben einen Suchtext ein"],
    "先输入查找内容": ["Enter search text first", "Geben Sie zuerst einen Suchtext ein"],
    "替换中: ": ["Replacing: ", "Ersetzen läuft: "],
    "替换失败：": ["Replace failed: ", "Ersetzen fehlgeschlagen: "],
    "失败：": ["Failed: ", "Fehlgeschlagen: "],
    "键入命令… (Ctrl+Shift+P)": ["Type a command… (Ctrl+Shift+P)", "Befehl eingeben… (Ctrl+Shift+P)"],
    "键入文件名… (Ctrl+P)": ["Type a file name… (Ctrl+P)", "Dateinamen eingeben… (Ctrl+P)"],
    "打开项目…": ["Open Project…", "Projekt öffnen…"],
    "保存项目…": ["Save Project…", "Projekt speichern…"],
    "请输入 .svstudio 项目文件的绝对路径：": ["Enter the absolute path of a .svstudio project file:", "Absoluten Pfad einer .svstudio-Projektdatei eingeben:"],
    "已显示：{0}": ["Shown: {0}", "Eingeblendet: {0}"],
    "已隐藏：{0}": ["Hidden: {0}", "Ausgeblendet: {0}"],
    "已打开项目：{0}": ["Project opened: {0}", "Projekt geöffnet: {0}"],
    "编译选项": ["Compile Options", "Kompilieroptionen"],
    "运行选项": ["Run Options", "Laufoptionen"],
    "每行一个选项；可用 # 注释，支持引号。选项会保存到当前 .svstudio 项目文件中。": ["One option per line; # comments and quotes supported. Saved to the current .svstudio project file.", "Eine Option pro Zeile; #-Kommentare und Anführungszeichen erlaubt. In der aktuellen .svstudio-Projektdatei gespeichert."],
    "保存到项目文件": ["Save to Project File", "In Projektdatei speichern"],
    "选项已保存到项目文件": ["Options saved to project file", "Optionen in Projektdatei gespeichert"],
    "编译 / 运行选项已恢复": ["Compile / run options restored", "Kompilier-/Laufoptionen wiederhergestellt"],
    "已启动 GUI 调试（UVM 跟踪）": ["GUI debug started (UVM trace)", "GUI-Debug gestartet (UVM-Trace)"],
    "调试启动失败：": ["Debug start failed: ", "Debug-Start fehlgeschlagen: "],
    "双击波形信号名跳转到 RTL 源码": ["Double-click a waveform signal name to jump to RTL source", "Wellensignalnamen doppelklicken für Sprung zum RTL-Quellcode"],
    "未找到信号对应的源码：": ["No RTL source found for signal: ", "Kein RTL-Quellcode gefunden für Signal: "],
    "已跳转源码：": ["Jumped to source: ", "Zum Quellcode gesprungen: "],
    "断点已命中：": ["Breakpoint hit: ", "Haltepunkt erreicht: "],
    "布局": ["Layout", "Layout"],
    "恢复默认布局": ["Reset Layout", "Standardlayout wiederherstellen"],
    "恢复到上次布局": ["Restore Previous Layout", "Vorheriges Layout wiederherstellen"],
    "已恢复默认布局": ["Default layout restored", "Standardlayout wiederhergestellt"],
    "已恢复到上次布局": ["Previous layout restored", "Vorheriges Layout wiederhergestellt"],
    "没有可恢复的上次布局": ["No previous layout to restore", "Kein vorheriges Layout zum Wiederherstellen"],
    "查看复杂度度量": ["Show complexity metrics", "Komplexitätsmetriken anzeigen"],
    "查看智能重构推荐": ["Show refactoring recommendations", "Refactoring-Empfehlungen anzeigen"],
    "查看设计类图": ["Show design graph", "Entwurfsgraph anzeigen"],
    "查看重构历史": ["Show refactoring history", "Refactoring-Verlauf anzeigen"],
    "切换底部面板": ["Toggle bottom panel", "Unteres Panel umschalten"],
    "重命名 (F2)": ["Rename (F2)", "Umbenennen (F2)"],
    "无匹配文件": ["No matching files", "Keine passenden Dateien"],
    "编辑器加载失败": ["Failed to load editor", "Editor konnte nicht geladen werden"],
    "就绪": ["Ready", "Bereit"],
    "菜单加载失败: ": ["Menu failed to load: ", "Menü konnte nicht geladen werden: "],
    "初始化失败: ": ["Initialization failed: ", "Initialisierung fehlgeschlagen: "],
    "没有打开的文件": ["No file is open", "Keine Datei geöffnet"],
    "已保存: ": ["Saved: ", "Gespeichert: "],
    "保存失败：": ["Save failed: ", "Speichern fehlgeschlagen: "],
    "保存失败: ": ["Save failed: ", "Speichern fehlgeschlagen: "],
    "全部已保存": ["All files saved", "Alle Dateien gespeichert"],
    "\" 有未保存的更改。关闭前保存？": ["\" has unsaved changes. Save before closing?", "\" hat ungespeicherte Änderungen. Vor dem Schließen speichern?"],
    "关闭": ["Close", "Schließen"],
    "请先打开一个 SystemVerilog 文件": ["Open a SystemVerilog file first", "Öffnen Sie zuerst eine SystemVerilog-Datei"],
    "请先选中要提取的语句": ["Select the statements to extract first", "Wählen Sie zuerst die zu extrahierenden Anweisungen aus"],
    "提取模块": ["Extract Module", "Modul extrahieren"],
    "选中语句将提成为独立 module，并以命名端口实例替换。": ["The selected statements become a standalone module and are replaced by a named-port instance.", "Die ausgewählten Anweisungen werden zu einem eigenständigen Modul und durch eine Instanz mit benannten Ports ersetzt."],
    "新模块名": ["New module name", "Name des neuen Moduls"],
    "端口方向由 tree-sitter 启发式推断，应用前可在响应中查看依据。": ["Port directions are inferred heuristically by tree-sitter; the rationale is shown before applying.", "Portrichtungen werden heuristisch per tree-sitter abgeleitet; die Begründung wird vor dem Anwenden angezeigt."],
    "无端口": ["No ports", "Keine Ports"],
    "已提取模块 ": ["Extracted module ", "Modul extrahiert: "],
    " · 端口 ": [" · ports: ", " · Ports: "],
    "提取模块失败：": ["Extract module failed: ", "Modul-Extraktion fehlgeschlagen: "],
    "提取端口": ["Extract Port", "Port extrahieren"],
    "把模块内部信号提升为端口（方向留空则自动推断）。": ["Promote an internal signal to a module port (direction is inferred if left empty).", "Ein internes Signal zu einem Modulport erheben (Richtung wird automatisch abgeleitet, wenn leer)."],
    "信号名": ["Signal name", "Signalname"],
    "方向 (input/output/inout，留空自动)": ["Direction (input/output/inout, empty = auto)", "Richtung (input/output/inout, leer = automatisch)"],
    "已提取端口 ": ["Extracted port ", "Port extrahiert: "],
    "，自动推断": [" (inferred)", " (abgeleitet)"],
    "提取端口失败：": ["Extract port failed: ", "Port-Extraktion fehlgeschlagen: "],
    "确定": ["OK", "OK"],
    "外观设置": ["Appearance & Language", "Darstellung & Sprache"],
    "主题": ["Theme", "Design"],
    "字号": ["Font size", "Schriftgröße"],
    "默认开启 Vim 模式（需 monaco-vim 资源）": ["Enable Vim mode by default (requires monaco-vim assets)", "Vim-Modus standardmäßig aktivieren (benötigt monaco-vim)"],
    "取消": ["Cancel", "Abbrechen"],
    "外观设置已保存（重启后保持）": ["Preferences saved (persisted across restarts)", "Einstellungen gespeichert (bleiben nach Neustart erhalten)"],
    "操作失败: ": ["Operation failed: ", "Vorgang fehlgeschlagen: "],
    "配置已保存: ": ["Configuration saved: ", "Konfiguration gespeichert: "],
    "获取仿真器失败: ": ["Failed to get simulators: ", "Simulatoren konnten nicht abgerufen werden: "],
    "未注册任何仿真器适配器": ["No simulator adapters registered", "Keine Simulator-Adapter registriert"],
    "(可用)": ["(available)", "(verfügbar)"],
    "(未安装)": ["(not installed)", "(nicht installiert)"],
    "活动仿真器": ["Active simulator", "Aktiver Simulator"],
    "保存后编译/仿真将使用所选仿真器；未安装者仅记录意图，待安装后自动生效。": ["Compile/simulate will use the selected simulator after saving; an uninstalled one is only recorded and becomes active once installed.", "Kompilieren/Simulieren verwendet nach dem Speichern den gewählten Simulator; ein nicht installierter wird nur vorgemerkt und automatisch aktiv, sobald er installiert ist."],
    "Filelist 配置": ["Filelist Configuration", "Dateilisten-Konfiguration"],
    "参与编译/仿真的文件（每行一个相对路径）": ["Files used for compile/simulate (one relative path per line)", "Dateien für Kompilieren/Simulieren (ein relativer Pfad pro Zeile)"],
    "留空则使用整个项目源文件。": ["Leave empty to use all project source files.", "Leer lassen, um alle Projektquelldateien zu verwenden."],
    "语言标准 (iverilog -g)": ["Language standard (iverilog -g)", "Sprachstandard (iverilog -g)"],
    "顶层模块 top": ["Top module", "Top-Modul"],
    "UVM 测试名 (uvm_test)": ["UVM test name (uvm_test)", "UVM-Testname (uvm_test)"],
    "UVM 库路径 (uvm_home)": ["UVM library path (uvm_home)", "UVM-Bibliothekspfad (uvm_home)"],
    "包含目录 incdirs（每行一个）": ["Include directories incdirs (one per line)", "Include-Verzeichnisse incdirs (eines pro Zeile)"],
    "警告豁免 waivers": ["Warning waivers", "Warnungs-Ausnahmen"],
    "Verilator 额外参数": ["Extra Verilator arguments", "Zusätzliche Verilator-Argumente"],
    "启用 --timing": ["Enable --timing", "--timing aktivieren"],
    "生成波形 (--trace)": ["Generate waveform (--trace)", "Wellenform erzeugen (--trace)"],
    "配置已保存到 .svproject.json": ["Configuration saved to .svproject.json", "Konfiguration in .svproject.json gespeichert"],
    "回归方式已切换为：": ["Regression mode switched to: ", "Regressionsmodus umgeschaltet auf: "],
    "切换失败: ": ["Switch failed: ", "Umschalten fehlgeschlagen: "],
    "regress.list 路径（相对项目根）": ["regress.list path (relative to project root)", "regress.list-Pfad (relativ zum Projektstamm)"],
    "列表内容（每行：top_module  tb.sv）": ["List content (one per line: top_module  tb.sv)", "Listeninhalt (eine Zeile: top_module  tb.sv)"],
    "每个测试用例的超时时间（秒，留空=不限制）": ["Timeout per test (seconds, empty = unlimited)", "Zeitlimit pro Test (Sekunden, leer = unbegrenzt)"],
    "回归并发数（同时运行的测试用例数）": ["Regression concurrency (tests run at once)", "Regression-Parallelität (gleichzeitig laufende Tests)"],
    "回归配置已保存": ["Regression configuration saved", "Regressionskonfiguration gespeichert"],
    "设置回归门禁": ["Set Regression Gate", "Regressionsgrenze festlegen"],
    "通过率门禁（0~1，例如 1.0 表示全部通过）": ["Pass-ratio gate (0–1, e.g. 1.0 = all must pass)", "Bestehensquote (0–1, z. B. 1.0 = alle müssen bestehen)"],
    "低于该通过率时，回归报告标记为门禁不通过。": ["Below this ratio the regression report is marked as gate failed.", "Unterhalb dieser Quote wird der Regressionsbericht als nicht bestanden markiert."],
    "请先打开一个文件夹作为项目根目录。\n\nSystemVerilogStudio 项目文件 (.svproject.json) 包含项目配置信息，\n包括根目录、文件列表和仿真设置。": ["Open a folder as the project root first.\n\nThe SystemVerilogStudio project file (.svproject.json) stores project configuration,\nincluding root, file list and simulation settings.", "Öffnen Sie zuerst einen Ordner als Projektstamm.\n\nDie SystemVerilogStudio-Projektdatei (.svproject.json) speichert die Projektkonfiguration,\neinschließlich Stammverzeichnis, Dateiliste und Simulationseinstellungen."],
    "当前项目：": ["Current project: ", "Aktuelles Projekt: "],
    "请先打开一个项目": ["Open a project first", "Öffnen Sie zuerst ein Projekt"],
    "覆盖率加载失败：": ["Failed to load coverage: ", "Abdeckung konnte nicht geladen werden: "],
    "项目配置已保存到 ": ["Project configuration saved to ", "Projektkonfiguration gespeichert in "],
    "快照导出失败": ["Snapshot export failed", "Schnappschuss-Export fehlgeschlagen"],
    "已导出项目快照 svstudio-snapshot.zip": ["Project snapshot exported: svstudio-snapshot.zip", "Projekt-Schnappschuss exportiert: svstudio-snapshot.zip"],
    "快照导出失败: ": ["Snapshot export failed: ", "Schnappschuss-Export fehlgeschlagen: "],
    "已检测到的工具：": ["Detected tools: ", "Erkannte Werkzeuge: "],
    "无": ["none", "keine"],
    "未安装的工具：": ["Missing tools: ", "Fehlende Werkzeuge: "],
    "\n\n请安装所需工具后重试。": ["\n\nInstall the required tools and try again.", "\n\nInstallieren Sie die benötigten Werkzeuge und versuchen Sie es erneut."],
    "\n所有工具就绪，可以开始仿真。": ["\nAll tools ready — you can start simulating.", "\nAlle Werkzeuge bereit — Sie können mit der Simulation beginnen."],
    "工具检查": ["Tool Check", "Werkzeugprüfung"],
    "无法检测工具状态: ": ["Cannot detect tool status: ", "Werkzeugstatus kann nicht erkannt werden: "],
    "详细编译日志：": ["Verbose build log: ", "Ausführliches Build-Protokoll: "],
    "已开启（下次编译生效）": ["on (takes effect next build)", "ein (wirkt beim nächsten Build)"],
    "已关闭": ["off", "aus"],
    "顶层模块名（留空自动探测）:": ["Top module (leave empty to auto-detect):", "Top-Modul (leer = automatisch erkennen):"],
    "编译中...": ["Compiling…", "Kompiliere…"],
    "编译成功": ["Compile succeeded", "Kompilieren erfolgreich"],
    "编译失败：": ["Compile failed: ", "Kompilieren fehlgeschlagen: "],
    "编译请求失败: ": ["Compile request failed: ", "Kompilier-Anfrage fehlgeschlagen: "],
    "仿真中...": ["Simulating…", "Simuliere…"],
    "仿真完成": ["Simulation finished", "Simulation abgeschlossen"],
    "仿真完成，波形已生成": ["Simulation finished — waveform generated", "Simulation abgeschlossen — Wellenform erzeugt"],
    "仿真失败：": ["Simulation failed: ", "Simulation fehlgeschlagen: "],
    "仿真请求失败: ": ["Simulate request failed: ", "Simulations-Anfrage fehlgeschlagen: "],
    "没有正在运行的任务": ["No task is running", "Keine Aufgabe läuft"],
    "编译失败，已中止运行：": ["Compile failed — run aborted: ", "Kompilieren fehlgeschlagen — Lauf abgebrochen: "],
    "编译成功，开始仿真...": ["Compile succeeded — starting simulation…", "Kompilieren erfolgreich — Simulation wird gestartet…"],
    "运行完成": ["Run finished", "Lauf abgeschlossen"],
    "运行完成，波形已生成": ["Run finished — waveform generated", "Lauf abgeschlossen — Wellenform erzeugt"],
    "运行请求失败: ": ["Run request failed: ", "Ausführungs-Anfrage fehlgeschlagen: "],
    "静态检查中...": ["Linting…", "Lint läuft…"],
    "Lint 完成，无问题": ["Lint complete — no issues", "Lint abgeschlossen — keine Probleme"],
    "Lint 请求失败: ": ["Lint request failed: ", "Lint-Anfrage fehlgeschlagen: "],
    "暂无波形，请先仿真或在列表中选择": ["No waveform yet — run a simulation or pick one from the list", "Noch keine Wellenform — starten Sie eine Simulation oder wählen Sie eine aus der Liste"],
    "波形：": ["Waveform: ", "Wellenform: "],
    "已打开波形：": ["Opened waveform: ", "Wellenform geöffnet: "],
    "读取日志失败: ": ["Failed to read log: ", "Protokoll konnte nicht gelesen werden: "],
    "（尚未生成波形 — 运行仿真后自动出现，类似 Verdi -ssf）": ["(No waveform yet — appears after a simulation, like Verdi -ssf)", "(Noch keine Wellenform — erscheint nach einer Simulation, wie Verdi -ssf)"],
    "加载失败": ["Failed to load", "Laden fehlgeschlagen"],
    "（尚未生成仿真日志 — 运行仿真后自动出现）": ["(No simulation log yet — appears after a simulation)", "(Noch kein Simulationsprotokoll — erscheint nach einer Simulation)"],
    "已自动打开仿真波形与日志（项目中存在历史 .vcd）": ["Automatically opened waveform & log (existing .vcd found in project)", "Wellenform & Protokoll automatisch geöffnet (vorhandene .vcd im Projekt gefunden)"],
    "回归运行中...": ["Running regression…", "Regression läuft…"],
    "回归失败: ": ["Regression failed: ", "Regression fehlgeschlagen: "],
    "回归运行中… (任务 ": ["Regression running… (job ", "Regression läuft… (Auftrag "],
    "回归已取消": ["Regression cancelled", "Regression abgebrochen"],
    "回归出错: ": ["Regression error: ", "Regressionsfehler: "],
    "回归状态获取失败: ": ["Failed to fetch regression status: ", "Regressionsstatus konnte nicht abgerufen werden: "],
    "没有正在运行的回归任务": ["No regression job is running", "Kein Regressionsauftrag läuft"],
    "已请求停止回归": ["Regression stop requested", "Stopp der Regression angefordert"],
    "停止失败：": ["Stop failed: ", "Stoppen fehlgeschlagen: "],
    "停止失败: ": ["Stop failed: ", "Stoppen fehlgeschlagen: "],
    "尚未生成回归报告。": ["No regression report generated yet.", "Noch kein Regressionsbericht erstellt."],
    "回归报告": ["Regression Report", "Regressionsbericht"],
    "\n\n请先运行「运行回归」生成报告。": ["\n\nRun “Run Regression” first to generate a report.", "\n\nStarten Sie zuerst „Regression starten“, um einen Bericht zu erzeugen."],
    "已打开回归报告": ["Regression report opened", "Regressionsbericht geöffnet"],
    "无法打开回归报告: ": ["Cannot open regression report: ", "Regressionsbericht kann nicht geöffnet werden: "],
    "工作目录：": ["Working directory: ", "Arbeitsverzeichnis: "],
    "（该阶段无输出）": ["(no output in this stage)", "(keine Ausgabe in dieser Phase)"],
    "退出码 ": ["exit code ", "Exit-Code "],
    " · 耗时 ": [" · took ", " · Dauer "],
    "编译": ["Compile", "Kompilieren"],
    "仿真": ["Simulate", "Simulieren"],
    "结果：": [" result: ", "-Ergebnis: "],
    "成功": ["succeeded", "erfolgreich"],
    "失败": ["failed", "fehlgeschlagen"],
    "复制日志": ["Copy log", "Protokoll kopieren"],
    "仿真器：": ["Simulator: ", "Simulator: "],
    "（详细日志已开启）": [" (verbose log on)", " (ausführliches Protokoll aktiv)"],
    "输入文件": ["Input files", "Eingabedateien"],
    "（工具未输出任何日志）": ["(the tool produced no output)", "(das Werkzeug hat keine Ausgabe erzeugt)"],
    "诊断汇总：错误 ": ["Diagnostics: errors ", "Diagnose: Fehler "],
    " · 警告 ": [" · warnings ", " · Warnungen "],
    "产物：": ["Artifact: ", "Artefakt: "],
    "日志已复制到剪贴板": ["Log copied to clipboard", "Protokoll in die Zwischenablage kopiert"],
    "当前浏览器不支持剪贴板 API": ["This browser does not support the Clipboard API", "Dieser Browser unterstützt die Clipboard-API nicht"],
    "通过": ["PASS", "BESTANDEN"],
    "不通过": ["FAIL", "NICHT BESTANDEN"],
    "查看 HTML 报告": ["View HTML report", "HTML-Bericht anzeigen"],
    "当前版本：": ["Current version: ", "Aktuelle Version: "],
    " 已是最新版本。\n\n": [" is up to date.\n\n", " ist aktuell.\n\n"],
    "更新日志：\n": ["Changelog:\n", "Änderungsprotokoll:\n"],
    "- 菜单栏全功能支持\n": ["- Full menu bar support\n", "- Vollständige Menüleisten-Unterstützung\n"],
    "- Welcome 页 + 最近项目\n": ["- Welcome page + recent projects\n", "- Startseite + zuletzt verwendete Projekte\n"],
    "- AI Chat 助手\n": ["- AI Chat assistant\n", "- KI-Chat-Assistent\n"],
    "无法检查更新: ": ["Cannot check for updates: ", "Updates können nicht geprüft werden: "],
    "Git 提交": ["Git Commit", "Git-Commit"],
    "提交信息（仅提交已暂存更改）": ["Commit message (staged changes only)", "Commit-Nachricht (nur bereitgestellte Änderungen)"],
    "仅提交已 git add 的文件，不会自动暂存未跟踪文件。": ["Only files already added with git add are committed; untracked files are not staged automatically.", "Nur bereits mit git add vorgemerkte Dateien werden committet; unverfolgte Dateien werden nicht automatisch vorgemerkt."],
    "提交信息不能为空": ["Commit message cannot be empty", "Commit-Nachricht darf nicht leer sein"],
    "已提交：": ["Committed: ", "Committet: "],
    "提交失败：": ["Commit failed: ", "Commit fehlgeschlagen: "],
    "提交失败: ": ["Commit failed: ", "Commit fehlgeschlagen: "],
    "未打开项目": ["No project open", "Kein Projekt geöffnet"],
    "非 Git 仓库": ["Not a Git repository", "Kein Git-Repository"],
    "(无分支)": ["(no branch)", "(kein Branch)"],
    " 处改动": [" changes", " Änderungen"],
    "Git 状态获取失败": ["Failed to fetch Git status", "Git-Status konnte nicht abgerufen werden"],
    "Git 更改": ["Git Changes", "Git-Änderungen"],
    "当前项目不是 Git 仓库。\n\n使用 git init 初始化仓库后即可查看更改差异。": ["The current project is not a Git repository.\n\nRun git init to initialize one and view changes.", "Das aktuelle Projekt ist kein Git-Repository.\n\nFühren Sie git init aus, um ein Repository zu initialisieren und Änderungen zu sehen."],
    "无法获取 Git 差异: ": ["Cannot fetch Git diff: ", "Git-Diff kann nicht abgerufen werden: "],
    "(无内容差异)": ["(no content changes)", "(keine Inhaltsänderungen)"],
    "已推送：": ["Pushed: ", "Gepusht: "],
    "远程仓库已是最新": ["Remote is already up to date", "Remote ist bereits aktuell"],
    "推送失败：": ["Push failed: ", "Push fehlgeschlagen: "],
    "推送失败: ": ["Push failed: ", "Push fehlgeschlagen: "],
    "获取分支失败: ": ["Failed to fetch branches: ", "Branches konnten nicht abgerufen werden: "],
    " (当前)": [" (current)", " (aktuell)"],
    "暂无分支": ["No branches", "Keine Branches"],
    "Git 分支管理": ["Git Branches", "Git-Branches"],
    "点击分支切换": ["Click a branch to switch", "Branch anklicken, um zu wechseln"],
    "新建分支": ["Create branch", "Branch erstellen"],
    "新分支名": ["New branch name", "Name des neuen Branch"],
    "新建": ["Create", "Erstellen"],
    "分支名不能为空": ["Branch name cannot be empty", "Branch-Name darf nicht leer sein"],
    "已新建分支 ": ["Branch created: ", "Branch erstellt: "],
    "新建失败：": ["Create failed: ", "Erstellen fehlgeschlagen: "],
    "新建失败: ": ["Create failed: ", "Erstellen fehlgeschlagen: "],
    "已切换到分支 ": ["Switched to branch ", "Gewechselt zu Branch "],
    "切换失败：": ["Switch failed: ", "Wechseln fehlgeschlagen: "],
    "请先打开一个文件": ["Open a file first", "Öffnen Sie zuerst eine Datei"],
    "无活动编辑器": ["No active editor", "Kein aktiver Editor"],
    "格式化失败: ": ["Format failed: ", "Formatieren fehlgeschlagen: "],
    "未知错误": ["unknown error", "unbekannter Fehler"],
    "格式化未返回内容": ["Formatter returned no content", "Formatierer hat keinen Inhalt zurückgegeben"],
    "已格式化文档": ["Document formatted", "Dokument formatiert"],
    "文档已符合格式规范，无需改动": ["Document is already properly formatted", "Dokument ist bereits korrekt formatiert"],
    "格式化出错: ": ["Format error: ", "Formatierungsfehler: "],
    "你好！我是 SystemVerilogStudio 的 AI 助手。我可以帮你生成代码、解释设计、提供重构建议。": ["Hello! I am the SystemVerilogStudio AI assistant. I can generate code, explain designs and suggest refactorings.", "Hallo! Ich bin der KI-Assistent von SystemVerilogStudio. Ich kann Code erzeugen, Designs erklären und Refactorings vorschlagen."],
    "思考中…": ["Thinking…", "Denke nach…"],
    "🤖 AI（离线）": ["🤖 AI (offline)", "🤖 KI (offline)"],
    "（离线模式：未连接模型后端。": ["(Offline mode: no model backend connected. ", "(Offline-Modus: kein Modell-Backend verbunden. "],
    "AI 助手": ["AI Assistant", "KI-Assistent"],
    "你好！我是 SystemVerilogStudio 的 AI 助手。我可以帮你生成代码、解释设计、提供重构建议。请描述你的需求。": ["Hello! I am the SystemVerilogStudio AI assistant. I can generate code, explain designs and suggest refactorings. Describe what you need.", "Hallo! Ich bin der KI-Assistent von SystemVerilogStudio. Ich kann Code erzeugen, Designs erklären und Refactorings vorschlagen. Beschreiben Sie Ihr Anliegen."],
    "（面板快速问答）": ["(Quick Q&A panel)", "(Schnelle Fragen & Antworten)"],
    "面板快速问答已就绪，输入问题即可。": ["Quick Q&A panel is ready — type your question.", "Schnelles Fragen-und-Antworten-Panel ist bereit — geben Sie Ihre Frage ein."],
    "无法打开 AI 聊天: ": ["Cannot open AI chat: ", "KI-Chat kann nicht geöffnet werden: "],
    "暂无最近项目": ["No recent projects", "Keine zuletzt verwendeten Projekte"],
    "暂无": ["None", "Keine"],
    "重命名符号": ["Rename symbol", "Symbol umbenennen"],
    "快速打开": ["Quick Open", "Schnell öffnen"],
    "切换侧栏": ["Toggle sidebar", "Seitenleiste umschalten"],
    "切换面板": ["Toggle panel", "Panel umschalten"],
    "复杂度": ["Complexity", "Komplexität"],
    "类图": ["Graph", "Graph"],
    "切换文件": ["Switch file", "Datei wechseln"],
    "Verilog / SystemVerilog 全栈开发环境\n": ["Full-stack Verilog / SystemVerilog development environment\n", "Vollständige Verilog-/SystemVerilog-Entwicklungsumgebung\n"],
    "编辑 · 编译 · 仿真 · 静态检查 · 回归 · 波形 · 重构 · Git\n\n": ["Edit · Compile · Simulate · Lint · Regression · Waveform · Refactor · Git\n\n", "Bearbeiten · Kompilieren · Simulieren · Lint · Regression · Wellenform · Refactoring · Git\n\n"],
    "基于 svstudio 引擎，适配器化架构（iverilog / Verilator / Questa）\n": ["Powered by the svstudio engine with an adapter architecture (iverilog / Verilator / Questa)\n", "Basierend auf der svstudio-Engine mit Adapter-Architektur (iverilog / Verilator / Questa)\n"],
    "输出件可直接交付 BES（后端实现系统）\n\n": ["Outputs can be delivered directly to the BES backend implementation system\n\n", "Ergebnisse können direkt an das BES-Backend-System übergeben werden\n\n"],
    "版权所有 © 2026 Simon · 免费非商用 · 商用需授权": ["Copyright © 2026 Simon · Free for non-commercial use · Commercial use requires a license", "Copyright © 2026 Simon · Kostenlos für nichtkommerzielle Nutzung · Kommerzielle Nutzung lizenzpflichtig"],
    "拖动我：拖出为独立窗口": ["Drag me: tear out into an independent window", "Mich ziehen: in ein unabhängiges Fenster ziehen"],
    "拖动拖出窗格": ["Drag pane out", "Pane herausziehen"],
    "弹出为独立窗口": ["Pop out into an independent window", "In unabhängiges Fenster abdocken"],
    "嵌回主窗口": ["Dock back to main window", "Zurück ins Hauptfenster andocken"],
    " 已在独立窗口打开": [" opened in an independent window", " in unabhängigem Fenster geöffnet"],
    "无法打开独立窗口：请允许本程序弹出窗口，或使用桌面版后重试。": ["Cannot open an independent window: allow pop-ups for this application, or use the desktop version and try again.", "Unabhängiges Fenster kann nicht geöffnet werden: Erlauben Sie Pop-ups für diese Anwendung oder verwenden Sie die Desktop-Version."],
    " — 松开以拖出为独立窗口": [" — release to tear out into an independent window", " — loslassen, um in ein unabhängiges Fenster abzudocken"],
    "把这个窗格嵌回主窗口": ["Dock this pane back into the main window", "Dieses Pane zurück ins Hauptfenster andocken"],
    "（无日志内容）": ["(no log content)", "(kein Protokollinhalt)"],
    "窗格内容不可用。": ["Pane content unavailable.", "Pane-Inhalt nicht verfügbar."],
    "独立窗口": ["Detached Window", "Abgedocktes Fenster"],
    "窗格已脱离主窗口": ["pane detached from main window", "Pane vom Hauptfenster abgedockt"],
    "正在接收窗格内容…": ["Receiving pane content…", "Pane-Inhalt wird empfangen…"],
  };

  // ---- template strings (zh template with {0} placeholders) -> [en, de] ----
  const TEMPLATES = {
    "已打开：{0}（{1} 个文件）": ["Opened: {0} ({1} files)", "Geöffnet: {0} ({1} Dateien)"],
    "行 {0}, 列 {1}": ["Ln {0}, Col {1}", "Z. {0}, Sp. {1}"],
    "项目文件 {0} · 总 NLOC {1} · 总圈复杂度 {2} · 作用域 {3}": ["{0} files · {1} NLOC · total cyclomatic {2} · {3} scopes", "{0} Dateien · {1} NLOC · Gesamtkomplexität {2} · {3} Bereiche"],
    "圈复杂度过高 ({0} > 20)，建议拆分": ["Cyclomatic complexity too high ({0} > 20) — consider splitting", "Zyklomatische Komplexität zu hoch ({0} > 20) — Aufteilen empfohlen"],
    "圈复杂度偏高 ({0} > 10)": ["Cyclomatic complexity high ({0} > 10)", "Zyklomatische Komplexität hoch ({0} > 10)"],
    "圈复杂度中等 ({0} > 6)": ["Cyclomatic complexity moderate ({0} > 6)", "Zyklomatische Komplexität mittel ({0} > 6)"],
    "嵌套过深 ({0} 层)": ["Nesting too deep ({0} levels)", "Verschachtelung zu tief ({0} Ebenen)"],
    "共 {0} 条": ["{0} items", "{0} Einträge"],
    "重命名完成：修改 {0} 个文件": ["Rename complete: {0} files changed", "Umbenennen abgeschlossen: {0} Dateien geändert"],
    "新增节点 {0} · 移除节点 {1} · 新增边 {2} · 移除边 {3}": ["+{0} nodes · -{1} nodes · +{2} edges · -{3} edges", "+{0} Knoten · -{1} Knoten · +{2} Kanten · -{3} Kanten"],
    "已替换 {0} 处（{1} 个文件）": ["Replaced {0} occurrences ({1} files)", "{0} Vorkommen ersetzt ({1} Dateien)"],
    "找到 {0} 处匹配 ({1} 个文件)": ["Found {0} matches ({1} files)", "{0} Treffer gefunden ({1} Dateien)"],
    "✅ 未发现问题（lint {0}）": ["✅ No issues found (lint {0})", "✅ Keine Probleme gefunden (Lint {0})"],
    "回归完成：{0}/{1} 通过": ["Regression complete: {0}/{1} passed", "Regression abgeschlossen: {0}/{1} bestanden"],
    "工作目录：{0}": ["Working directory: {0}", "Arbeitsverzeichnis: {0}"],
    "退出码 {0}": ["Exit code {0}", "Exit-Code {0}"],
    " · 耗时 {0} ms": [" · took {0} ms", " · Dauer {0} ms"],
    "{0}结果：": ["{0} result: ", "{0}-Ergebnis: "],
    "仿真器：{0}": ["Simulator: {0}", "Simulator: {0}"],
    "输入文件（{0}）：": ["Input files ({0}):", "Eingabedateien ({0}):"],
    "输出码 {0}": ["Exit code {0}", "Exit-Code {0}"],
    "诊断汇总：错误 {0} · 警告 {1}": ["Diagnostics: {0} errors · {1} warnings", "Diagnose: {0} Fehler · {1} Warnungen"],
    "产物：{0}": ["Artifact: {0}", "Artefakt: {0}"],
    "波形：{0}": ["Waveform: {0}", "Wellenform: {0}"],
    "回归报告：通过 {0}/{1}，失败 {2}": ["Regression report: {0}/{1} passed, {2} failed", "Regressionsbericht: {0}/{1} bestanden, {2} fehlgeschlagen"],
    "门禁（通过率≥{0}）：{1}": ["Gate (pass ratio ≥ {0}): {1}", "Grenze (Bestehensquote ≥ {0}): {1}"],
    "分支：{0} · 0 处改动": ["Branch: {0} · 0 changes", "Branch: {0} · 0 Änderungen"],
    "分支：{0} · {1} 个文件改动": ["Branch: {0} · {1} file changes", "Branch: {0} · {1} Dateiänderungen"],
    "回归运行中… (任务 {0})": ["Regression running… (job {0})", "Regression läuft… (Auftrag {0})"],
    "“{0}”有未保存的更改。确定关闭？": ["\"{0}\" has unsaved changes. Close anyway?", "„{0}“ hat ungespeicherte Änderungen. Trotzdem schließen?"],
    "“{0}”有未保存的更改。退出前保存？": ["\"{0}\" has unsaved changes. Save before exiting?", "„{0}“ hat ungespeicherte Änderungen. Vor dem Beenden speichern?"],
    "界面语言已切换为：{0}": ["UI language switched to: {0}", "Sprache der Oberfläche umgestellt auf: {0}"],
    "配置已保存：{0}": ["Configuration saved: {0}", "Konfiguration gespeichert: {0}"],
    "提取模块完成 {0} · 端口 {1}": ["Extracted module {0} · ports: {1}", "Modul extrahiert: {0} · Ports: {1}"],
    "提取端口完成 {0} ({1})": ["Extracted port {0} ({1})", "Port extrahiert: {0} ({1})"],
    "找到 {0} 处匹配（{1} 个文件）": ["Found {0} matches ({1} files)", "{0} Treffer gefunden ({1} Dateien)"],
    "已撤销 run #{0}": ["Undid run #{0}", "Lauf #{0} rückgängig gemacht"],
    "已保存：{0}": ["Saved: {0}", "Gespeichert: {0}"],
    "重命名完成：修改 {0} 个文件": ["Rename complete: {0} files changed", "Umbenennen abgeschlossen: {0} Dateien geändert"],
    "已生成类图对比：+{0} 节点 / -{1} 节点": ["Graph diff generated: +{0} nodes / -{1} nodes", "Graph-Vergleich erstellt: +{0} Knoten / -{1} Knoten"],
    "Lint 完成，发现 {0} 条提示": ["Lint complete: {0} notices", "Lint abgeschlossen: {0} Hinweise"],
    "匹配 {0} 处": ["{0} matches", "{0} Treffer"],
    "⎇ {0} · {1} 处改动": ["⎇ {0} · {1} changes", "⎇ {0} · {1} Änderungen"],
  };

  // ---- lookup helpers ----------------------------------------------------
  const PREFIX_KEYS = Object.keys(PHRASES)
    .filter((k) => /[：:，,。.!！?？\s]$/.test(k) && k.length > 1)
    .sort((a, b) => b.length - a.length);

  function lookupPhrase(key, lang) {
    if (lang === "zh") return key;
    const v = PHRASES[key];
    if (!v) return undefined;
    return lang === "de" ? v[1] : v[0];
  }

  function formatTemplate(str, args) {
    return str.replace(/\{(\d+)\}/g, (m, i) =>
      (args[Number(i)] !== undefined ? String(args[Number(i)]) : m));
  }

  /** t("中文模板 {0}", value) — returns translated template text. */
  function t(key, ...args) {
    const tr = lookupPhrase(key, current);
    if (tr !== undefined) return formatTemplate(tr, args);
    const tv = TEMPLATES[key];
    if (tv) {
      const out = current === "de" ? tv[1] : (current === "zh" ? key : tv[0]);
      return formatTemplate(out, args);
    }
    return formatTemplate(key, args);
  }

  /** Translate a plain Chinese string (exact phrase or punctuation prefix). */
  function translatePlain(text, lang) {
    if (!text || lang === "zh") return null;
    if (!/[一-鿿]/.test(text)) return null;
    const exact = lookupPhrase(text, lang);
    if (exact !== undefined) return exact;
    for (const k of PREFIX_KEYS) {
      if (text.startsWith(k) && text.length > k.length) {
        const v = PHRASES[k];
        return (lang === "de" ? v[1] : v[0]) + text.slice(k.length);
      }
    }
    return null;
  }

  // ---- reverse translation (for already-translated dynamic text) ----------
  // Text produced by t(...) is stored in the DOM in the language active at
  // render time. When the user switches language later we map it back to its
  // source key via the English/German translation and render the new language.
  const REV = { en: new Map(), de: new Map() };
  for (const zh of Object.keys(PHRASES)) {
    const v = PHRASES[zh];
    if (v[0] && !REV.en.has(v[0])) REV.en.set(v[0], zh);
    if (v[1] && !REV.de.has(v[1])) REV.de.set(v[1], zh);
  }
  const REV_PREFIX = { en: [], de: [] };
  for (const [zh, v] of Object.entries(PHRASES)) {
    if (!/[：:，,。.!！?？\s]$/.test(zh) || zh.length <= 1) continue;
    if (v[0]) REV_PREFIX.en.push([v[0], zh]);
    if (v[1]) REV_PREFIX.de.push([v[1], zh]);
  }
  REV_PREFIX.en.sort((a, b) => b[0].length - a[0].length);
  REV_PREFIX.de.sort((a, b) => b[0].length - a[0].length);

  function escapeRegex(s) {
    return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }
  function templateToRegex(tpl) {
    const src = escapeRegex(tpl).replace(/\\\{(\d+)\\\}/g, "(.*?)");
    return new RegExp("^" + src + "$", "s");
  }
  const TPL_RE = { en: [], de: [], zh: [] };
  for (const zh of Object.keys(TEMPLATES)) {
    const v = TEMPLATES[zh];
    if (v[0]) TPL_RE.en.push([templateToRegex(v[0]), zh]);
    if (v[1]) TPL_RE.de.push([templateToRegex(v[1]), zh]);
    TPL_RE.zh.push([templateToRegex(zh), zh]);
  }

  function renderKey(key, lang, args) {
    if (lang === "zh") return formatTemplate(key, args);
    const v = PHRASES[key];
    if (v) return lang === "de" ? v[1] : v[0];
    const tv = TEMPLATES[key];
    if (tv) return formatTemplate(lang === "de" ? tv[1] : tv[0], args);
    return formatTemplate(key, args);
  }

  function matchesLang(text, lang) {
    if (!text || (lang !== "en" && lang !== "de")) return false;
    if (REV[lang].has(text)) return true;
    for (const [pre] of REV_PREFIX[lang]) {
      if (pre && text.startsWith(pre)) return true;
    }
    for (const [re] of TPL_RE[lang]) {
      if (re.test(text)) return true;
    }
    return false;
  }

  function reverseTranslate(text, lang) {
    if (!text) return null;
    for (const src of ["en", "de", "zh"]) {
      if (src === lang) continue;
      if (src === "zh") {
        // Chinese template output (e.g. produced by t() while in zh).
        for (const [re, zh] of TPL_RE.zh) {
          const m = re.exec(text);
          if (m) return renderKey(zh, lang, m.slice(1));
        }
        continue;
      }
      const hit = REV[src].get(text);
      if (hit !== undefined) return renderKey(hit, lang, []);
      for (const [pre, zh] of REV_PREFIX[src]) {
        if (pre && text.startsWith(pre) && text.length > pre.length) {
          return renderKey(zh, lang, []) + text.slice(pre.length);
        }
      }
      for (const [re, zh] of TPL_RE[src]) {
        const m = re.exec(text);
        if (m) return renderKey(zh, lang, m.slice(1));
      }
    }
    return null;
  }

  // ---- DOM translation ---------------------------------------------------
  let current = DEFAULT_LANG;
  const missing = new Set();
  const textOrigins = new WeakMap();
  const attrOrigins = new WeakMap();
  let applying = false;
  let observer = null;

  const SKIP_SELECTOR = [
    "[data-no-i18n]", "script", "style", "noscript", "code", "pre",
    "#editor", ".monaco-editor", "#logContent", ".dbg-line", ".dbg-cmd",
    ".dbg-out", ".dbg-errout",
  ].join(",");

  function isSkipped(el) {
    if (!el || el.nodeType !== 1) return false;
    try { return !!(el.closest && el.closest(SKIP_SELECTOR)); } catch (_) { return false; }
  }

  function translateTextNode(node) {
    if (!node || node.nodeType !== 3 || isSkipped(node.parentElement)) return;
    let origin = textOrigins.get(node);
    if (origin === undefined) {
      origin = node.nodeValue;
      textOrigins.set(node, origin);
    }
    if (current === "zh") {
      if (/[一-鿿]/.test(origin)) {
        if (node.nodeValue !== origin) node.nodeValue = origin;
        return;
      }
      // Origin was rendered in en/de via t(): map it back to the zh source.
      const back = reverseTranslate(origin.trim(), "zh");
      if (back !== null) {
        const mm = origin.match(/^(\s*)([\s\S]*?)(\s*)$/);
        const next = mm[1] + back + mm[3];
        if (node.nodeValue !== next) node.nodeValue = next;
      }
      return;
    }
    if (!origin) return;
    const m = origin.match(/^(\s*)([\s\S]*?)(\s*)$/);
    if (!m) return;
    const middle = m[2];
    if (!middle) return;
    let tr = translatePlain(middle, current);
    if (tr === null) {
      if (!/[一-鿿]/.test(middle)) {
        // Origin already in the target language (e.g. English t() output
        // switched back to English) -> keep it; otherwise translate across.
        tr = matchesLang(middle, current) ? middle : reverseTranslate(middle, current);
      } else {
        // Chinese template output produced by t() while in zh.
        tr = reverseTranslate(middle, current);
        if (tr === null) missing.add(middle);
      }
    }
    if (tr === null) return;
    const next = m[1] + tr + m[3];
    if (node.nodeValue !== next) node.nodeValue = next;
  }

  const ATTRS = ["title", "placeholder", "aria-label", "alt", "data-pane-title"];
  function translateAttrs(el) {
    if (!el || el.nodeType !== 1 || isSkipped(el)) return;
    let map = attrOrigins.get(el);
    if (!map) { map = {}; attrOrigins.set(el, map); }
    for (const name of ATTRS) {
      if (!el.hasAttribute(name)) continue;
      if (map[name] === undefined) map[name] = el.getAttribute(name);
      const origin = map[name];
      if (current === "zh") {
        if (el.getAttribute(name) !== origin) el.setAttribute(name, origin);
        continue;
      }
      const tr = translatePlain(String(origin || "").trim(), current);
      if (tr !== null) {
        const lead = String(origin).match(/^\s*/)[0];
        const tail = String(origin).match(/\s*$/)[0];
        const next = lead + tr + tail;
        if (el.getAttribute(name) !== next) el.setAttribute(name, next);
      }
    }
  }

  function translateTree(root) {
    if (!root) return;
    if (root.nodeType === 3) { translateTextNode(root); return; }
    if (root.nodeType !== 1 && root.nodeType !== 9 && root.nodeType !== 11) return;
    if (root.nodeType === 1) { translateAttrs(root); }
    const walker = document.createTreeWalker(
      root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT,
      {
        acceptNode(node) {
          if (node.nodeType === 1 && isSkipped(node)) return NodeFilter.FILTER_REJECT;
          return NodeFilter.FILTER_ACCEPT;
        },
      }
    );
    try {
      let n = walker.currentNode;
      while (n) {
        if (n.nodeType === 3) translateTextNode(n);
        else translateAttrs(n);
        n = walker.nextNode();
      }
    } catch (_) { /* detached tree */ }
  }

  function translateStatic(root) {
    const scope = root || document;
    // data-i18n text, data-i18n-title / -placeholder / -aria-label / -html
    scope.querySelectorAll("[data-i18n]").forEach((el) => {
      const key = el.getAttribute("data-i18n");
      const v = UI[key];
      if (!v) return;
      const idx = current === "de" ? 1 : (current === "zh" ? 2 : 0);
      if (el.textContent !== v[idx]) el.textContent = v[idx];
    });
    scope.querySelectorAll("[data-i18n-title]").forEach((el) => {
      const v = UI[el.getAttribute("data-i18n-title")];
      if (v) el.title = current === "de" ? v[1] : (current === "zh" ? v[2] : v[0]);
    });
    scope.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      const v = UI[el.getAttribute("data-i18n-placeholder")];
      if (v) el.placeholder = current === "de" ? v[1] : (current === "zh" ? v[2] : v[0]);
    });
    scope.querySelectorAll("[data-i18n-aria-label]").forEach((el) => {
      const v = UI[el.getAttribute("data-i18n-aria-label")];
      if (v) el.setAttribute("aria-label", current === "de" ? v[1] : (current === "zh" ? v[2] : v[0]));
    });
    scope.querySelectorAll("[data-i18n-html]").forEach((el) => {
      const v = UI[el.getAttribute("data-i18n-html")];
      if (v) el.innerHTML = current === "de" ? v[1] : (current === "zh" ? v[2] : v[0]);
    });
  }

  function startObserver() {
    if (observer || typeof MutationObserver === "undefined") return;
    observer = new MutationObserver((mutations) => {
      if (applying) return;
      applying = true;
      try {
        for (const m of mutations) {
          if (m.type === "childList") {
            m.addedNodes.forEach((n) => {
              if (n.nodeType === 1) { translateStatic(n); translateTree(n); }
              else translateTree(n);
            });
          } else if (m.type === "characterData") {
            // External update to an existing text node: re-origin it.
            textOrigins.set(m.target, m.target.nodeValue);
            translateTextNode(m.target);
          } else if (m.type === "attributes") {
            const el = m.target;
            const map = attrOrigins.get(el);
            if (map) delete map[m.attributeName];
            translateAttrs(el);
          }
        }
      } finally {
        // Drop records generated by our own translation writes.
        if (observer) observer.takeRecords();
        applying = false;
      }
    });
    observer.observe(document.documentElement, {
      childList: true, subtree: true, characterData: true,
      attributes: true,
      attributeFilter: ["title", "placeholder", "aria-label", "alt", "data-pane-title"],
    });
  }

  function setLanguage(lang, opts) {
    lang = String(lang || "").toLowerCase();
    if (SUPPORTED.indexOf(lang) === -1) lang = DEFAULT_LANG;
    const changed = lang !== current;
    current = lang;
    try { localStorage.setItem("sv.language", lang); } catch (_) {}
    if (document.documentElement) document.documentElement.lang = lang;
    applying = true;
    try {
      translateStatic(document);
      translateTree(document.body || document.documentElement);
      // Populate language selects (quick status-bar and settings dialog).
      document.querySelectorAll("select[data-lang-select]").forEach((sel) => {
        sel.value = current;
      });
    } finally {
      if (observer) observer.takeRecords();
      applying = false;
    }
    if (!opts || opts.announce !== false) {
      try {
        global.dispatchEvent(new CustomEvent("sv:language-changed", { detail: { lang: current } }));
      } catch (_) {}
    }
    return current;
  }

  function initialLanguage() {
    let saved = null;
    try { saved = localStorage.getItem("sv.language"); } catch (_) {}
    return SUPPORTED.indexOf(saved) !== -1 ? saved : DEFAULT_LANG;
  }

  // Boot: apply default/local cached language right away (scripts sit at end
  // of <body>, so the DOM is already parsed).
  current = initialLanguage();
  startObserver();
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => setLanguage(current, { announce: false }));
  } else {
    setLanguage(current, { announce: false });
  }

  function missingList() { return Array.from(missing); }
  function resetMissing() { missing.clear(); }

  global.SV_I18N = {
    SUPPORTED, DEFAULT_LANG, LANG_LABELS, UI, PHRASES, TEMPLATES,
    t, setLanguage, translateTree, translateStatic,
    missingList, resetMissing,
    get lang() { return current; },
  };
  global.t = t;
})(window);
