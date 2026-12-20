# 开发目标梳理（现状校正版 · 2026-11-08）

> 本文是**只读梳理**产物：核对目标文档与代码真实状态，不修改任何既有目标文档。
> 结论供后续决定是否更新 `ROADMAP.md` / 归档 `PLAN_next.md` 使用。

---

## TL;DR

项目的「开发目标」不是一份文档，而是**四层叠加、且状态漂移严重**的一组文档：

- 原则层（架构总纲）没变；
- 阶段层（L1→L4 / 执行版 B·C·D）实际已跑到 L4 边缘；
- 版本层（0.1.0 + 2026-11-07 商用化增量）已交付验收；
- 真正剩下的不是"功能没做"，而是**文档真相源不统一 + 4 类发行/环境缺口**。

一句话：**目标做完了，但没记回目标文档里。**

---

## 1. 目标源文档地图

| 文档 | 定位 / 时间 | 权威性 | 现状 |
|---|---|---|---|
| `scratch/electric-pulse-einstein.md` | 修订版路线图 + 架构总纲（2026-07） | 原则层最高（"宪法"） | 仍有效；§5 短板表已过时，文档自身声明"以 ROADMAP 为准" |
| `docs/INTERFACES.md` | 接口契约唯一真相源，冻结 v0.1.0 + v0.2.0 ports/kernel | 实现前必须先改 | 有效：11 章 + 附录 A/B |
| `docs/ROADMAP.md` | 执行落地版，重排 B/C/D 阶段 | 阶段层 | **停在 2026-07-20 核账**；仅 2026-07-24 类图条目自更新过 |
| `docs/PLAN_next.md` | Plan 模式 Batch 1/2（Vim + SimulatorAdapter） | 历史计划 | **已执行完却未归档**，末尾"待你确认"已失效 |
| `docs/PRD-commercial-incremental.md` | 2026-11-07 商用化增量需求 | 最新有效目标 | 已验收（P0-1…P2-1 全落地） |
| `docs/DESIGN-commercial-incremental.md` | 同批设计 + T1–T8 任务分解 | 实现依据 | 已执行 |
| `docs/OVERVIEW-commercial-incremental.md` | 同批交付概览 | 验收记录 | 365 passed / ALL GREEN ×3 |
| `CHANGELOG.md` | `[0.1.0] 2026-07-22` + `[Unreleased]` | 事实层最可信 | 校验"到底做完没"的最佳依据 |
| `README.md` | 对外能力声明 | 产品层 | 只描述 0.1.0，未提商用化增量 |

另有 20+ 份专项文档（`ARCHITECTURE-CORE.md`、`SUITE.md`、`ADRS.md`、
`CLOUD_ARCHITECTURE.md`、`UVM_GUI_REPRODUCE.md`、`GUI_ISOLATION_FIX.md` 等）属专题记录，不是目标源。

---

## 2. 目标的四层结构

### 层 1 · 原则层（不变，所有批次的护栏）

- 9 条核心开发原则：开源优先 / 许可证合规且可商用 / 工具可替换 / IDE 与核心工具解耦 /
  多语言仓库组织 / 插件化可独立发布 / 协同就绪 / 接口先行 / 演进式可复用架构。
- 架构五底线：高内聚低耦合、持续演进、可插拔、可被别的工具复用、云端协同就绪。
- 许可证铁律：iverilog(GPL-2.0)、Verilator(LGPL-3.0)、GTKWave(GPL) **仅独立子进程调用**，
  绝不静态链接 / 内联源码，IDE 本身可闭源商用。
- 工程闸门：Contract-First（`docs/INTERFACES.md` 先行冻结）、`is_available()` 必须真实探测、
  全绿（pytest + 契约测试 + `node --check`）方可合并。
- **原则 10（2026-11-08 用户新增硬约束）· 多平台独立运行 · 依赖自包含**：自足启动 / 依赖归位 /
  可选工具降级 / 每次交付四证。契约冻结在 `docs/INTERFACES.md §12`，原则正文见 `docs/ROADMAP.md §5`。
  注意：本文其余章节是**新增原则之前**的快照，四证要求此后对每次交付生效。

### 层 2 · 路线层（两套并存，需统一）

