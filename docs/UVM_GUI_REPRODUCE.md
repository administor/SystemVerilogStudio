# 用 GUI 验证 UVM 例子是否跑通 —— 复现指导

> 目标：让你在自己的机器上，**点一下菜单**就能确认 SVStudio 真的把一个完整的
> UVM 1.2 验证环境（UART-16550）跑起来了 —— 全开源、无商业 license。

---

## 0. 你将验证什么

| 项 | 内容 |
|---|---|
| 设计 | `svstudio/selftest/fixtures/uart_uvm` —— OpenCores UART 16550 RTL |
| 验证环境 | 真实 UVM：agent / driver / monitor / sequencer / scoreboard / env / virtual sequence |
| UVM 库 | Accellera UVM 1.2（`uvm_pkg.sv`，Apache-2.0），随仓库发行 |
| 仿真器 | **Verilator 5.030**（开源，LGPL-3.0/Artistic-2.0），子进程调用 |
| 入口 | 桌面 GUI 菜单 **运行 → 仿真 (Simulate)**（快捷键 `F5`） |

不是 "UVM 风格的 SystemVerilog"，是 `import uvm_pkg::*;` + `run_test()` 的标准 UVM。

---

## 1. 前置条件

| 依赖 | 要求 | 检查命令 |
|---|---|---|
| Verilator | ≥ 5.024（已实测 5.030） | `verilator --version` |
| C++ 工具链 | g++/clang++ + make + perl | `g++ --version && make --version` |
| Python | ≥ 3.10 | `python --version` |
| 磁盘 | ~3 GB（生成 3682 个 C++ 文件 + 目标文件） | — |
| 内存 | ≥ 8 GB（4 并发编译） | — |
| 时间 | **首次构建 30–90 分钟**（4 核 ≈ 45 min）；之后增量秒级 | — |

安装 Verilator：

```bash
# Debian / Ubuntu
sudo apt install verilator g++ make perl

# macOS
brew install verilator

# Windows —— 三选一（Verilator 不提供原生 Windows 二进制）
#   a) WSL2 里按 Ubuntu 方式装（推荐，最省事）
#   b) MSYS2:  pacman -S mingw-w64-x86_64-verilator
#   c) Cygwin: 装 gcc-g++/make/perl/flex/bison 后从源码构建
```

> 🔴 **还必须装 SMT 求解器（z3）** —— 这是最容易漏、漏了必挂的一步。
> Verilator 5.030 的**受约束随机化**（`randomize()` 带约束，UVM 里
> `uvm_sequence_item::randomize()` 大量使用）依赖一个**外部 SMT 求解器**；默认就是
> `z3`（`VL_SOLVER_DEFAULT = "z3 --in"`）。**没装 z3 时仿真不会报错退出，而是卡死在
> 第一个 `randomize()`**——表现：UVM 横幅正常打印、`Running test ...` 出现、objection
> 被 raise，但之后永远没有 `UVM Report Summary`，进程挂起。务必先装好再跑。
>
> ```bash
> # Debian / Ubuntu
> sudo apt install z3
> # macOS
> brew install z3
> # Cygwin（推荐：原生 LF 输出，无需下面的 wrapper）
> #   在 Cygwin setup 里勾选 z3 包即可
> # Windows 原生 z3（MSYS2 或官网 Windows 包 / PyPI `z3-solver`）：需要下面的 CR 剥离 wrapper
> ```
>
> **Cygwin + 原生 Windows z3 的两个坑（已踩并已解决）**：如果你用的是"原生 Windows
> 构建的 z3.exe"（例如 PyPI `z3-solver` 或 z3 官网 Windows 包里的），它有两个问题会让
> Verilator 的握手/解析失败或挂死：
> 1. **CRLF 行尾**：原生 z3 输出 `sat\r\n`，而 Verilator 做 `getline == "sat"` 的
>    **精确字符串比较**，`"sat\r" != "sat"` → 握手失败（报
>    `Unable to communicate with SAT solver ... Tried: $ z3 --in`）。
> 2. **块缓冲**：z3 往管道写 stdout 时是块缓冲的；Verilator 保持会话长开（不关 stdin），
>    于是 `sat` 一直憋在缓冲区里到不了 Verilator 的 `getline` → 死锁挂起。
>
> 解决：用一个极薄的 `z3` 包装脚本，把真实 z3 包起来，做两件事——`stdbuf -o0` 强制行
> 不缓冲 + `sed -u 's/\r$//'` 剥掉 CR：
>
> ```sh
> #!/bin/sh
> # 放成 PATH 里第一个叫 `z3` 的可执行文件（覆盖原生 z3.exe）
> here="$(dirname "$0")"
> exec stdbuf -o0 "$here/z3_real.exe" --in | sed -u 's/\r$//'
> ```
> 把真正的 `z3.exe` 改名为 `z3_real.exe` 与此脚本同目录即可。Linux / Cygwin 自带 z3
> **不需要**这个 wrapper（它们输出 LF，且 Verilator 的 fork+exec 与之管道天然兼容）。

