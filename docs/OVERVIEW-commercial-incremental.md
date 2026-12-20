# 交付概览：SVStudio 商用化增量（2026-11-07）

> 阶段产物：`docs/PRD-commercial-incremental.md`（需求）· `docs/DESIGN-commercial-incremental.md`（设计 + 任务分解 T1–T8）

## TL;DR

把「编译 / 仿真 / 重构」三条链做成**可验证、可诊断、不造假**的商用链路。本版不是新增功能（三条链已有实现），而是消除假绿灯、假归因与不可诊断的降级，并用真实端到端证据验收。

## 验收结果

| 验收项 | 结果 |
|---|---|
| 全量 pytest（最终状态） | **365 passed, 26 skipped, 2 deselected, 0 failed**（EXIT=0；基线为 12 failed） |
| `python -m svstudio.selftest` × 3 | 每次 `ALL GREEN` / `3 passed, 0 failed, 4 skipped` / EXIT=0，三次结果一致 |
| `svstudio selftest --json` | EXIT=0，`all_green=True`，三条链全 PASS |
| 编译链 | 真 Verilator `--binary` → `ctb.exe`；独立第二证据 `hello_rt.exe` |
| 仿真链 | 真 VCD `free_run_countr.vcd` + 仿真日志 |
| 重构链 | rename / undo / scoped rename / extract 四项全 PASS（沙箱内字节级回滚校验） |
| 冻结 exe | `dist/SVRefactorStudio.exe` 42,044,274 B；`--version`、`--doctor`、`inspect_bundle.py` 全 PASS |
| 打包闸门 | 40.1 MB / 919 entries，web、tools.toml、extensions、三套 UVM、tree-sitter 全在 |

报告如实标注：`iverilog=False / verilator=True / full_build=True / active=verilator`；Icarus、Regression、emulator、UVM 四项明确 `SKIP` 并各带原因，不计失败。

## 关键决策

1. **自动 `--timing` 采用错误驱动的一次性重试**（检测到 `NEEDTIMINGOPT` 才加 flag），不改无延时设计的语义；用户显式传 `timing` 时完全尊重。重试时原地修改 cmd，stage 日志始终记录真实执行过的命令。
2. **降级结果保留 `ok=True` 但强制 `runnable=False`**，保持既有「编译 = 精化通过」语义与 354+ 单测兼容；`SVStudio.simulate()` 在 `runnable=False` 时短路并返回带修复建议的失败，不再把空 artifact 下传。
3. **后端标注放在门面层**（`compile` / `simulate`）：`requested_backend` / `actual_backend` / `backend_warning`，所有交付面自动获得，杜绝把 Verilator 的失败归因给 Icarus。
4. **自测试三态** PASS / FAIL / SKIP；`ALL GREEN` 要求零 FAIL **且** compile / simulate / refactor 三条链各有真实证据（全 SKIP 不算绿灯）。
5. **降级原因写进 `stages[].note`**（含第一次 `--binary` 的真实 stderr `cause:`），不再只说「已降级」；新增 `env_diag` 环境快照便于定位主机差异。
6. **冻结发行版也能自测**：`--selftest` / `--selftest-json` + 5 个最小 fixture 打包 + 报告落盘 `svstudio-selftest.json`。

## 文件清单

**新建**
- `docs/PRD-commercial-incremental.md`、`docs/DESIGN-commercial-incremental.md`、`docs/OVERVIEW-commercial-incremental.md`
- `tests/unit/test_commercial_hardening.py`（14 个纯 mock 契约测试，无需外部 EDA 工具）

**修改**
- 核心：`svstudio/adapters/sim_verilator.py`、`svstudio/suite.py`、`svstudio/selftest/__init__.py`、`svstudio/cli.py`
- 打包：`packaging/pyinstaller/studio_main.py`、`packaging/pyinstaller/studio.spec`、`dist/SVRefactorStudio.exe`（重建）
- 契约/记录：`docs/INTERFACES.md`、`CHANGELOG.md`、`.gitignore`
- 测试守卫：`test_sim_iverilog.py`、`test_webapp_sim.py`、`test_run_make.py`、`test_lint.py`、`test_adapter_config_glue.py`

## 已知限制（如实登记）

冻结的单文件 GUI 构建（`console=False`）在这台 Windows + Cygwin 主机上无法驱动 Cygwin 版 Verilator 内部的 `system(make ...)`：返回 127（`V3Os.cpp:471`），适配器按契约诚实降级到 `--lint-only`，因此 `SVRefactorStudio.exe --selftest` 会在 compile / simulate 两条链报 FAIL。`PATH`、`VERILATOR_ROOT`、解析出的 binary 与源码 checkout 逐项一致；已排除环境变量漂移（源码模拟 frozen 环境仍 PASS）、stdin 无效（`< /dev/null` 无效）、无控制台（`AllocConsole()` 无效）。根因是 GUI 子系统父进程。完整编译+仿真验收入口为 `python -m svstudio.selftest` 或 `svstudio selftest`；冻结版 IDE、`--doctor`、重构能力不受影响。

## 下一步建议

1. 用 `python -m svstudio.selftest` 作为 CI 的商用验收闸门（EXIT 0/1 + `--json` 结构化报告）。
2. 若要消除上述 GUI 限制，单独构建一个 `console=True` 的 CLI 版 exe，而不是继续在主 GUI 入口打补丁。
3. 在装有 Icarus Verilog 的机器上再跑一次全量 pytest，验证 26 个 SKIP 中的 iverilog 用例（本机无 iverilog）。
4. UVM 全量回归保持 opt-in（`SVSTUDIO_SELFTEST_UVM=1`），冷编约 1h29m。
5. 后续新增能力继续走 adapter / extension 注册，不改主干，契约变更先更新 `docs/INTERFACES.md`。
