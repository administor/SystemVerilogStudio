# UVM 自测硬化 + 类名统一（2026-08-08）

本次交付三件事：把套件门面类名全仓统一为 `SVStudio`、让 UVM 真仿真真正参与
ALL GREEN 判定、把 UVM 自测变成 CI 常驻 job。过程中挖出两个**会让自测报假绿**
的问题，一并修掉。

---

## 1. 类名统一：`SVDevSuite` → `SVStudio`

项目早已 rebrand 为 SVStudio，但套件门面类仍叫 `SVDevSuite`，横跨源码、测试、
文档 22 个文件。本次一次性统一。

| 范围 | 文件数 | 替换处数 |
|------|-------|---------|
| `svstudio/`（app / cli / refactor / regress / suite / webapp / selftest） | 7 | 19 |
| `tests/unit/` | 10 | 26 |
| `docs/` | 5 | 31 |
| **合计** | **22** | **76** |

校验：`grep -r SVDevSuite` 零残留；9 个改名模块 import 干净；`SVStudio` 可导入、
`SVDevSuite` 不可导入；`svstudio` + `tests` 全量 2779 个 `.py` 编译零语法错。

> 注：用户最初描述的"修复 `run_verilator_uvm.py` 的 `SVDevSuite`"其实不成立 ——
> 该文件从未出现这个标识符，真正的定义在 `svstudio/suite.py`。核对后按全仓
> 重命名执行。

---

## 2. 两个"假绿"漏洞

### 2.1 UVM 结果根本没参与 ALL GREEN 判定

`_report()` 的 `overall` 和 `main()` 的 `ok` 只门控 iverilog / regress /
verilator_emu / real_verilator 四步，**漏掉了 `real_verilator_uvm`**。也就是说
UVM 真仿真炸了，自测照样打印 `ALL GREEN` 并返回 0。

修复（两处对称）：

```python
and (not r["real_verilator_uvm"]["attempted"] or r["real_verilator_uvm"]["ok"])
```

`attempted` 守卫保证语义正确：门控没开时这步压根没跑，不该算失败；一旦跑了，
就必须真绿。

### 2.2 UVM 判定是张空头支票

原判定：

```python
ok = bool(sres.ok) and "UVM" in log     # ← 谁跑 UVM 日志里没有 "UVM"？
```

UVM 启动瞬间就会打印版权横幅，所以这个表达式对**死于 `UVM_FATAL` 的运行**
也返回 True。同样的问题在一键脚本 `run_verilator_uvm.py:70` 里也有一份。

替换为共享的 `_uvm_verdict(log, proc_ok)`，三个条件缺一不可：

1. 仿真进程干净退出；
2. 日志里出现 `--- UVM Report Summary ---` —— 这是区分"跑完了"与"挂死/被超时
   杀掉"的唯一凭据；
3. 汇总里 `UVM_ERROR` 与 `UVM_FATAL` 均为 0。

正则只匹配汇总行 `UVM_ERROR :    0`，不会误吃逐条消息行
`UVM_ERROR path.sv(12) @ 5: ...`（后者标签后没有冒号）。

自测与一键脚本现在共用同一套判定，不会各说各话。

---

## 3. 真正的拦路虎：缺 z3 → 静默挂死

自测描述符原本跑 `uart_test_base`，这是**带约束随机化**的测试。Verilator 5.030
把约束求解外包给外部 SMT 求解器（`VL_SOLVER_DEFAULT="z3 --in"`），**没装 z3 时
不报错、不退出，而是永久卡在第一个 `randomize()`**。历史日志 `run9.log` 就停在
`[RNTST] Running test uart_test_base...` 之后再无下文。

这就是"UVM 自测跑不完"的真实原因——不是编译慢，是编完之后挂住。

修复：

- 描述符 `uvm_test` 改为 `uart_directed_test`（fixture 自带，已在
  `UART_pkg.sv` 里注册）。它用固定激励驱动 DUT，**零随机化、不需要任何求解器**，
  失败时发 `uvm_error`，因此判定依然真实有效。
- 描述符新增 `sim_timeout: 900`，挂死最多烧 15 分钟而不是永远。
- 想跑随机化版本的，装了 z3 后用 `SVSTUDIO_SELFTEST_UVM_TEST=uart_test_base`
  覆盖即可。