> ⚠️ **首次构建为什么这么久**：UVM 类库展开后 Verilator 会生成约 **3682 个 C++
> 翻译单元**。这是 Verilator 编译 UVM 的固有代价，不是本项目的问题。构建产物
> 落在 `uart_uvm/_vobj/`，**只需一次**，之后 GUI 里点 Simulate 是秒级。
> 建议先用下面 §2 的"预构建"把这一次熬过去，再进 GUI。

---

## 2. 预构建（强烈建议，一次性）

GUI 里点 Simulate 会同步跑完整个编译，界面会长时间"仿真中..."。先在命令行把
重活干完：

```bash
cd svstudio/selftest/fixtures/uart_uvm
./build_verilator.sh          # 加 -c 表示清理重建
```

脚本分两阶段，日志分别在 `_vobj/vlog.txt`（verilate）和 `_vobj/build.log`（编译链接）：

```
=== phase 1/2: verilate (generate C++) ===
verilate exit=0 errors=0 warnings=1738
generated 3682 C++ files
=== phase 2/2: compile + link (-j4, -O0) ===
make exit=0
```

> ⚠️ **受限 shell 构建须知（CI / 某些开发容器）**：若你的 shell 被注入了超大的
> 环境变量（例如本仓库 CI 沙箱里的 `ACC_PRODUCT_CONFIG_V3` 约 380 KB），Cygwin
> 的 `make`/`xargs` 在 spawn 子进程时受 **env+argv ≈ 32 KB** 上限约束，会报
> `xargs: environment is too large for exec`，进而导致 `ld: cannot find
> uart_uvm__ALL.a`（归档步骤被静默打断）。**GUI 与 CLI（§3/§4）路径已通过
> `svstudio/adapters/procenv.py` 自动裁剪超大变量**，无需你操心；但**手动跑
> `build_verilator.sh` / `make` 时需先剥离**：
>
> ```bash
> env -u ACC_PRODUCT_CONFIG_V3 -u CODEBUDDY_MCP_CONFIG \
>     make -C _vobj -f uart_uvm.mk -j4 OPT_FAST=-O0 OPT_SLOW=-O0
> ```
> 若仍报同错，把 `env -u` 后换成你环境里真正超大的那个变量名即可。

**`errors=0` 是关键**：说明 Accellera UVM 1.2 在 Verilator 5.030 上**零错误
elaborate 通过**。（1738 条 warning 全部是 UVM 库自身的宽度/符号噪声，已在项目
描述符的 `waivers` 里列明。）

进度自查（另开一个终端）：

```bash
ls svstudio/selftest/fixtures/uart_uvm/_vobj/*.o | wc -l   # 目标 3682 左右
```

---

## 3. 路线 A —— 桌面 GUI（你要的那条）

### 3.1 启动

