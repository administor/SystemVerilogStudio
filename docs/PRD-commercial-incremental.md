# 增量 PRD：SVStudio 商用化（编译 / 仿真 / 重构 三条链路可验收）

> 版本：incremental-1 · 2026-11-07 · 中文
> 编排：交付总监（齐活林）。本轮团队 `software-svstudio-commercial` 已建立、SOP 四阶段任务已立，
> 但会话内成员调度通道（Agent/SendMessage）未挂载，`Agent` 工具实测返回
> `Tool "Agent" is not available in the current environment or configuration`。
> 因此本轮由主理人按 SOP 阶段单执行体推进，**不伪造多角色产出**。所有结论均由真实命令实测取得。

---

## 1. 产品目标（一句话，可验证）

> `python -m svstudio.selftest` 连续 3 次输出 **ALL GREEN**，且报告如实标注每一步
> 的真实后端 / PASS·FAIL·SKIP / 降级原因；`svstudio selftest` CLI 与
> `uv run pytest` 全绿；编译、仿真、重构三条链路各自有**真实端到端**证据
> （可执行产物 + VCD 波形 + 重命名回滚一致）。

"商用软件程度"在本版被具体化为四条硬指标，而非形容词：

| 指标 | 可验证判据 |
|---|---|
| **诚实** | 报告写明实际使用的后端；降级（无 C++ 工具链）明确标注 `runnable=False`，绝不把"仅精化"当"编译成功" |
| **可诊断** | 失败时给出可行动信息（缺哪个二进制、需要哪个 flag、如何修复），而非 `no simulation artifact` 这类空话 |
| **确定性** | 独立 TMP 目录、不与其他进程共享 temp；连续 3 次结果逐字段一致 |
| **可验收** | 编译 / 仿真 / 重构三条链路各有真实断言（artifact、VCD、rename+undo 一致性） |

---

## 2. 用户故事

1. 作为 **芯片工程师**，我打开工程点「编译」，带 `#delay` 的 testbench 应**自动**通过（IDE 自己加 `--timing`），不需要我猜 Verilator flag。
2. 作为 **芯片工程师**，点「仿真」应真的产出 VCD；若本机缺 C++ 工具链，应明确告诉我"只能精化、无法生成可执行文件，缺什么、怎么装"，而不是先给绿灯再报一个含糊错误。
3. 作为 **重构使用者**，F2 重命名 / 提取 / 撤销应在自测试里被真实验证，而不是只有单测覆盖。
4. 作为 **交付/运维**，我跑 `svstudio selftest` 一条命令拿到可信的验收报告，报告里不会把 A 后端的失败记到 B 头上。
5. 作为 **CI 维护者**，在没有 iverilog 的机器上跑全量 pytest 应得到"SKIP（环境守卫）"而非 12 个 FAIL。

---

## 3. 现状基线（实测，2026-11-07）

### selftest：`FAILURES PRESENT`（exit 1）

| 步骤 | 结果 | 真实根因 |
|---|---|---|
| `[1] Icarus (real) simulate` | `ok=False` | iverilog 二进制全盘消失（`C:\iverilog\bin` 不存在，`shutil.which` 返回 None）。`select_simulator("iverilog")` 指定的后端不可用后被**静默换成 Verilator**，而结果未标注，于是把 Verilator 的 `%Error-NEEDTIMINGOPT`（`#delay` 缺 `--timing`）记在 iverilog 头上 → **假归因** |
| `[2] Regression` | `0/1` | `[1]` 连锁失败（`no simulation artifact`） |
| `[3] Verilator emulator` | `compile=True, shim=True, sim=False` | emulator 的 shim 内部调 `iverilog -g2012` 生成 VCD，iverilog 缺失 → 连锁 |
| `[4] Verilator (REAL)` | `ok=True` | 内置 Verilator 5.030 真编译+仿真 `hello_rt.sv`（`2 + 3 = 5`） |
| `[4.UVM]` | SKIP | 需 `SVSTUDIO_SELFTEST_UVM=1` |

### pytest：`12 failed, 294 passed, 11 skipped, 60 errors`

- `60 errors`：`TMP` 与 `--basetemp` 指向同一目录导致 WinError 32 自锁；**分离后归零**（`354 passed`）——环境噪声，非代码缺陷。
- `12 failed`：全部**硬依赖 iverilog**（8 个 `test_sim_iverilog.py` + `test_webapp_sim` + `test_run_make` + `test_lint` + `test_adapter_config_glue`），机器变更后集体变红。

### 关键代码事实

