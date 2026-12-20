# 增量 PRD：多平台独立运行 · 依赖自包含 · 交付四证

> 版本：incremental-2 · 2026-11-08 · 中文
> 编排：交付总监（齐活林）。本轮团队 `software-svstudio-standalone` 已建立、SOP 五阶段任务已立，
> 但会话内成员调度通道未挂载，`Agent` 工具实测返回
> `Tool "Agent" is not available in the current environment or configuration`。
> 因此本轮由主理人按 SOP 阶段与质量关卡单执行体推进，**不伪造多角色产出**；所有结论均由真实命令实测取得。

---

## 1. 产品目标（一句话，可验证）

> 在架构原则层新增第 10 条「**多平台独立运行 · 依赖自包含**」：软件在 Windows / Linux / macOS 上
> 无需系统级安装即可启动核心能力，构建与验收所需依赖全部位于开发目录下；
> 并且**每一次交付**都必须同时给出四证 ——
> ①可独立运行的软件、②测试用例通过、③SystemVerilog 用例的波形、④仿真 log。

本版把"独立运行"从形容词拆成四条可测判据：

| 判据 | 可验证判据 |
|---|---|
| **自足启动** | 冻结包 / portable 目录在无项目 venv、无全局 pip 包的机器上能 `--version`、`--doctor`、开 Web IDE |
| **依赖归位** | 依赖清单中每一项的解析路径都落在开发目录（源码 `svstudio/` 或冻结 `sys._MEIPASS`）内；验收不依赖开发机全局 PATH |
| **多平台** | 同一份 spec / 同一套 `tools/<platform>/` 布局可在 win / linux / darwin 各自构建；缺失平台工具时明确降级而非崩溃 |
| **四证齐全** | `scripts/verify_delivery.py` 一次运行产出 exe 冒烟 + pytest 报告 + selftest 报告 + VCD + log + 波形可视化，EXIT=0 |

---

## 2. 用户故事

1. 作为 **芯片工程师**，我在一台干净的 Windows 机器上解压发行物，不装 Python、不装 GTKWave，也能打开 IDE 并查看仿真波形。
2. 作为 **交付/运维**，我跑一条 `python scripts/verify_delivery.py` 就拿到"这次交付到底合不合格"的结构化报告，缺任何一证返回非 0。
3. 作为 **CI 维护者**，Linux / macOS 构建机上用同一套布局与同一条闸门命令验收，不依赖某台开发机的私有路径。
4. 作为 **验证工程师**，我要能直接看到 SV 测试用例的**波形图**和**仿真日志原文**，而不只是"PASS"两个字。
5. 作为 **架构师**，新增能力仍走 adapter / extension 与 `resources.py` 单一资源入口，不改主干耦合。

---

## 3. 现状基线（实测，2026-11-08）

| 项 | 实测结果 |
|---|---|
| 独立软件 | `dist/SVRefactorStudio.exe` 42,044,274 B（2026-11-07 构建）；`dist/SVStudio-portable/` 含 exe + tools.toml + z3.exe + 启动脚本 |
| 打包自包含 | `studio.spec` 已打包 `svstudio/web`、`tools.toml`、extensions、`svstudio/tools/` 全目录、UVM 三套、tree-sitter grammar、z3、5 个 selftest fixture；`inspect_bundle.py` 上一版 PASS |
| 跨平台骨架 | `studio.spec` 有 win / darwin / linux 三分支；`svstudio/tools/{win,linux,darwin,windows}/` 已建，但 linux/darwin/windows **只有 README.txt** |
| 内置 Verilator 树 | `svstudio/tools/win/` 有 `verilator_bin.exe` + `include/` + 3 个 Cygwin DLL，**缺 `bin/verilator_includer` 等 wrapper** → 冻结版 `--binary` 降级 `--lint-only` |
| 外部工具 | `iverilog`/`vvp`/`gtkwave` 均 MISSING；完整 Cygwin Verilator root 可用（含 wrapper、make/g++） |
| 波形能力 | 适配器已产出 VCD 路径；**没有任何波形渲染器**，用户看不到波形（GTKWave 不可用） |
| 波形/log 落点 | `SVStudio.simulate()` 返回 `data["waveform"]` / `data["log"]` / `data["stages"]`，但 selftest 在临时 sandbox 内运行，产物随 sandbox 消失，未作为交付物落盘 |
| 交付闸门 | 无。上次交付靠人工逐条跑命令，没有一键 EXIT 0/1 的判定 |
| 原则层 | 9 条核心开发原则 + 架构五底线，**没有"独立运行 / 依赖归位"这一条** |