```bash
# 源码方式
python -m svstudio.cli gui --root svstudio/selftest/fixtures/uart_uvm

# 或已安装为命令
svstudio gui --root svstudio/selftest/fixtures/uart_uvm

# 或 Windows 独立 exe（双击亦可，然后手动打开文件夹）
dist\SVRefactorStudio.exe
```

未装 pywebview 时会自动退回系统浏览器打开 `http://127.0.0.1:8765`，功能完全一致。

### 3.2 打开项目

若启动时没带 `--root`：菜单 **文件 → 打开文件夹**，选
`svstudio/selftest/fixtures/uart_uvm`。

打开时 SVStudio 会读取 `.svproject.json`，**默认已配置为 Verilator + 自带 UVM**：

```json
{
  "simulator": "verilator",
  "sim_params": {
    "uvm_home": "uvm_compat",
    "top": "top",
    "incdirs": ["top", "rtl"],
    "mdir": "_vobj",
    "make_flags": "OPT_FAST=-O0 OPT_SLOW=-O0",
    "waivers": ["WIDTHTRUNC", "IMPLICIT", "UNSIGNED", "..."]
  }
}
```

> 同目录还有 `.svproject.questa.json`（商业 Questa 路线，需 license）和
> `.svproject.verilator.json`（自测显式引用的同款 Verilator 变体）。
> 想切换只需把对应文件复制成 `.svproject.json`。

### 3.3 点它

菜单 **运行 → 仿真 (Simulate)**，或直接按 **`F5`**。

状态栏依次显示 `仿真中...` → `仿真完成`。输出面板应出现：

```
UVM_INFO @ 0: reporter [RNTST] Running test uart_test_base...
...
UVM_INFO ... [UVM/REPORT/SERVER]
--- UVM Report Summary ---
** Report counts by severity
UVM_INFO  :  NN
UVM_WARNING : 0
UVM_ERROR :   0
UVM_FATAL :   0
```

> 📌 **测试名必须是 `uart_test_base`**（大小写敏感）。本夹具 `top/test.sv` 里只注册了
> 一个测试类 `uart_test_base`（`uvm_component_utils(uart_test_base)`），而 `top/top.sv`
> 调的是无参 `run_test()`。所以**必须**带 `+UVM_TESTNAME=uart_test_base`，否则仿真会
> 以 `[NOCOMP] No components instantiated` 收场（UVM 其实已经完整启动，只是没实例化测试）。
>
> **好消息**：GUI（路线 A）和一键 CLI（路线 B/§4）现在会**自动**从项目描述符的
> `sim_params.uvm_test` 注入这个 plusarg——描述符里已写好 `"uvm_test": "uart_test_base"`，
> 所以你**直接按 F5 即可**，不必手动敲。只有 §3.4 那种"裸跑已构建二进制"才需要自己带。

**判定标准**：`UVM_ERROR : 0` 且 `UVM_FATAL : 0`，同时状态栏显示 `仿真完成`。
勾选了 `--trace` 时还会生成 VCD，可用菜单 **运行 → 调试 → 波形调试** 打开。

### 3.4 直接运行已构建的二进制（最省事，最快确认）

如果已经按 §2 预构建好了（或 GUI 点过一次 Simulate），`_vobj/uart_uvm.exe` 就在那儿。
直接跑它绕开 GUI，最直观：

```bash
cd svstudio/selftest/fixtures/uart_uvm/_vobj
# 必须：z3 在 PATH（见 §1）；Cygwin + 原生 Windows z3 需用 §1 的 wrapper
./uart_uvm.exe +UVM_TESTNAME=uart_test_base
```

期望：UVM 1.2 横幅 → `Running test uart_test_base...` → 两个 UART agent 各自跑完 20 笔
随机事务 → `--- UVM Report Summary ---` 里 `UVM_ERROR : 0  UVM_FATAL : 0`，最后
`RUN_EXIT=0`。若卡在 `Running test` 之后、再无 `Report Summary`，**100% 是 z3 没装 / 没在
PATH / wrapper 没生效**（见 §8）。

