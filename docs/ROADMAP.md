# SV Studio — 开发计划（重新审视 · 执行版）

> 本文件是 `electric-pulse-einstein.md`（修订版开发路线图 / 架构与原则）的**执行落地版**。
> 架构原则、设计模式、许可证合规、协同接缝等**详见路线图本身**，本文件只做：
> 1. 基于代码真实状态修正"已完成/待办"清单；
> 2. **重新排序**阶段（价值/风险/依赖驱动，而非机械 L1→L4）；
> 3. 给出每阶段的具体工作项、验收、第一刀该切哪里。
>
> ✅ **状态校正（2026-12-05）**：§0–§3 已按代码真实状态刷新。历史快照（2026-07-20）中标记
> 「❌ 未做 / 🟡 半完成」的 Vim、Sim/Lint、Git diff、设置持久化、CI、AI Chat、类图、Regress
> 等**均已落地**，详细逐条核对见 `docs/GOALS-REVIEW-2026-11-08.md` §3。
> 真正剩余缺口见 `docs/GOALS-REVIEW-2026-11-08.md` §4（文档真相源、发行版双后端、语义精度）。
> 最新交付事实以 `CHANGELOG.md` 与 `deliverables/software-company/2026-11-15/pane-window-bugfix/` 为准；
> 架构原则见 §5。

---

## 0. 当前真实基线（2026-12-05 校正）

| 能力 | 状态 | 证据 |
|---|---|---|
| 菜单栏 / Welcome / 多标签 / 复杂度·类图·推荐视图 | ✅ 完成 | `app.js` / `webapp.py` |
| 文件保存（Ctrl+S / 脏标记）/ 项目打开 | ✅ 完成 | `webapp.py` PUT `/api/save` |
| 在项目中查找 / 批量重命名（预览+确认） | ✅ 完成 | `GET /api/search` / `POST /api/rename_preview` |
| 最近项目（localStorage） | ✅ 完成 | `loadRecentProjects` / Welcome 子菜单 |
| 横切基座：core / adapters / extensions / sync | ✅ 完成 | `svstudio/{core,adapters,extensions,sync}/` |
| Vim 模式 | ✅ 已修复（原空头支票） | `adapters/editor.py` 真实探测 + `web/vendor/monaco-vim.js` |
| Sim / Waveform / Linter adapters | ✅ 完成 | `sim_iverilog.py` / `sim_verilator.py` / `wave_gtkwave.py` / `lint_*.py` + `/api/compile`/`simulate`/`lint`/`waveform` |
| Git 集成（含 diff） | ✅ 完成 | `/api/git_status` + `/api/git/diff` + push/pull/branch（argv-only） |
| 设置持久化 / CI / 性能基准 | ✅ 完成 | `user_settings.py` + `/api/settings`、`.github/workflows/ci.yml`、`benchmarks/` |
| AI Chat | ✅ 插件化（后端 env 门控） | `svstudio/extensions/aichat/` + `POST /api/chat` + 离线降级 |
| 类图分层/折叠 / Regress 报告 | ✅ 完成 | `graph.py::compute_levels/compute_groups`、`regress.py` / `regress_report.py` |
| 语义引用精度（slang）/ LSP 实时诊断 | 🟡 框架落地，本机精度未真验 | `INTERFACES.md §11` + `engine.py::SlangBackend` + `SymbolIndex`；本机未装 pyslang，走 tree-sitter best-effort |
| 交互波形（Verdi 式）/ VSCode UI / 独立窗格 | ✅ 完成（2026-11-15） | `waveform.py::render_html` + `app-dock.js` + `pane_bus.py`；`INTERFACES.md §12.3/12.5` |
| 云端 P0 基座 / P1+ | 🔒 冻结（82 测试） | `svstudio/cloud/`；P1+ 保持冻结 |
| 百万行后台索引 / 主线程卸载 | ⏸ 有意裁剪 | `index.py` 接口预留，按需轻量，不是缺陷 |

---

## 1. 重新审视后的阶段排序（核心价值驱动）

原路线：`L1 → L2(百万行奠基) → L3(EDA工具链) → L4`。

