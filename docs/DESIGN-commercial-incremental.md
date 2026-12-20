# 增量系统设计 + 任务分解：SVStudio 商用化

> 对应 PRD：`docs/PRD-commercial-incremental.md` · 2026-11-07
> 编排说明同 PRD：成员调度通道不可用，主理人按 SOP 阶段单执行体推进。

---

## 1. 实现方案总览

不改主干耦合，遵守架构总纲（adapter 经 `AdapterRegistry` 取用、GPL/LGPL 仅独立子进程调用）。
核心思路：**把"诚实"做成契约字段，把"自适应"做成 selftest 的编排，把"能力边界"写进报告**。

```
                  selftest (编排层，新增 backends 探测)
                        │
        ┌───────────────┼────────────────┐
        │               │                │
   编译链路          仿真链路         重构链路
   Verilator         Verilator        SVEngine
   (timing 自动)     (VCD 断言)       (rename+undo)
        │               │                │
        └────── SVStudio 门面 (backend 标注) ───┘
                        │
        AdapterRegistry → VerilatorSimulatorAdapter
                        │
              ┌─────────┴─────────┐
         --binary 真构建      --lint-only 降级
         runnable=True         runnable=False
```

### 关键设计决策

| 决策 | 理由 |
|---|---|
| `--timing` 用**错误驱动的自动重试**（检测到 `NEEDTIMINGOPT` 后加 flag 重跑一次），而非无脑常加 | 常加 `--timing` 会改变所有工程的语义与性能；仅在设计真的含延时控制时启用，且用户显式传 `timing` 时完全尊重 |
| 降级结果保留 `ok=True` 但强制 `runnable=False` | 保持既有"编译 = 精化通过"的语义与 354 个通过的单测兼容；新增字段让调用方能区分"可仿真/仅精化"，避免破坏契约 |
| `SVStudio.simulate()` 在 `runnable=False` 时**短路**并返回可行动失败 | 不再把空 artifact 下传给 `simulate()` 得到 `no simulation artifact` 空话；错误信息含缺失工具链与修复建议 |
| 后端标注放在**门面层**（`compile`/`simulate`），不改 adapter | 所有交付面（CLI/Web/LSP）自动获得，符合"同一能力、多交付面、同一结果" |
| selftest 以**实测可用后端**为主链路，iverilog 缺失即 `SKIP` | 消除假归因；`ALL GREEN` 只要求已尝试的步骤通过，SKIP 明确列出但不计失败 |
| selftest 自管独立 temp 根 | 消除与 pytest 并行时的 temp 耦合（首次/二次结果不一致的真因） |

---

## 2. 数据结构 / 接口契约（变更项）

### `ToolResult.data` 新增字段（编译结果）

| 字段 | 类型 | 语义 |
|---|---|---|
| `runnable` | `bool` | `True` = 生成了可执行仿真产物；`False` = 仅精化（`--lint-only`），**不可仿真** |
| `elaborated` | `bool` | 既有字段：是否走了精化路径 |
| `auto_timing` | `bool` | 是否因 `NEEDTIMINGOPT` 自动启用 `--timing` |
| `requested_backend` | `str` | 调用方 pin 的后端（空串=未 pin） |
| `actual_backend` | `str` | 实际执行的后端 `name` |
| `backend_warning` | `str` | 二者不一致时的显式告警；一致时为空 |

### `run_selftest()` 结果（兼容既有键，新增键）

```python
{
  "backends": {"iverilog": bool, "verilator": bool, "verilator_full_build": bool,
               "active": str, "note": str},
  "iverilog":   {"status": "PASS|FAIL|SKIP", "ok": bool, "backend": str,
                 "reason": str, ...},          # 保留 log_lines/waveform/errors
  "regress":    {...},                          # 保留 total/passed/failed/results
  "verilator_emu": {...},                       # 保留 compile_ok/shim/sim_ok
  "real_verilator": {...},                      # 保留 attempted/ok/detail
  "real_verilator_uvm": {...},                  # 保留
  "refactor":   {"status", "ok", "rename_ok", "undo_ok",
                 "scoped_rename_ok", "extract_ok", "reason"},
  "summary":    {"passed": int, "failed": int, "skipped": int,
                 "all_green": bool, "chains": {"compile":..., "simulate":..., "refactor":...}},
}
```

`status` 三态语义：
- `PASS` — 已尝试且通过
- `FAIL` — 已尝试且失败（必须带 `reason`）
- `SKIP` — 依赖的后端不可用；**不计入失败**，但必须在报告中显式列出

---

## 3. 文件清单（相对 `SystemVerilogStudio/`）