- 原版（`electric-pulse-einstein.md §10/§12`）：
  `工程闸门 INTERFACES → 横切基座 → L1 编辑重构补强 → L2 语义精度 + 百万行奠基 → L3 集成/EDA 工具链 → L4 打磨/性能/发布`；
  云端 P1+ 冻结，L4 之后再评估重启。
- 执行版（`ROADMAP.md §1`）：`收尾 L1 缺陷 → Phase B 真实工作流闭环 → Phase C 语义精度(轻量) → Phase D 可视化/AI/打磨`。
- 重排理由：编译/仿真/lint 是**每日最高价值、依赖最少**（只吃已搭好的 adapter 层 + 子进程包装），
  不该排在 L2 之后；百万行后台索引对当前规模是过早投入，降级为"按需轻量"。

### 层 3 · 版本层

- `0.1.0（2026-07-22）`：跨文件重命名 / 作用域重命名 / 表达式提取 / SQLite 历史与 undo、
  LSP(`svls`)、SymbolIndex + 实时诊断、AdapterRegistry、扩展系统、Web IDE(Vim/搜索/问题面板/设置持久化)、
  性能基准、CI 与发布工程。
- `商用化增量（2026-11-07, Unreleased）`：把"商用软件程度"拆成四条**可测**硬指标 ——
  **诚实**（写明真实后端、降级标 `runnable=False`）、**可诊断**（失败给可行动原因）、
  **确定性**（独立 TMP、连续 3 次一致）、**可验收**（编译 artifact / 仿真 VCD / rename+undo 一致性）。
  验收：`python -m svstudio.selftest` ×3 ALL GREEN、`svstudio selftest --json` EXIT=0、
  全量 pytest `365 passed / 26 skipped / 2 deselected / 0 failed`、冻结 exe 重建 42,044,274 B。

### 层 4 · 任务层

`DESIGN-commercial-incremental.md` 的 T1–T8、`PLAN_next.md` 的 Batch 1/2 —— 均已执行完毕。

---

## 3. 状态漂移校正（核心发现）

`ROADMAP.md §0` 标注「❌ 未做 / 🟡 半完成」的条目，代码里基本都已落地：

| 文档说法 | 代码真实证据 | 判定 |
|---|---|---|
| Vim 模式「空头支票，`is_available()` 恒真」 | `svstudio/adapters/editor.py` 已改为探测 `svstudio/web/vendor/monaco-vim.js`；该文件存在 | 已修复 |
| 语义引用精度(slang) / LSP 实时诊断「未做」 | `INTERFACES.md §11` 已冻结 `SymbolIndex` + `collect_diagnostics`；`engine.py` 有 `SlangBackend` | 框架已落地；**pyslang 本机未装**，语义精度未真验 |
| Simulator / Waveform / Linter adapter「待实现」 | `sim_iverilog.py`、`sim_verilator.py`、`wave_gtkwave.py`、`lint_verible.py`/`lint_iverilog.py`/`lint_verilator.py`；`/api/compile`、`/api/simulate`、`/api/lint`、`/api/waveform` | 已落地 |
| Git 集成「半完成，无 diff」 | `webapp.py` 有 `/api/git/diff` | 超出文档 |
| 设置持久化 / CI / 性能基准「未做」 | `user_settings.py` + `/api/settings`、`.github/workflows/ci.yml`、`benchmarks/benchmark_sv.py` + `benchmarks/benchmark_report.{json,md}`；CHANGELOG 0.1.0 有记录 | 已落地 |
| AI Chat「stub」 | `svstudio/extensions/aichat/` 经 `register_route` 提供 `POST /api/chat`；`app.js` 双面板 + 离线降级 | 已插件化；真实模型后端仍 env 门控可选 |
| 类图布局简陋 | `graph.py` 的 `compute_levels` / `compute_groups`；ROADMAP 自标 ✅ 2026-07-24 | 已落地 |
| Regress 报告未真实化 | `regress.py`、`regress_report.py`、`docs/user-manual/regress_out.json` | 已落地 |
| 全局搜索 / 批量重命名缺失 | `/api/search`、`/api/rename_preview`（ROADMAP §0 自己已标 ✅） | 已落地 |

**确实仍未闭环**（文档与代码一致）：

