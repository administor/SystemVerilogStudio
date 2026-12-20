# 增量设计：独立运行契约 / 波形渲染 / 交付闸门

> 版本：incremental-2 · 2026-11-08
> 上游：`docs/PRD-standalone-delivery.md`。本文件含契约、文件清单、有序任务 T1–T6 与一致性检查清单。

---

## 1. 原则 10 的四条可测条款（冻结进 `INTERFACES.md §12`）

| 条款 | 内容 | 判定方式 |
|---|---|---|
| **10.1 自足启动** | 核心能力（重构 / LSP / CLI / Web IDE / 波形预览）不依赖系统级 Python 包或系统级 EDA 工具即可启动 | 冻结包 `--version` / `--doctor` / Web 200；portable 目录自检 |
| **10.2 依赖归位** | 构建、自测、验收所需资源全部位于开发目录 `svstudio/`（冻结后 `sys._MEIPASS/svstudio/`）；`tools/<platform>/` 是唯一可选外部工具落点 | `dependency_manifest()` 每项 `inside_dev_root=True`；禁止硬编码开发机绝对路径 |
| **10.3 可选工具降级** | 外部 EDA 工具经 `AdapterRegistry` 真实探测；缺失即 `SKIP` / `runnable=False`，核心能力不受影响 | 契约测试 + selftest 三态报告 |
| **10.4 每次交付四证** | 独立软件、测试通过、SV 波形、仿真 log，缺一不算交付 | `verify_delivery.py` EXIT 0/1 + JSON 报告 |

> 与既有铁律的关系：10.2 说的是**开发/验收依赖归位**，不推翻"GPL/LGPL 二进制不随发行版分发"的合规约束；
> 发行版只自包含 Python 运行时与宽松许可资源，可选 EDA 工具经 adapter 在运行时探测。

---

## 2. 实现方案与关键决策

### 2.1 依赖解析：扩展既有唯一入口，不新建第二个真相源

`svstudio/resources.py` 已经是"源码 checkout vs 冻结 exe"的唯一解析点。本版只加三个纯函数，
**不改动任何现有 helper 的语义**：

```python
def dev_root() -> str:                       # _MEIPASS 优先，否则包父目录
def platform_key() -> str:                   # win | linux | darwin
def tools_dir(platform: Optional[str]=None) -> str:   # <dev_root>/svstudio/tools/<key>
def dependency_manifest() -> dict:           # 每项 {name, path, inside_dev_root, present, kind, required}
```

- `inside_dev_root` 用 `os.path.commonpath` 判定，拒绝"恰好落在开发机上"的假自包含。
- manifest 覆盖：web assets、tools.toml、extensions、UVM、tree-sitter grammar、selftest fixtures、
  z3、`tools/<platform>/`；每项带 `required` 与 `kind`（`bundled` / `optional-tool`）。
- 平台目录命名统一为 `win` / `linux` / `darwin`；历史 `windows/` 目录保留但标记为 legacy，
  在 README 中说明，不做破坏性删除。

### 2.2 波形渲染：纯标准库 VCD → 自包含 SVG/HTML

新增 `svstudio/waveform.py`，**不引入任何第三方包**（GTKWave 不可用、也不能要求用户装它）：

- `parse_vcd(text) -> VcdTrace`：解析 `$timescale`、`$scope`/`$upscope`、`$var`（标量 + 矢量）、
  `$dumpvars`、`#<time>`、`0!` / `1!` / `x!` / `z!` / `b1010 <id>`；记录每个信号的
  `[(time, value)]` 变化点，保留 `x/z` 未知态。
- `render_svg(trace, ...) -> str`：每个信号一行，时间轴横向；0/1 画阶梯，bus 画区间并标值，
  x/z 用斜纹/文字标注；输出纯 SVG，无 `<script>`、无外链。
- `render_html(trace, title) -> str`：把 SVG 内嵌进一个离线 HTML（内联 CSS），
  双击即可看波形；这同时满足 10.1「无 GTKWave 也能看波形」。
- `render_file(vcd_path, out_html)` 便捷入口；交付闸门调用它。

**决策**：不做交互式缩放/游标（属于 Phase D 打磨），本版只求"波形可看、可留档、零依赖"。

### 2.3 交付闸门：`scripts/verify_delivery.py`

一条命令，五步，全部写进 `deliverables/software-company/<date>/`：

```
[1] standalone  -> 独立软件存在 + --version 冒烟（可选 --build 重建）
[2] tests       -> 全量 pytest（TMP/TEMP 与 basetemp 分离）
[3] selftest    -> python -m svstudio.selftest，读 summary.all_green
[4] waveform    -> 真编译+真仿真 free_run_countr_tb.sv -> VCD + log + 波形 HTML/SVG
[5] report      -> delivery-report.json（每证 status/path/sha256/reason）+ README.md
```

- 工作目录固定在交付目录下（`work/`），**不用系统 Temp**，符合 10.2 与既有 pytest 铁律。
- `[4]` 直接复用 `SVStudio` 门面 + `selftest._real_verilator_target()` 解析出的真实后端，
  从 `res.data["waveform"]` / `res.data["log"]` / `res.data["stages"]` 取证据；不重写仿真逻辑。
- 四证判定函数 `evaluate(report) -> (ok, reasons)` 为纯函数，便于单测；
  **波形与 log 不得 SKIP**（本机具备完整 Verilator root，必须真产出）。