| 文件 | 动作 | 说明 |
|---|---|---|
| `svstudio/adapters/sim_verilator.py` | 改 | `_NEED_TIMING_RE` + 自动重试 helper；`runnable`/`auto_timing` 字段 |
| `svstudio/suite.py` | 改 | `compile`/`simulate` 注入 backend 标注；`simulate` 对 `runnable=False` 短路 |
| `svstudio/selftest/__init__.py` | 改 | 后端探测、三态报告、重构链路、独立 temp 根、`ALL GREEN` 重定义 |
| `svstudio/cli.py` | 改 | 新增 `selftest` 子命令 |
| `tests/unit/test_commercial_hardening.py` | 新 | 商用化回归测试（mock，无外部工具依赖） |
| `tests/unit/test_sim_iverilog.py` | 改 | 模块级 `pytestmark` 环境守卫 |
| `tests/unit/test_webapp_sim.py` | 改 | 同上 |
| `tests/unit/test_run_make.py` | 改 | 同上 |
| `tests/unit/test_lint.py` | 改 | emulator 依赖 iverilog 的用例加守卫 |
| `tests/unit/test_adapter_config_glue.py` | 改 | `/api/simulators` 断言改为"与真实探测一致"而非硬编码 iverilog 必在 |
| `docs/INTERFACES.md` | 改 | 补充字段契约 |
| `docs/PRD-commercial-incremental.md` | 新 | 阶段 1 产物 |
| `docs/DESIGN-commercial-incremental.md` | 新 | 本文件（阶段 2 产物） |
| `CHANGELOG.md` | 改 | Unreleased 记录 |

---

## 4. 有序任务列表（实现顺序 + 依赖）

| # | 任务 | 依赖 | 验收 |
|---|---|---|---|
| T1 | `sim_verilator.py`：自动 timing + `runnable` 字段 | — | 带 `#delay` 的 SV 不传 flag 也编译通过；降级结果 `runnable=False` |
| T2 | `suite.py`：backend 标注 + `runnable=False` 短路 | T1 | 请求 iverilog 却用 Verilator 时结果带 `backend_warning`；simulate 不再报空 artifact |
| T3 | `selftest/__init__.py`：三态 + 自适应 + 重构链路 + 独立 temp | T1,T2 | `ALL GREEN` 且连续 3 次一致；三条链路均有真证据 |
| T4 | `cli.py`：`selftest` 子命令 | T3 | `svstudio selftest` 返回 0/1 |
| T5 | 5 个测试文件加环境守卫 | — | 无 iverilog 时 SKIP |
| T6 | 新增 `test_commercial_hardening.py` | T1,T2,T3 | 新契约单测全绿 |
| T7 | `docs/INTERFACES.md` + `CHANGELOG.md` | T1-T3 | 契约与代码一致 |
| T8 | 全量回归：pytest + selftest×3 + 冻结 exe 冒烟 | 全部 | 0 failed / ALL GREEN×3 |

---

## 5. 共享知识（跨文件约定）

- **status 只用 `PASS`/`FAIL`/`SKIP` 三个大写值**，不要用 `ok` 布尔代替状态。
- **`ok` 与 `status` 的关系**：`status=="PASS"` ⇒ `ok=True`；`SKIP` ⇒ `ok=False` 但 `reason` 必填且**不计入失败**。
- **`runnable` 只由编译结果携带**；`simulate()` 结果不重复该字段。
- **自动 timing 只重试一次**，失败则保留原始诊断，不无限循环。
- **不改 `ToolResult` 数据结构本身**（frozen dataclass 字段保持），新信息一律放 `data`。
- **测试运行铁律**（既有）：`TMP`/`TEMP` 与 `--basetemp` 必须指向**不同**目录，否则 WinError 32 自锁。
- **iverilog 探测**统一用 `IverilogSimulatorAdapter().is_available()` 或 `shutil.which("iverilog")`，不要硬编码路径。

---

## 6. 待明确事项

1. 冻结 exe 是否重建：依赖本机 PyInstaller + 之前的 proxy-tools 补丁，构建耗时；本版先保证源码链路，exe 列为 P2。
2. 内置 Verilator `bin/` wrapper 是否补齐：会让打包体积增大且纯净用户机仍缺 g++/make/perl，收益有限，本版不做。
3. UVM 全量回归默认关闭（冷编约 1h29m）。
4. **冻结 GUI exe 的 Cygwin `--binary` 限制（实测结论）**：`SVRefactorStudio.exe` 为 `console=False` 的 GUI 子系统进程，其派生的 Cygwin Verilator 内部 `system(make ...)` 返回 127，即使 `PATH`/`VERILATOR_ROOT`/binary 与源码 checkout 逐项一致。已排除：环境变量漂移（源码模拟 frozen+z3 环境仍 PASS）、stdin 无效（`< /dev/null` 无效）、无控制台（`AllocConsole()` 无效）。因此冻结版 `--selftest` 如实报 FAIL 并附 `cause:`，不伪造绿灯；源码/CLI 版为完整验收入口。若后续要消除，方向是单独构建一个 `console=True` 的 CLI 版 exe，而非继续在主 GUI 入口打补丁。

---

## 7. 全局一致性审查清单（实现后自检）

- [ ] 所有新增 `data` 字段在 `INTERFACES.md` 有登记
- [ ] `compile` 的两种路径（`--binary` / `--lint-only`）都设置了 `runnable`
- [ ] `simulate` 短路不会绕过 `merge_stages`（stage 日志仍完整）
- [ ] selftest 结果保留全部既有键（兼容 `test_selftest.py`）
- [ ] 环境守卫用 `skipif`，不删除任何既有断言
- [ ] 无源码里引入对开发机绝对路径 `C:\cygwin64\...` 的新硬编码