- `svstudio/web/app.js` 仍有 `showComingSoon()`（`debugConfig` 等占位）→ L1「消灭所有占位」未 100% 完成。
- `svstudio/refactor.py` 无 `extract_module` / `extract_port` → 提取粒度仍只到表达式 / 方法级。
- `svstudio/index.py` 存在，但执行版明确把「百万行后台索引 / 主线程卸载」降级为按需 → **有意裁剪，不是缺陷**。
- `svstudio/sync/local.py` 只有 `LocalTransport`，`WebSocketTransport` 未实现；云端 P1–P4 冻结 → 符合总纲。

---

## 4. 真正剩下的 4 类缺口（按优先级）

| 优先级 | 缺口 | 证据 / 影响 | 建议动作 |
|---|---|---|---|
| **P0** | 文档真相源不统一 | `ROADMAP.md` 停在 2026-07-20 核账、`PLAN_next.md` 未归档；下一位接手者会重做已完成的工作 | 校正 ROADMAP 为「现状 + 剩余缺口」，PLAN_next 头部加 ARCHIVED 并指向商用化三件套 |
| **P1** | 冻结 GUI exe 跑不了 Cygwin Verilator | `console=False` GUI 子系统父进程导致 `system(make ...)` 返回 127（`V3Os.cpp:471`）；环境变量漂移、`< /dev/null`、`AllocConsole()` 均已排除；冻结版 `--selftest` 如实 FAIL | 单独构建 `console=True` CLI 版 exe，不要继续给主 GUI 入口打补丁 |
| **P1** | 双后端与发行版自包含 | 本机 `iverilog` 消失 → 26 个 SKIP、Icarus/Regression/emulator/UVM 四步 SKIP，ALL GREEN 靠 Verilator 单后端撑；内置 `svstudio/tools/win` 缺 `bin/verilator_includer` 等 wrapper，纯净用户机只能降级 `--lint-only`；GTKWave 不可用，波形预览无端到端证据 | 装回 iverilog 并建双后端 CI 矩阵；补齐内置 Verilator wrapper 或改为运行时探测本机工具链；波形换 Surfer 或自绘 VCD 预览 |
| **P2** | 语义精度与 L1 尾巴 | `pyslang` 未装，只跑 tree-sitter best-effort；AI 真实后端可选；UVM 全量回归 opt-in（冷编约 1h29m）；占位菜单与 extract 粒度 | 装 pyslang 跑语义引用测试集（含 `pkg::name`）；清理占位；扩展 extract 粒度 |

---

## 5. 建议的下一步（有序）

1. **文档校正（最高优先、零成本）**：把 `ROADMAP.md` 改成「执行版 · 现状校正（2026-11-08）」，
   只保留现状表 + 第 4 节剩余缺口；给 `PLAN_next.md` 加 ARCHIVED 头，指向
   `PRD/DESIGN/OVERVIEW-commercial-incremental.md`。
2. **CI 闸门**：把 `python -m svstudio.selftest` / `svstudio selftest --json` 设为商用验收闸门
   （EXIT 0/1 + 三态报告），补 iverilog + Verilator 双后端矩阵。
3. **发行版**：`console=True` CLI exe；内置 Verilator 树补齐 wrapper 或改运行时工具链探测。
4. **环境补齐**：装回 iverilog、装 pyslang，把 26 个 SKIP 与语义引用测试集从「跳过」变为「真通过」。
5. **Phase D 尾巴**：占位清理、extract 粒度、Waveform 端到端、AI 后端、UVM opt-in 回归；
   云端 P1+ 保持冻结，待 L4 完全收口再评估。

---

## 6. 核对方式（可复现）

本次为只读核对，依据：

- 文档：`electric-pulse-einstein.md`、`ROADMAP.md`、`PLAN_next.md`、
  `PRD/DESIGN/OVERVIEW-commercial-incremental.md`、`INTERFACES.md`、`CHANGELOG.md`、`README.md`。
- 代码事实：`svstudio/adapters/editor.py`、`svstudio/web/vendor/monaco-vim.js`、
  `svstudio/webapp.py`、`svstudio/extensions/aichat/`、`svstudio/engine.py`、
  `svstudio/graph.py`、`svstudio/refactor.py`、`svstudio/index.py`、`svstudio/sync/local.py`、
  `svstudio/user_settings.py`、`svstudio/regress*.py`、`.github/workflows/ci.yml`、
  `benchmarks/benchmark_sv.py`、`benchmarks/benchmark_report.*`、`pyproject.toml`（`version = "0.1.0"`）。

未改动任何既有目标文档或源码。
