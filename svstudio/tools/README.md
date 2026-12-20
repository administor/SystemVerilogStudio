# 开发目录内的依赖布局（原则 10 · INTERFACES.md §12）

> **原则 10.2「依赖归位」**：构建、自测、验收所需依赖**全部放在开发目录下**。
> 源码 checkout 时开发根 = 项目根（`svstudio/`、`tools/`、`.venv/`、fixtures/ 都在里面）；
> 冻结发行版时开发根 = `sys._MEIPASS`，同一相对布局由 `packaging/pyinstaller/studio.spec` 整目录打包。
> 解析统一走 `svstudio.resources.dev_root()` / `tools_dir()` / `dependency_manifest()`，**不要**在代码里硬编码本机绝对路径。

## 目录布局

| 路径 | 内容 | 类型 | 缺失时 |
|---|---|---|---|
| `svstudio/web/` | Monaco / vis-network / vendor 前端资产 | bundled（必须随包） | Web IDE 不可用 → 不可接受 |
| `svstudio/adapters/tools.toml` | adapter active 与工具路径配置 | bundled | 组合根降级 → 不可接受 |
| `svstudio/extensions/` | 首方 / 第三方扩展与 manifest | bundled | 扩展能力缺失 |
| `svstudio/vendor/uvm/` | Accellera UVM 1.1d / 1.2 / uvm_compat（Apache-2.0） | bundled | UVM 项目需用户自备库 |
| `svstudio/vendor/z3/` | z3 SMT 求解器（MIT） | bundled | UVM `randomize()` 会挂起 |
| `svstudio/selftest/fixtures/` | 自测与波形用例的 SV 源码 | bundled | 自测无法跑 |
| `svstudio/tools/<platform>/` | **可选**外部 EDA 工具（iverilog / Verilator / GTKWave / Verible） | optional-tool | adapter 探测为不可用 → `SKIP` / `runnable=False`，核心能力不受影响 |
| `.venv/` | 项目内 Python 运行时与 pip 依赖 | runtime-package | 源码模式不可用；冻结模式由 PyInstaller 自带 |

平台 key 统一为 `win` / `linux` / `darwin`（`svstudio.resources.platform_key()`）。
历史遗留的 `svstudio/tools/windows/` 是 `win` 的 legacy 别名，仅含 README，保留不删。

## 当前各平台状态（2026-11-08 实测）

| 平台 | 目录 | 状态 |
|---|---|---|
| `win/` | `verilator_bin.exe` + `include/` + `bin/verilator_includer` + `cygwin/`（3 个 DLL） | ✅ **完整编译**（本机有 Cygwin g++/make 时）：Cygwin DLL 放在 `cygwin/` 子目录而非 exe 同目录，避免 Cygwin 把 root 误判为 `svstudio/tools` 导致 `system(make)` 返回 127；无 Cygwin 工具的机器自动降级 `--lint-only` |
| `linux/` | 仅 README | 待在 Linux 构建机填充 |
| `darwin/` | 仅 README | 待在 macOS 构建机填充 |

本机另有一个**完整** Cygwin Verilator root（`/c/cygwin64/home/AI/verilator`，含 wrapper 与
`/c/cygwin64/bin` 的 make/g++），由 `svstudio/selftest/_real_verilator_target()` 解析，
用于源码模式的真编译/真仿真验收。它是开发机上的验收依赖，**不随发行版分发**。

## 许可证铁律（不可放宽）

- iverilog **GPL-2.0**、Verilator **LGPL-3.0**、GTKWave **GPL**：只以**独立子进程**调用，
  绝不静态链接 / 内联源码；IDE 本身可保持闭源商用。
- 把二进制放进**开发目录**用于构建与验收是允许的；但**随发行版分发** GPL/LGPL 二进制必须单独做合规评审。
  因此本版选择：发行版只自包含 Python 运行时与宽松许可资源（MIT / Apache-2.0），
  可选 EDA 工具由 adapter 在运行时探测，缺失即优雅降级。
- 波形查看**不依赖 GTKWave**：`svstudio/waveform.py` 用纯标准库把 VCD 渲染成离线 SVG/HTML。

## 添加一个工具的正确姿势

1. 二进制放入 `svstudio/tools/<platform>/`（不要放系统目录，不要写死绝对路径）。
2. 新增一个 `svstudio/adapters/*.py` 的 adapter，`is_available()` **真实探测**该路径（禁止恒真）。
3. 在 `svstudio/adapters/tools.toml` 加一行配置，`active` 可切换。
4. 契约变更先更新 `docs/INTERFACES.md`，再实现，再加契约测试。
5. 跑 `python scripts/verify_delivery.py` 验证四证未被破坏。

## 验收纪律

- `python scripts/verify_delivery.py` 的工作目录固定在交付目录内，**不使用系统 Temp**。
- 报告中的 `dependency_manifest()` 必须显示所有 `required` 项 `inside_dev_root=True`；
  可选工具缺失只记录 `reason`，不导致闸门 FAIL。
- 波形与 log 必须**真编译真仿真**产出，不得以「无 GTKWave」或「无 iverilog」为由 SKIP。