> 计时参考：受约束随机化每笔事务要向 z3 做很多次 `assert / check-sat / get-value`
> 往返。在管道延迟低的本机（原生 Linux z3，或配置正确的 Cygwin z3）通常几十秒跑完；在
> 某些 Cygwin + 原生 Windows z3 的组合里管道往返偏慢，单轮可能要到秒级、整体更久——
> 这是**环境管道延迟**，不是例子本身的问题。

---

## 4. 路线 B —— 一键 CLI（等价于点 Simulate，便于抓日志）

```bash
python -m svstudio.selftest.run_verilator_uvm
```

这个脚本走的是**真实的 `StudioApp` 编排**（注册适配器 → `AdapterRegistry` 取
`verilator` → `SVStudio.compile/simulate`），和 GUI 按钮同一条代码路径，只是
把输出打到 stdout：

```
[SVStudio] compiling UART-UVM with Verilator (uvm_compat) ...
[SVStudio] simulating ...
<UVM 日志>
[SVStudio] VERDICT: PASSED
```

若本机没有 Verilator，它会优雅提示安装命令并以退出码 1 返回，不会伪装成功。

---

## 5. 路线 C —— 无头验证（本机没有 Verilator 也能查）

仓库里有一个无头测试，**把 GUI 的 HTTP 端点真跑一遍**，只 mock 掉外部
Verilator 二进制：

```bash
pytest tests/unit/test_webapp_uvm_run.py -v
```

它断言的是接线正确性，而不是"跑过了"：

- 请求确实经 `POST /api/simulate` → `Handler._r_post_simulate` → `SVStudio.simulate`
- 编译命令里含 `--binary`、`--top-module top`
- 命令里含 **`uvm_pkg.sv`**（真的把 UVM 库编进去了，不是空转）
- 含 `-I.../src`（UVM 头文件搜索路径）与 `-Wno-WIDTHTRUNC`（描述符 waiver 生效）
- filelist 顺序保持（末尾是 `top/top.sv`）
- 运行阶段 exec 的正是编译产出的二进制

配套还有：

```bash
pytest tests/unit/test_studioapp_verilator_uvm.py -v   # StudioApp 融合编排
pytest tests/unit/test_uart_uvm_project_descriptor.py -v  # 默认/变体描述符
```

---

## 6. UVM 库的三个副本，分别是什么

| 路径 | 版本 | 用途 |
|---|---|---|
| `svstudio/selftest/fixtures/uvm-1.1d/src/` | UVM 1.1d（tag `UVM_1_1_d_RELEASE`），133 文件 | **干净上游**，未改动，供需要 1.1 语义的工程引用 |
| `svstudio/selftest/fixtures/uvm-1.2/src/` | UVM 1.2（tag `UVM_1_2_RELEASE`），145 文件 | **干净上游**，未改动，对照基线 |
| `svstudio/selftest/fixtures/uart_uvm/uvm_compat/src/` | UVM 1.2 + Verilator 兼容补丁，146 文件 | **默认使用**：14 处修改 + 1 处新增，全部规避 Verilator 限制 |

三者均为 Apache-2.0，`LICENSE.txt` / `NOTICE.txt` 随附。补丁清单见
`uvm_compat/PATCHES.md`，可随时核验：

```bash
python svstudio/selftest/fixtures/uart_uvm/uvm_compat/check_patches.py
# OK: tree matches PATCHES.md exactly  (modified: 14, added: 1, removed: 0)
```

换库只需改描述符里的 `uvm_home`，例如指向 `../uvm-1.1d`。
（注意：干净上游在 Verilator 上会报错，这正是 `uvm_compat` 存在的理由。）

---

## 7. 用 SVStudio 自带的 Verilator fork

如果将来遇到 Verilator 不支持的 SV 特性、需要改仿真器源码，仓库里已经备好可
构建的 fork：