---

## 4. 需求池

| 编号 | 优先级 | 需求 | 验收标准 | 关联文件 |
|---|---|---|---|---|
| **P0-1** | P0 | 原则层新增第 10 条并冻结为契约 | `docs/INTERFACES.md` 新章节含 4 条可测条款；`ROADMAP.md`、`GOALS-REVIEW`、`MEMORY.md` 同步 | `docs/*`、`MEMORY.md` |
| **P0-2** | P0 | 依赖清单与自包含解析 | `svstudio.resources` 提供 `dev_root()` / `tools_dir(platform)` / `dependency_manifest()`；返回项路径全部在开发目录内；`svstudio/tools/README.md` 写明各平台布局与许可证 | `svstudio/resources.py`、`svstudio/tools/README.md` |
| **P0-3** | P0 | 纯标准库 VCD 波形渲染器 | 解析 `$var`/`#time`/标量/矢量，输出**零外部依赖**的 HTML/SVG 波形图；不引用任何 CDN/外部脚本 | `svstudio/waveform.py` |
| **P0-4** | P0 | 一键交付闸门 | `scripts/verify_delivery.py` 依次验四证，产出 JSON 报告；缺一证 EXIT=1；`--out` 可指定交付目录 | `scripts/verify_delivery.py` |
| **P0-5** | P0 | SV 用例波形 + log 作为交付物落盘 | 真编译真仿真 `free_run_countr_tb.sv` → `*.vcd` + `*.log` + 波形 HTML/SVG 落到交付目录，不在系统 Temp 里消失 | 交付闸门 |
| **P1-1** | P1 | 每次交付重建独立软件 | 本轮重建 `dist/SVRefactorStudio.exe` 并 `--version` / `--doctor` / `inspect_bundle.py` 冒烟 | `dist/`、packaging |
| **P1-2** | P1 | 契约单测 | 纯 mock / 内存 fixture 覆盖 VCD 解析、HTML 自包含、依赖归位、四证判定 | `tests/unit/test_standalone_delivery.py` |
| **P1-3** | P1 | 全量回归不退化 | 全量 pytest 0 failed；`python -m svstudio.selftest` ALL GREEN | 既有测试 |
| **P2-1** | P2 | 文档真相源校正 | 顺带把 `ROADMAP.md`/`PLAN_next.md` 的历史状态标注为快照/归档 | `docs/*` |

---

## 5. 非功能验收

- **零外部依赖**：波形渲染与依赖探测只用 Python 标准库；生成的 HTML 可离线双击打开。
- **确定性**：交付闸门自管项目内工作目录，不与其他进程共享 temp；`TMP`/`TEMP` 与 pytest `--basetemp` 分离。
- **诚实降级**：无 iverilog / 无 GTKWave / 无 C++ 工具链时，闸门对应项标 `SKIP` 并写原因；但**波形与 log 两项不得 SKIP**（本机有完整 Verilator root，必须真产出）。
- **架构铁律**：新能力不改主干耦合；依赖解析统一走 `svstudio.resources`；GPL/LGPL 工具仍仅独立子进程调用，不静态链接 / 内联源码。
- **多平台**：代码不得硬编码 `C:/...` 开发机路径；平台差异经 `platform_key()` 与 `tools/<platform>/` 表达。
- **可验收**：报告 JSON 含每证 `status` / `path` / `sha256` / `reason`，便于 CI 复核。

---

## 6. 待确认问题（不阻塞本版）

1. 是否把完整 Cygwin 工具链（make/g++/perl + DLL）复制进 `svstudio/tools/win/` 让冻结 exe 也能 `--binary`？体积与 GPL/LGPL 分发合规需单独评审 → 本版**不复制二进制**，只补齐布局说明与探测，如实标注为已知限制。
2. Linux / macOS 构建产物本轮无法在 Windows 主机交叉编译（PyInstaller 不支持）→ 本版交付 Windows 独立软件 + 跨平台闸门/布局，其他平台留待各自构建机验收。
3. iverilog 是否随发行版内置（GPL-2.0 二进制分发合规）→ 维持"缺失即 SKIP"，不引入。

---

## 7. 不在本版范围

- 云端协同 P1+、AI 模型后端接入、UVM 全量回归（冷编约 1h29m）。
- 前端 UI 视觉重构、百万行后台索引。
- 真正的三平台 CI 流水线搭建（需要三台构建机）。