**重新排序理由**：L3 中的 Sim/Compile/Lint 是**每日最高价值、最低依赖**（只吃已搭好的 adapter 层 + 子进程包装，不依赖重型语义引擎），却被推到 L2 之后；而 L2 的「百万行奠基」（后台索引/stub-index/主线程卸载）对当前 demo 级规模是**过早投入**，且工作量巨大。

修订后执行顺序：

```
[收尾 L1 缺陷]  →  [Phase B 真实工作流闭环]  →  [Phase C 语义精度(轻量)]  →  [Phase D 可视化/AI/打磨]
   (缺陷即债)        (每日价值最高·依赖最少)        (按需在L2内降级)            (L3/L4 收口)
```

**关键决策**：
- **Vim / Extract / 廉价 stub → 立即收尾**（缺陷与高性价比，无架构风险）。
- **Sim/Lint/Git-diff/设置持久化 前移到 Phase B**：让用户"真的能拿这个 IDE 干活"，且只依赖 adapter 层。
- **L2 百万行奠基降级为"按需轻量"**：保留架构接口，但先不做全量后台索引；语义精度（slang 跨文件引用 + LSP 实时诊断）仍做，因为成本低、体验提升明显。
- **AI Chat / Regress 报告 / 类图增强 / CI 放 Phase D**：依赖 Phase B/C 的产物，且非阻塞日常使用。

---

## 2. 阶段工作项

### 阶段 0 — 收尾 L1 缺陷（高优先，低工作量）
- **[缺陷] 修复 Vim 模式空头支票**：
  - `adapters/editor.py` `VimEditorAdapter.is_available()` 改为**真实探测**（检查 `web/vendor/monaco-vim/monaco-vim.js` 是否随包发布），而非恒真。
  - 将 `monaco-vim`（MIT）真正 vendored 到 `svstudio/web/vendor/monaco-vim/`。
  - `app.js` 实现 `toggleVim()`：`initVimMode(_ed, statusNode)` / `dispose()`；View 菜单加「Vim 模式」开关，状态写入 `State`。
  - 验收：`is_available()` 与前端加载一致；开/关 Vim 模式冒烟通过；打包进 wheel/exe。
- **提取模块 / 提取端口**：扩展 `refactor.py` extract 粒度（当前仅方法级）→ 模块级 / 端口级；前端在右键/命令面板加「提取模块」。验收：pytest + 前端冒烟。
- **替换廉价 stub**：Git「显示更改」改为渲染**文件列表 + 行级 diff**（复用 `/api/git_status` 扩展 `git diff --stat` / 逐文件 patch）；Run/Regress/Debug 中能廉价真实化的项同样落地。

### Phase B — 真实工作流闭环（每日价值最高，依赖最少）
> 只吃已搭好的 `adapters/` 层 + 子进程包装（GPL/LGPL 工具始终独立进程调用，合规）。
- **SimulatorAdapter（iverilog / Verilator）**：`compile(files,opts)` / `simulate(...)` 子进程调用；Run 菜单「编译」「仿真」接 adapter，结构化日志进 Debug Console；产物 VCD/FST 经 **WaveformAdapter**（GTKWave/Surfer）在 IDE 内预览。验收：iverilog/Verilator 任一可跑通 编译+仿真+波形。
- **LinterAdapter（Verible `verible-verilog-lint` Apache-2.0 / Verilator `--lint-only`）**：问题列表渲染到「问题」面板，点击跳转。验收：lint 问题可跳转。
- **Git 完整集成**：侧栏/状态栏渲染改动标记 + 选中文件 diff 预览。
- **设置持久化**：主题 / 字号 / LLM 端点 → localStorage + 可选磁盘配置；读取 `tools.toml` 选 active adapter + 工具路径。
- 验收：编译/仿真/波形/lint/Git/diff/设置 六条均有 pytest 或前端冒烟；Run/Regress 菜单不再有"后续版本"占位。

### Phase C — 语义精度（L2 内，百万行降级为按需）
- **语义符号表（slang 后端）**：精确跨文件引用 + `pkg::name` 解析（engine.py 已有 slang 钩子）。
- **LSP 实时诊断**：`server.py` 推 `textDocument/publishDiagnostics`（语法/未声明/端口不匹配）。
- **百万行奠基（降级）**：先不做全量后台索引；仅把"重分析（诊断/搜索）移出主线程"做最小版（Web Worker / 后台线程），保留 `index.py` 接口预留。验收：语义引用测试集（含 package 成员）通过；LSP smoke 覆盖 diagnostics。

