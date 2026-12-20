# 交付概览：原则 10 · 独立运行与四证闸门（2026-11-08）

> 阶段产物：`docs/PRD-standalone-delivery.md`（需求）· `docs/DESIGN-standalone-delivery.md`（设计 + T1–T6）
> 契约：`docs/INTERFACES.md §12`　证据：`deliverables/software-company/2026-11-08/`

## TL;DR

把用户新增的架构原则「**多平台独立运行 · 依赖自包含**」冻结成可验证契约，并把
「每次输出必须给出独立软件 + 测试通过 + SV 波形 + 仿真 log」做成一条一键闸门。
本次交付**按新原则实证**：`scripts/verify_delivery.py` 返回 `RESULT: PASS / EXIT=0`，
四证与 sha256 全部落盘。

## 原则 10（新增，用户硬约束）

| 条款 | 内容 |
|---|---|
| 10.1 自足启动 | Windows / Linux / macOS 上无需系统级 Python 包或系统级 EDA 工具即可启动核心能力 |
| 10.2 依赖归位 | 构建 / 自测 / 验收依赖全部在开发目录下；可选工具只落 `svstudio/tools/<platform>/`，禁止靠开发机全局 PATH 验收 |
| 10.3 可选工具降级 | 外部 EDA 工具经 `AdapterRegistry` 真实探测，缺失即 `SKIP` / `runnable=False`；GPL/LGPL 仍只独立子进程调用 |
| 10.4 每次交付四证 | 独立软件 + 测试通过 + SV 波形 + 仿真 log，缺一不算交付 |

## 验收结果

| 验收项 | 结果 |
|---|---|
| 四证闸门 `verify_delivery.py` | **PASS / EXIT=0**；standalone / tests / selftest / waveform / log 全 PASS |
| 全量 pytest | **379 passed / 26 skipped / 2 deselected / 0 failed**（含新增 14 个契约测试） |
| `run_selftest()` | **ALL GREEN**（3 passed / 0 failed / 4 skipped，active=verilator） |
| 独立软件 | `dist/SVRefactorStudio.exe` **42,057,481 B**（本轮重建）；`--version` → `SV Studio 0.1.0` |
| 打包自检 | `inspect_bundle.py` **PASS**，920 entries（web / tools.toml / extensions / UVM 三套 / grammar / 新增 tools README） |
| 依赖归位 | `dependency_manifest()`：`all_required_inside=True`，7 项全部在开发目录内 |
| SV 波形 | `free_run_countr.vcd` — 真仿真产出，24 信号 / 500 时间单位 / 1ps；离线 HTML + 独立 SVG 已生成，零外链 |
| 仿真 log | `free_run_countr.log` — 8,653 B，含完整 `make/g++` 编译记录、54 行 testbench 计数序列、`$finish at 505ps` |
| 报告完整性 | `delivery-report.json` 中 5 项 sha256 与磁盘文件**逐字节复核一致** |

波形不是示意图：`ctb.exe` 由 Verilator 5.030 真编译出来，仿真打印
`reset: 0, i_data: 1, o_count: 4 … 247` 并在 505ps 正常 `$finish`。

## 关键决策

1. **Contract-First**：先冻结 `INTERFACES.md §12`（四条条款 + 三个 API 签名 + 报告 schema），再写实现与契约测试。
2. **依赖解析复用 `svstudio/resources.py`** 这一唯一入口，只追加纯函数，不改任何既有 helper 语义；不新建第二个真相源。
3. **波形渲染纯标准库**：VCD → SVG/HTML，不引入 GTKWave / CDN / JS 库；HTML 内连 `http://` 都不含，可离线双击打开。渲染器不 import 任何 IDE 主干模块，可独立复用。
4. **闸门只消费既有契约**：`SVStudio.simulate()` 的 `data["waveform"]` / `data["log"]` / `data["stages"]` 直接取证据，不重写仿真逻辑、不改主干。
5. **工作目录固定在交付目录内**（`work/`），不碰系统 Temp；pytest 的 `TMP`/`TEMP` 与 `--basetemp` 严格分离。
6. **诚实边界**：波形与 log 两项**禁止 SKIP**；本机有完整 Cygwin Verilator root，必须真编译真仿真。iverilog / GTKWave 缺失只登记为可选工具降级，不掩盖四证结果。
7. **合规不变**：发行版只自包含 Python 运行时与宽松许可资源；GPL/LGPL EDA 二进制不随包分发，运行时经 adapter 探测。

## 文件清单

**新建**
- `docs/PRD-standalone-delivery.md`、`docs/DESIGN-standalone-delivery.md`、`docs/OVERVIEW-standalone-delivery.md`
- `svstudio/waveform.py`（VCD 解析 + SVG/HTML 渲染，纯标准库）
- `svstudio/tools/README.md`（三平台依赖布局 / 许可证 / 已知缺口）
- `scripts/verify_delivery.py`（一键四证闸门）
- `tests/unit/test_standalone_delivery.py`（14 个纯内存契约测试）
- `deliverables/software-company/2026-11-08/`（9 个证据文件 + `work/` 构建沙箱）

**修改**
- `svstudio/resources.py`：`dev_root()` / `platform_key()` / `tools_dir()` / `dependency_manifest()`
- `docs/INTERFACES.md`（§12）、`docs/ROADMAP.md`（§5 原则 10 + 快照标注）、`docs/PLAN_next.md`（ARCHIVED）、`docs/GOALS-REVIEW-2026-11-08.md`、`CHANGELOG.md`、`.gitignore`（交付目录白名单）
- `.workbuddy/memory/MEMORY.md`（跨批次铁律）
- `dist/SVRefactorStudio.exe`（重建）

## 已知限制（如实登记）

- 冻结的单文件 **GUI** exe（`console=False`）在这台 Windows + Cygwin 主机上无法驱动 Verilator 内部
  `system(make ...)`（返回 127），因此 `SVRefactorStudio.exe --selftest` 仍会在 compile/simulate 报 FAIL。
  本轮四证验收走**源码 CLI 闸门**；冻结版 IDE / `--doctor` / 重构能力不受影响。若要消除，应单独构建 `console=True` CLI 版 exe。
- `svstudio/tools/win/` 缺 `bin/verilator_includer` 等 wrapper；`linux/` / `darwin/` 目前只有 README。
  本轮不复制 Cygwin 二进制（体积 + GPL/LGPL 分发合规需单独评审）。
- iverilog / vvp / GTKWave 本机缺失 → 26 个 pytest SKIP、selftest 4 项 SKIP；已由环境守卫与三态报告如实处理。
- PyInstaller 不支持交叉编译，本轮只产出 Windows 独立软件；Linux / macOS 需各自构建机跑同一条闸门。

## 下一步建议

1. 把 `python scripts/verify_delivery.py` 设为**每次交付的强制闸门**（CI 里按 EXIT 0/1 卡住发布）。
2. 单独构建 `console=True` 的 CLI 版 exe，让冻结发行物也能真跑编译/仿真。
3. 在 Linux / macOS 构建机上填充 `svstudio/tools/<platform>/` 并跑同一闸门，验证原则 10.1 的三平台覆盖。
4. 装回 iverilog + pyslang，把 26 个 SKIP 与语义精度测试从"跳过"变成"真通过"。
5. 后续新增能力继续走 adapter / extension，契约变更先更 `INTERFACES.md`。
