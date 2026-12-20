# Changelog

All notable changes to SVStudio are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/), and this project adheres to
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### 2026-12-20 — 内置 Verilator 完整编译修复 + Windows 路径判定 + 目录清理
- **内置 Verilator wrapper 补齐**：`svstudio/tools/win/` 增加 `bin/verilator_includer`；Cygwin 运行时 DLL（`cygwin1.dll` / `cygiconv-2.dll` / `cygintl-8.dll`）移入 `cygwin/` 子目录。此前 DLL 与 `verilator_bin.exe` 同目录会让 Cygwin 把 root 误判为 `svstudio/tools`，二进制内部 `system(make)` 返回 127，内置 Verilator 只能降级 `--lint-only`；现在源码模式与冻结版对 `svstudio/tools/win` 的 Verilator 均可真编译 + 真仿真产出可执行文件与 VCD（无 Cygwin 工具的纯净机器仍诚实降级 `--lint-only`）。
- **`verilator_runtime`**：`_verilator_env` 将内置 `cygwin/` 目录排在系统 Cygwin `bin` 之后（已装 Cygwin 时用系统 DLL 保持正确 root，纯净机器回退内置 DLL）；`_needs_cygwin_paths` 识别 `cygwin/cygwin1.dll` 布局。
- **`resources._inside_dev_root`**：比较前统一 `normcase`，修复 Windows 上 `sys.prefix`（`C:\...`）与 `__file__` 派生路径（`c:\...`）盘符大小写不一致导致 `dependency_manifest()` 误报依赖逃逸、`test_dependency_manifest_reports_only_development_root_paths` 失败的问题。
- **仓库目录清理**：`.gitignore` 的 `overview.md` 改为 `/overview.md`（不再误伤 `docs/OVERVIEW.md`）；移除旧的 `svrefactor-0.1.0.vsix` 与 `tests/smoke/` 下的调试草稿文件；重新打包 VSCode 扩展为 `svstudio-0.1.0.vsix`（与 README 一致）；补跟踪内置 Verilator 必需的 `include/verilated.mk` 与 `verilated_config.h`（fresh clone 可用）；`scripts/clean_temp.py` 覆盖 `.vvp`、`_e2e_out`、`benchmarks/gen`、PyInstaller `build/` 等残留。
- **测试**：`test_regress_async_lifecycle_and_stop` 的终态轮询窗口由 16s 放宽到 60s（内置 Verilator 真编译后异步回归不再瞬时完成）。

### 2026-12-05 — 文档真相源校正 + 占位清零 + 提取粒度扩展
- **文档校正**：`docs/ROADMAP.md` §0/§3 刷新为 2026-12-05 真实状态（历史「❌未做」的 Vim/Sim/Lint/Git/CI/AI Chat 等均已落地）；`README.md` 统一 `SystemVerilogStudio` 产品名与命令名，补齐交互波形/独立窗格/四证闸门能力；`CHANGELOG.md` 补录 11-15 两批事实。
- **提取粒度**：新增 `POST /api/extract_module` / `POST /api/extract_port`（契约 `INTERFACES.md §4.1`），引擎层 `SVEngine.extract_module` / `extract_port` 做 best-effort 端口/方向推断并返回逐端口 reason；高层 `refactor.py` 与 `rename_at` 同构（写盘 + undo）；前端命令面板/菜单提供入口与 before/after 预览。
- **占位清零**：移除「调试配置 / 分布调试 / 断点管理」三个明牌占位菜单项；未知 action 改为状态栏提示，不再弹「功能开发中」alert。

### 2026-11-15 — Verdi 波形交互 + VSCode 界面 + 独立窗格
- `svstudio/waveform.py::render_html` 升级为 Verdi 式自包含交互波形：滚轮/框选缩放、拖拽平移、Fit/100%、A/B 游标与 Δt、信号过滤/折叠、悬停读值、viewport 裁剪（184 信号实测零外链）。契约 `INTERFACES.md §12.3/§12.3.1`。
- VSCode 风格工作区：命令中心、活动栏齿轮、侧栏三分区（打开的编辑器/项目文件/大纲）；删除生产页 `[DBG]` 调试脚本，`esc()` 补齐引号转义。
- 窗格系统 `svstudio/web/app-dock.js` + `dock.css` + `popout.html` + `svstudio/pane_bus.py`：9 个声明式 `[data-pane]`，拖出为**真正独立的 OS/浏览器窗口**，原位嵌回，同源 HTTP 消息总线传快照（契约 `INTERFACES.md §12.5`）。活动栏 badge 与侧栏标题图标按钮全部移除。
- 验证：全量 pytest **410 passed / 26 skipped / 0 failed**；CDP 真浏览器 **66/66 passed**；`verify_delivery.py` **EXIT 0 五项全 PASS**；冻结 exe SHA256 `ccc54b76…`，`inspect_bundle.py` PASS。