- CI 顺手 `apt install z3`，让这条路在 CI 上也随时可用。

---

## 4. 新增的环境变量开关

| 变量 | 作用 |
|------|------|
| `SVSTUDIO_SELFTEST_UVM=1` | 打开 UVM 自测步骤（默认关，冷编译几十分钟） |
| `SVSTUDIO_SELFTEST_UVM_TEST=<name>` | 覆盖要跑的 UVM 测试名 |
| `SVSTUDIO_SELFTEST_UVM_REUSE=1` | 复用工程自带 `_vobj/` 增量构建，本地反复跑时省几十分钟；CI 从干净检出开始，保持默认的临时目录隔离 |

另外自测的 Verilator 二进制发现补了 **PATH 回退**（`shutil.which("verilator")`），
`VERILATOR_ROOT` 由必需改为可选。原逻辑只认 env / `tools.toml` / 硬编码 Cygwin
路径，Linux CI 上 `apt` 装的 verilator 会被判"未配置"直接跳过——等于白测。
安全性已核对：`verilator_root` 的全部使用点都在 `os.name == "nt"` 分支内，
Linux 上传 `None` 无影响（发行版 verilator 自带 root）。

---

## 5. CI 常驻 job

`.github/workflows/ci.yml` 在 `test` 与 `build-wheel` 之间新增 `uvm-selftest`：

- `ubuntu-latest` + `apt install verilator gcc g++ make z3`
- `uv sync --extra test`
- `SVSTUDIO_SELFTEST_UVM=1 uv run python -m svstudio.selftest`
- `timeout-minutes: 60`

UVM 1.2 源码已 vendored 在
`svstudio/selftest/fixtures/uart_uvm/uvm_compat/`，CI 不需要下载任何东西。

jobs 顺序：`lint → test → uvm-selftest → build-wheel → build-exe → build-vsix`。

---

## 6. 测试

新增 `tests/unit/test_selftest_uvm_verdict.py`（10 个用例，纯日志解析，不依赖
Verilator/工具链）：

- 干净运行判 PASS；只有 warning 不算失败（directed test 设计上会发一条非致命
  loopback warning）
- **只有横幅没有汇总 → FAIL**（这条正是旧逻辑判 PASS 的场景）
- 挂死被超时杀掉 → FAIL
- `UVM_ERROR` / `UVM_FATAL` 非零 → FAIL
- 汇总被截断（有表头无计数）→ FAIL
- 逐条 `UVM_ERROR` 消息行不会被误当成计数

结果：10 passed。

全量回归：`tests/unit` **328 passed / 3 skipped / 0 failed**
（原 318 + 本次新增 10；3 skip 为无 pyslang 的门控用例）。

---

## 7. 真机验收结果

本机 Verilator 5.030（Cygwin 构建）实跑：

```
[1] Icarus (real) simulate : ok=True log_lines=52 vcd=free_run_countr.vcd
[2] Regression             : 1/1 passed
[3] Verilator adapter (emu): compile=True shim=True sim=True
[4] Verilator (REAL)       : ok=True :: real Verilator 5.030 compile+sim
    [4.UVM] UART-UVM (REAL): ok=True :: UART-UVM on real Verilator
                                        [uart_directed_test]: UVM_ERROR=0 UVM_FATAL=0
------------------------------------------------------------
RESULT: ALL GREEN            (exit code 0)
```

UVM 侧关键日志：

```
UART_DIRECTED_TEST PASSED: DUT acknowledged all directed register writes
                           (zero randomization, no z3).
--- UVM Report Summary ---
UVM_INFO :   29
UVM_WARNING :    2
UVM_ERROR :    0
UVM_FATAL :    0
- Verilator: $finish at 8us; walltime 0.114 s
```

耗时参考（本机 Cygwin，8335 个生成的 C++ 文件）：

| 场景 | 耗时 |
|------|------|
| 冷编译（空 `_vobj`，verilate + g++ + ar + link） | **1 小时 29 分** |
| 热跑（`SVSTUDIO_SELFTEST_UVM_REUSE=1`，make 判无变更） | **49 秒** |

Cygwin 的 fork 开销是主因；Linux CI 上同样规模会快很多。本地反复迭代务必带
`SVSTUDIO_SELFTEST_UVM_REUSE=1`。