```bash
cd svstudio/thirdparty/verilator
./build_svstudio.sh --prefix "$PWD/../verilator-install"
export PATH="$PWD/../verilator-install/bin:$PATH"
verilator --version      # 应输出 Verilator 5.030.svstudio 2024-10-27
```

版本号里的 `.svstudio` 后缀就是用来确认"你跑的是 fork 而不是系统版"的。
补丁以 `patches/*.patch` 形式管理，改造方法与一个真实的源码级 warning 放宽示例
见 `svstudio/thirdparty/verilator/README.svstudio.md`。

也可以不改 PATH，只在描述符里指定：

```json
"sim_params": { "binary": "/abs/path/to/verilator-install/bin/verilator" }
```

---

## 8. 故障排查

| 现象 | 原因 | 处理 |
|---|---|---|
| 状态栏 `仿真失败：verilator binary not found` | Verilator 不在 PATH | `which verilator`；Windows 上从 WSL/MSYS2 shell 启动 GUI |
| `no simulation artifact (compile first)` | 编译阶段失败，或 `_vobj/` 被清空 | 看 `_vobj/vlog.txt` 与 `_vobj/build.log` |
| GUI 长时间卡在 `仿真中...` | 首次全量构建（3682 个 C++ 文件） | 按 §2 先在命令行预构建 |
| `verilate exit≠0`，`%Error` 指向 `uvm_pkg.sv` | `uvm_home` 指向了未打补丁的干净 UVM | 改回 `uvm_compat`，或为该版本补补丁 |
| 大量 `%Warning-WIDTHTRUNC` | UVM 库固有噪声 | 已在 `waivers` 里屏蔽；`-Wno-fatal` 保证不致命 |
| `make: *** [.o] Killed` | 内存不足 | 降低并发：`build_verilator.sh` 里 `-j4` 改小 |
| 打开项目后 Simulate 走了 Questa | `.svproject.json` 被换成了 questa 变体 | `cp .svproject.verilator.json .svproject.json` |
| `xargs: environment is too large for exec` → 之后 `ld: cannot find uart_uvm__ALL.a` | 宿主/CI 注入了超大环境变量，撑爆 Cygwin spawn 的 env+argv 上限（≈32 KB），归档步骤被静默打断 | GUI/CLI 已自动裁剪（见 `svstudio/adapters/procenv.py`）；**手动 `make`/`build_verilator.sh` 需先 `env -u <超大变量>`** 再构建（详见 §2 的受限 shell 须知） |
| 链接期 `undefined reference to 'uvm_glob_to_re' / 'uvm_re_match' / 'uvm_hdl_read'` | UVM 的 DPI-C 实现没被编进来：`uvm_pkg` 声明了 ~14 个 `import "DPI-C"`，函数体在 C 里（`src/dpi/uvm_dpi.cc`） | 适配器已自动接线（`--vpi` + `-CFLAGS "-DVERILATOR …"` + `uvm_dpi.cc`）。手动 `make` 时补：`make -f <p>.mk VK_USER_OBJS="uvm_dpi.o verilated_vpi.o"` |
| 链接期 `undefined reference to '__imp_vpi_handle_by_name'`（**仅 Windows**） | Cygwin/MinGW/MSVC 上 `svdpi.h`/`vpi_user.h` 给声明加了 `__declspec(dllimport)`，于是找 `__imp_*`，而 Verilator 运行时定义的是无前缀符号 | 编译 DPI 时加 `-DDPI_DLLISPEC= -DPLI_DLLISPEC=`（适配器已默认带上；Unix 上这两个宏本就是空，无副作用） |
| UVM 后门访问报 `cannot resolve HDL path '…'` | Verilator 只在 `--vpi` 且信号带 `/*verilator public_flat_rw*/` 时可见 | 给目标信号加该属性；普通 `run_test()` 测试用不到后门，可忽略 |
| `UVM_WARNING … uvm_hdl_force() is degraded to a deposit` | Verilator 的 VPI 没有 force/release 原语 | 预期行为，如实告警而非假装成功；只影响 `uvm_reg` 后门 force，不影响常规激励 |
| UVM 横幅正常、`Running test uart_test_base...` 出现、objection 被 raise，但之后**永远没有 `UVM Report Summary`**，进程挂死（CPU 通常很低） | 受约束随机化的外部 SMT 求解器 **`z3` 缺失 / 不在 PATH / wrapper 没生效**。Verilator 5.030 的 `randomize()` 走 `z3 --in`，**缺它会卡在第一个 `randomize()` 而非报错退出**——这是最迷惑人的一种"假死" | 见 §1：`apt install z3` / `brew install z3` / Cygwin 勾选 z3 包；原生 Windows z3 必须套 §1 的 `stdbuf -o0 … \| sed -u 's/\r$//'` wrapper；跑前确认 `which z3` 命中且 `z3 --version` 正常 |
| 仿真一开始就报 `[NOCOMP] No components instantiated`（UVM 横幅有，但没 `Running test ...`） | `run_test()` 没拿到测试名。GUI/CLI 本应从描述符 `sim_params.uvm_test` 自动注入 `+UVM_TESTNAME`，若你换了描述符或手动裸跑二进制，就会漏 | 确认 `.svproject.json` 里有 `"uvm_test": "uart_test_base"`；裸跑二进制时显式加 `./uart_uvm.exe +UVM_TESTNAME=uart_test_base`（见 §3.4） |
| `%Warning: Unable to communicate with SAT solver ... Tried: $ z3 --in`（随后挂死或测试失败） | z3 装了，但 Verilator 的握手没对上：**原生 Windows z3** 输出 CRLF（`"sat\r" != "sat"` 精确比较失败），或块缓冲导致 `sat` 憋在管道里到不了 `getline` → 死锁 | 套用 §1 的 wrapper（`stdbuf -o0 "$here/z3_real.exe" --in \| sed -u 's/\r$//'`）；Cygwin 自带 z3 输出 LF、无需 wrapper；确认 `which z3` 命中的是 wrapper 而不是裸 `z3.exe` |
| 真跑时偶发 `z3` 进程 CPU 100% 但几分钟后仍无 Report Summary | 管道往返慢 + 事务多：本夹具 2 个 agent × 20 笔 × 每笔多次 `assert/check-sat/get-value`。Cygwin↔原生 z3 管道单轮可能到秒级，整体会非常久——是**环境管道延迟**，不是例子 bug | 换原生 z3（同版本、去掉 wrapper 也行）或 Cygwin z3；本机原生 Linux/macOS z3 通常几十秒跑完。也可临时把 `sequence.sv` 的 `repeat(20)` 调小先验证流程 |

---

## 9. 一分钟自查清单

```bash
# 0) z3 SMT 求解器（UVM 受约束随机化必需，最容易漏）
z3 --version
#    Cygwin + 原生 Windows z3 须先套 §1 的 wrapper；否则会卡在第一个 randomize()

# 1) 工具就位
verilator --version && g++ --version | head -1

# 2) UVM 库完整、补丁自洽
python svstudio/selftest/fixtures/uart_uvm/uvm_compat/check_patches.py

# 3) 接线正确（不需要 Verilator）
pytest tests/unit/test_webapp_uvm_run.py tests/unit/test_studioapp_verilator_uvm.py -q

# 4) 真跑（需要 Verilator，首次很慢）
cd svstudio/selftest/fixtures/uart_uvm && ./build_verilator.sh && cd -
python -m svstudio.selftest.run_verilator_uvm

# 5) GUI 点一下
python -m svstudio.cli gui --root svstudio/selftest/fixtures/uart_uvm
#   → 运行 → 仿真 (Simulate)  /  F5
```

全部通过 = UVM 例子在 SVStudio 里跑通了。