### Added
- `svstudio selftest [--json]` CLI 子命令：实测后端探测、PASS/FAIL/SKIP 三态报告、编译/仿真/重构三条链路证据与 `ALL GREEN` 判定。
- 商用化契约单测 `tests/unit/test_commercial_hardening.py`（纯 mock，无需外部 EDA 工具）。
- **原则 10「多平台独立运行 · 依赖自包含」**（`docs/INTERFACES.md §12` 冻结契约）：每次交付必须同时给出独立软件、测试通过、SV 波形、仿真 log。
- 纯标准库 VCD 波形渲染器 `svstudio/waveform.py`：零外部依赖的 SVG/HTML 波形，脱离 GTKWave 也能看波形。
- 一键交付闸门 `scripts/verify_delivery.py`：五步验四证，产出 JSON 报告 + VCD + log + 波形可视化，EXIT 0/1。
- `svstudio.resources` 新增 `dev_root()` / `platform_key()` / `tools_dir()` / `dependency_manifest()`；`svstudio/tools/README.md` 明确三平台依赖布局。

### Changed
- Verilator 适配器：检测到 `%Error-NEEDTIMINGOPT` 时自动加 `--timing` 重试一次；降级到 `--lint-only` 时显式标记 `runnable=False` 并在 stage 日志说明原因（含预检查降级）。
- `SVStudio` 门面：`compile`/`simulate` 标注 `requested_backend`/`actual_backend`/`backend_warning`；`simulate` 对不可运行的编译结果短路并返回可行动错误信息；结果无条件携带编译证据。
- 依赖真实 iverilog 的测试增加环境守卫，无 Icarus 的主机改为 SKIP 而非 FAIL；`/api/simulators` 测试不再硬编码某后端必然存在。

### Fixed
- 自测试不再把 Verilator 的失败归因到 Icarus 步骤；不再把"仅精化通过"的空 artifact 传给仿真。
- `simulate` 的编译证据曾依赖非空 stage 列表，现已改为无条件携带。
- `--binary` 降级时保留第一次构建的真实 stderr 并写入 `stages[].note`（`cause: ...`），不再只报一句"已降级"。

### Known limitations
- 冻结的单文件 GUI 构建（`SVRefactorStudio.exe`，`console=False`）在这台 Windows + Cygwin 主机上无法驱动 Cygwin 版 Verilator 内部的 `system(make ...)`：返回 127（`V3Os.cpp:471`），适配器按契约诚实降级到 `--lint-only`，因此 `SVRefactorStudio.exe --selftest` 会在 compile/simulate 两条链上报 FAIL。`PATH`、`VERILATOR_ROOT`、解析出的 binary 均正确，根因是 GUI 子系统父进程；已验证显式 stdin 重定向与 `AllocConsole()` 均无效。完整编译+仿真验收请用 `python -m svstudio.selftest` 或 `svstudio selftest`。冻结版 IDE、`--doctor`、重构能力不受影响。

## [0.1.0] - 2026-07-22

### Added
- Cross-file SystemVerilog rename / scoped rename / extract via `RefactoringCore` + `SVEngine` (tree-sitter backend; slang optional).
- LSP server (`svls`) with diagnostics, hover, rename, references, and document/workspace symbol support.
- Semantic `SymbolIndex` and real-time diagnostics (`collect_diagnostics`) over the tree-sitter backend.
- Tool-adapter registry (`AdapterRegistry` / `ToolAdapter`) for iverilog / Verilator-emu / Verible / lint / format, plus a first-party extension system (`ExtensionContext`).
- Web IDE (Monaco) with Vim mode, find-in-files, problems panel, and settings persistence (`user_settings` + `/api/settings`).
- Performance benchmark harness (`benchmarks/benchmark_sv.py`) with SLA budget and on-disk report.
- Release engineering (L4): GitHub Actions CI, version unification + `scripts/bump_version.py`, `CHANGELOG.md`, and one-click `Makefile` / `scripts/release.py`.