- CLI：`--out`、`--build`、`--skip-pytest`、`--json`；EXIT 0 仅当四证齐全。

### 2.4 文档与记忆

`docs/INTERFACES.md` 新增 §12（契约，权威）；`docs/ROADMAP.md` 原则章节加第 10 条并给历史核账表加"快照"标注；
`docs/GOALS-REVIEW-2026-11-08.md` 原则层同步；`CHANGELOG.md` 补 `[Unreleased]`；
工作区 `MEMORY.md` 追加跨批次铁律；`svstudio/tools/README.md` 写清平台布局与许可证。

---

## 3. 文件清单

**新建**
- `docs/PRD-standalone-delivery.md`、`docs/DESIGN-standalone-delivery.md`、`docs/OVERVIEW-standalone-delivery.md`
- `svstudio/waveform.py`、`svstudio/tools/README.md`
- `scripts/verify_delivery.py`
- `tests/unit/test_standalone_delivery.py`
- `deliverables/software-company/2026-11-08/`（运行产物：VCD / log / 波形 HTML+SVG / JSON 报告）

**修改**
- `svstudio/resources.py`（加 4 个纯函数，不改既有语义）
- `docs/INTERFACES.md`（§12）、`docs/ROADMAP.md`、`docs/GOALS-REVIEW-2026-11-08.md`、`CHANGELOG.md`
- `.workbuddy/memory/MEMORY.md`、`dist/SVRefactorStudio.exe`（重建）

**不改**
- `studio.spec`：已 `collect_submodules("svstudio")` 且整目录打包 `svstudio/tools/`，新模块与 README 自动进包。
- `suite.py` / `sim_verilator.py` / `selftest/__init__.py`：闸门只消费既有契约，不修改主干。

---

## 4. 依赖与调用流程

```mermaid
flowchart LR
  A[verify_delivery.py] --> B[resources.dependency_manifest]
  A --> C[pytest / selftest]
  A --> D[SVStudio.simulate]
  D --> E[VerilatorSimulatorAdapter]
  E --> F[artifact exe + VCD + log]
  F --> G[waveform.parse_vcd]
  G --> H[render_svg / render_html]
  H --> I[delivery-report.json + README]
```

单一方向依赖：脚本 → 既有公共 API（`resources` / `SVStudio` / `waveform`）→ 适配器；
波形渲染器不 import 任何 IDE 主干模块，可独立复用（架构五底线之"可复用"）。

---

## 5. 有序任务列表（含依赖）

| 任务 | 内容 | 依赖 |
|---|---|---|
| **T1** | 原则 10 写入 `INTERFACES.md §12` + ROADMAP / GOALS-REVIEW / MEMORY / CHANGELOG | 无（Contract-First，先做） |
| **T2** | `resources.py` 加 `dev_root` / `platform_key` / `tools_dir` / `dependency_manifest`；写 `tools/README.md` | T1 |
| **T3** | `svstudio/waveform.py`：VCD 解析 + SVG/HTML 渲染（纯标准库） | T1 |
| **T4** | `scripts/verify_delivery.py`：五步闸门 + JSON 报告 + EXIT 判定 | T2, T3 |
| **T5** | `tests/unit/test_standalone_delivery.py`：纯 mock 契约测试 | T2, T3, T4 |
| **T6** | QA：全量 pytest、selftest、重建 exe + 冒烟、真跑波形/log、交付概览 | T5 |

---

## 6. 共享知识（跨文件约定）

- 平台 key 只用 `win` / `linux` / `darwin`；`sys.platform` 映射集中在 `platform_key()`。
- 所有路径用 `os.path` / `pathlib`，Windows 与 POSIX 都走同一套；禁止字符串拼盘符。
- 交付报告字段统一小写 snake_case：`status` ∈ `PASS|FAIL|SKIP`，`path` 为相对交付目录的路径，
  `sha256` 为空表示无文件产物，`reason` 在 FAIL/SKIP 时必填。
- VCD 解析结果 `VcdTrace.signals` 是 `list[Signal]`，`Signal.changes` 是 `list[(int, str)]`（时间升序、去重）。
- 生成的 HTML 不得含 `http://` / `https://` / `<script src=`，否则视为破坏"零外部依赖"条款。

---

## 7. 全局一致性审查清单（工程师 IS_PASS 前逐条勾）

1. 契约先行：`INTERFACES.md §12` 已落，代码字段与契约逐字一致。
2. 新模块没有硬编码开发机绝对路径（`C:/cygwin64` 只允许出现在 selftest 既有后端解析里）。
3. `resources.py` 既有 helper 语义未变（UVM 回退、冻结解析）。
4. 闸门不修改主干；新增能力未绕过 `AdapterRegistry` / `SVStudio` 门面。
5. 波形 HTML 离线可开、无外链；SVG 在浅色/深色背景均可读。
6. 所有新文件可 `py_compile`；全量 pytest 0 failed；selftest 仍 ALL GREEN。
7. 冻结 exe 重建后 `--version` / `--doctor` / `inspect_bundle.py` 通过。
8. 四证产物真实落盘且 JSON 中 sha256 与文件一致。

---

## 8. 待明确事项

- 冻结 GUI exe 的 Cygwin `--binary` 限制（上一版已查清：`console=False` 父进程 → `system(make)` 127）
  本版不改；闸门 `[4]` 用源码 CLI 真跑，报告里如实登记该限制。
- 是否在未来单独出 `console=True` CLI 版 exe，属后续决策。