### Phase D — 可视化 / AI / 打磨（L3/L4 收口）
- 类图 vis-network 分层/聚类布局 + 模块折叠。**✅ 已落地（2026-07-24）**：后端 `graph.py` 新增 `compute_levels`（基于 instantiation/extends 边的 DAG 最长路径分层，环可容错）+ `compute_groups`（按源文件 stem 分组供模块折叠），`to_json` 富化 `level`/`group` 并新增顶层 `layers`/`groups`；`INTERFACES.md` §4.1 冻结 graph schema。`app.js` 透传 `level`/`group`，新增「分层」「按文件折叠」开关（vis-network cluster）。`node --check` 通过，`test_graph.py`(9) + `test_webapp_endpoints`(1) 全绿。
- **AI Chat 落地**：接可配置后端（env 门控，复用 `recommend.py` 的 LLM 客户端模式，默认离线降级规则建议）。
- Regress 报告真实化（跑 Verilator 回归 + 结构化报告）。
- 性能基准（十万行 demo 解析/度量/搜索 SLA）+ CI（契约测试 + pytest + `node --check` + 构建产物）。

---

## 3. 第一刀切哪里（已执行 + 当前决策）

**历史第一刀（已执行完毕）**：Vim 模式修复 → Phase B 的 SimulatorAdapter + Run 菜单 → 商用化增量 → 独立交付四证 → 波形交互 / VSCode UI / 独立窗格。原「待你确认」已失效，勿按此处重新开工。

**当前剩余缺口（2026-12-05）**，按价值排序：

1. **P0 文档真相源**：本文件与 `README.md` / `CHANGELOG.md` 校正（本批执行）。
2. **P0 提取粒度**：`extract_module` / `extract_port`（本批执行，契约 `INTERFACES.md §4.1`）。
3. **P1 双后端与发行版**：iverilog 本机缺失导致 SKIP、内置 Verilator wrapper 补齐、`console=True` CLI exe（`GOALS-REVIEW §4`）。
4. **P2 语义精度**：装 pyslang 跑 `pkg::name` 语义引用测试集；LSP 实时诊断覆盖。
5. **冻结**：云端 P1+ 不动。

---

## 4. 纪律（沿用路线图 §3）
- 每个阶段**先冻结/更新 `docs/INTERFACES.md` 契约**，再实现。
- `is_available()` / adapter 探测必须**真实**，禁止恒真空头支票（本次 Vim 教训）。
- 全绿闸门：`pytest` + `node --check` + 契约测试，方可合并。

---

## 5. 原则 10 · 多平台独立运行 · 依赖自包含（2026-11-08 用户硬约束）

> 可验证契约全文冻结在 `docs/INTERFACES.md §12`，本节只记原则。

1. **自足启动**：Windows / Linux / macOS 上无需系统级 Python 包或系统级 EDA 工具即可启动核心能力
   （重构 / LSP / CLI / Web IDE / 波形预览）。
2. **依赖归位**：构建、自测、验收所需依赖**全部放在开发目录下**（源码 `svstudio/`，
   冻结后 `sys._MEIPASS/svstudio/`）；可选外部工具只落 `svstudio/tools/<platform>/`，
   禁止依赖开发机全局 PATH 或硬编码绝对路径完成验收。
3. **可选工具降级**：外部 EDA 工具经 `AdapterRegistry` 真实探测；缺失即 `SKIP` / `runnable=False`，
   核心能力不受影响；GPL/LGPL 仍仅独立子进程调用。
4. **每次输出四证**：每次交付必须同时给出
   ①**可独立运行的软件**（frozen exe / portable）、②**测试用例通过**（全量 pytest + selftest ALL GREEN）、
   ③**SystemVerilog 测试用例的波形**（VCD + 可视化）、④**仿真 log**。
   缺一不算交付；由 `scripts/verify_delivery.py` 一键判定 EXIT 0/1。

> 波形与 log 两项在本机**不得 SKIP**：完整 Cygwin Verilator root 可用，必须真编译真仿真产出。