- `svstudio/adapters/sim_verilator.py:168` 已支持 `opts["timing"]`，但 selftest / regress / web 均未传。
- `sim_verilator.py:214` 在 `--binary` 因环境失败时降级 `--lint-only`，`_elaborate_only` 返回 `ok=True` 但 `artifact=""`、`elaborated=True` → **假绿灯**；随后 `suite.simulate()` 把空 artifact 交给 `simulate()`，得到 `no simulation artifact (compile first)`。
- 内置 `svstudio/tools/win/` 只有 `verilator_bin.exe + include/ + 3 DLL`，**缺 `bin/` 的 `verilator_includer` 等 wrapper**；`verilated.mk` 调 `$(PYTHON3) $(VERILATOR_ROOT)/bin/verilator_includer` → `system(make)` 返回 127。完整 Cygwin root 具备这些脚本。
- **实测可行路径**：完整 Verilator root + `timing=True` + `trace=True` 编译 `free_run_countr_tb.sv`，产出 `ctb.exe`，仿真产出 `free_run_countr.vcd`，日志 `reset:1 ... o_count:3`。

---

## 4. 需求池

| 编号 | 优先级 | 需求 | 验收标准 | 关联文件 |
|---|---|---|---|---|
| **P0-1** | P0 | 自测试**诚实化**：报告标注真实后端、PASS/FAIL/SKIP 三态、降级原因 | `run_selftest()` 结果含 `backend`/`status`/`reason`；同一后端失败不会记到另一后端名下 | `svstudio/selftest/__init__.py` |
| **P0-2** | P0 | `--timing` **自动处理** | 带 `#delay` 的 SV 在**不传任何 flag** 时也能编译通过；stage note 记录自动启用 | `svstudio/adapters/sim_verilator.py` |
| **P0-3** | P0 | 消除**假绿灯**：精化降级必须 `runnable=False` 且 `simulate()` 返回可行动失败 | 降级结果含 `runnable=False`；`SVStudio.simulate()` 不再把空 artifact 下传，错误信息包含缺失的工具链与修复建议 | `sim_verilator.py`、`svstudio/suite.py` |
| **P0-4** | P0 | 自测试**后端自适应**：以真实可用后端为主链路，iverilog 缺失明确 SKIP | iverilog 缺失时 `[1]` 为 `SKIP` 且附原因，不计 FAIL；`ALL GREEN` 仍成立且连续 3 次一致 | `svstudio/selftest/__init__.py` |
| **P0-5** | P0 | **编译 / 仿真 / 重构三条链路端到端真验收** | 编译产出 `*.exe` artifact；仿真产出 `*.vcd`；重构 `rename`+`undo` 文本一致 | `selftest/__init__.py` |
| **P0-6** | P0 | 后端选择**显式化** | `compile`/`simulate` 结果带 `requested_backend`/`actual_backend`/`backend_warning`（当二者不一致） | `svstudio/suite.py` |
| **P1-1** | P1 | pytest **环境守卫** | 无 iverilog 时相关用例 `SKIP` 而非 `FAIL`；全量 `uv run pytest` 0 failed | 5 个测试文件 |
| **P1-2** | P1 | 新增商用化回归测试 | 覆盖诚实降级、自动 timing、后端告警、selftest 三态、重构验收 | `tests/unit/test_commercial_hardening.py` |
| **P1-3** | P1 | 一键验收 CLI | `svstudio selftest` 输出报告并按结果返回 0/1 | `svstudio/cli.py` |
| **P1-4** | P1 | 契约文档同步 | `docs/INTERFACES.md` 补充 `runnable`/`backend`/`status` 语义 | `docs/INTERFACES.md` |
| **P2-1** | P2 | 冻结 exe 重建 | `--doctor` + 冒烟 200 | `dist/SVRefactorStudio.exe`（依赖本机 PyInstaller，本版列为待办） |

---

## 5. 非功能验收

- **确定性**：selftest 自管独立 temp 根，不与 pytest 或其他进程共享；连续 3 次逐字段一致。
- **错误可诊断性**：每条失败/SKIP 附 `reason`，含缺失二进制名与修复路径。
- **降级行为**：工具缺失时返回 `SKIP` 或带 `runnable=False` 的明确失败，**绝不静默假成功**。
- **跨交付面一致性**：CLI / Web IDE / LSP 共用 `SVStudio` 门面，后端标注在门面层统一注入，各交付面自动获得。
- **架构铁律**：新增能力不改主干耦合；adapter 仍经 `AdapterRegistry` 取用；GPL/LGPL 工具仅独立子进程调用。

---

## 6. 待确认问题（不阻塞本版实现）

1. 是否启用 `SVSTUDIO_SELFTEST_UVM=1` 全量 UVM 回归？冷编约 1h29m，CI 成本高 → 本版保持默认关闭。
2. iverilog 是否随发行版内置？涉及 GPL-2.0 二进制分发合规 → 本版按"缺失即 SKIP"处理，不引入二进制。
3. 内置 Verilator 树是否补齐 `bin/` wrapper 以让冻结 exe 也能 `--binary`？涉及 Cygwin 工具链依赖（纯净用户机无 g++/make/perl）→ 本版不改打包，如实标注能力边界。

---

## 7. 不在本版范围

- 新增仿真后端、UVM 语义增强、云端协同、VSCode/JetBrains 插件改版。
- 前端 UI 视觉重构、性能基准扩容。
- iverilog 二进制的安装/内置（合规 + 沙箱无网）。
