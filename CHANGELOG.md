# Changelog

All notable changes to SVStudio are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/), and this project adheres to
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### 2026-12-20 — 界面美化 + 多语言（默认英文 / 英中德）+ 发布版自测试
- **多语言（i18n）**：新增 `svstudio/web/i18n.js`（静态 UI 键 + 动态短语/模板词典 + DOM MutationObserver 运行时翻译）；默认语言为英文，支持 English / Deutsch / 中文。可在「View → Language」菜单、状态栏语言下拉、以及「Preferences…」设置对话框切换；选择通过 `UserSettings.language`（默认 `"en"`，校验 en/de/zh）持久化到 `/api/settings`。代码/日志/仿真输出区域（editor、log、debug console）标记 `data-no-i18n` 永不翻译。支持已翻译动态文本的跨语言反向翻译（切换语言后已渲染的状态栏/面板文本即时更新）。
- **界面风格优化**：新增 `svstudio/web/theme.css`：统一字号/圆角/过渡、渐变顶栏与状态栏、菜单/标签页/活动栏/侧边栏悬停态、欢迎页快捷操作卡片（Open Folder / Compile / Simulate / Waveform & Log）、状态栏快捷编译/仿真/波形按钮、语言选择器、统一表单控件与模态框样式；欢迎页操作与状态栏快捷按钮已接入真实工作流。
- **工程运行体验**：`doRunCompile / doRunSimulate / doRunAll` 在 `.svproject.json` 已配置 `sim_params.top` 时不再每次弹窗询问顶层模块；仿真默认以项目根为工作目录；仿真日志持久化到 `sim/logs/<test>_sim.log`（或 `logs/`）供 IDE 日志面板加载；`/api/logs/list` 按修改时间倒序返回；Verilator `_find_waveforms` 递归发现 `sim/logs/*.vcd`；`sim_params` 配置对话框扩展支持 top / uvm_test / uvm_home / incdirs / waivers / extra args / timing / trace；`StudioApp.start_server` 通过 suite factory 使 `/api/open` 保持 tools.toml 解析出的适配器（UVM 库等）。
- **大型 UVM 工程编译（两阶段增量）**：`VerilatorSimulatorAdapter` 新增 `gen_dir` / `two_phase` 模式：先生成 C++ 到暂存目录，仅同步内容变化的文件到对象目录（保留未变文件 mtime → 复用已有 `.o`），再用项目 `makefile` 及 `make_skip_deps` 增量构建；内置内容签名构建缓存（`.svstudio_build_stamp.json`，`force_rebuild` 可绕过）。适配 `axi4-verification` 工程（`scripts/verilator_single_ar.mk` 单次响应文件归档）。
- **发布版自测试脚本**：新增 `scripts/release_selftest.py`，用冻结发布程序 `dist/SystemVerilogStudio.exe --root <project> --no-window` 启动并验证：工程文件夹/文件查看 → 编辑保存并还原 → 编译（UVM/Verilator 产物可运行）→ 仿真（UVM_ERROR=0 / UVM_FATAL=0）→ 波形 VCD 与仿真 log 生成及 IDE 端列表/渲染/读取 → Playwright 真浏览器 UI（默认英文、切换德语、文件树、Monaco 打开文件、波形/日志面板）。
- **测试**：新增语言设置、i18n 静态结构、生成文件增量同步 mtime 保持、构建签名变化、增量构建缓存回环测试；GUI 测试对默认英文状态与 popout 本地 `i18n.js` 脚本适配。
- **冻结版 Cygwin/Verilator 工具链修复**：`studio.spec` 过滤 PyInstaller 因依赖分析提升到 `_MEIPASS` 根目录的 `cygwin1.dll` / `cygiconv-2.dll` / `cygintl-8.dll` 副本（只保留 `svstudio/tools/win/cygwin/` 内的 PATH 回退副本），避免冻结版启动的 Cygwin 子进程（Verilator、编译出的仿真器）加载错误 root 的 cygwin1.dll 导致 `system(make)`/popen 返回 127；Windows 发行版改为 console 子系统（Cygwin 跨进程调用需要）；内置 `z3` 包裹脚本（unbuffered + 去除 CR）随包发布，冻结时镜像到稳定目录 `%LOCALAPPDATA%/svstudio/z3-runtime`，且仅在仿真执行时设置 `VERILATOR_SOLVER`（不写入生成的 Makefile）；支持 `sim_params.verilator_root` 固定 `VERILATOR_ROOT`，使生成代码/缓存跨 `_MEI*` 目录保持稳定。冻结版 `--selftest` 现已 **ALL GREEN**（原 GUI 子系统冻结版无法驱动 Cygwin Verilator 的已知限制已解决）。
- **`StudioApp`**：`shutdown()` 释放其注册的 webapp suite factory，避免测试/多次启动时工厂泄漏到后续 webapp 使用方。
- **验证**：`pytest` **434 passed / 26 skipped / 2 deselected / 0 failed**；`scripts/verify_delivery.py` **PASS 5/5**（standalone / tests / selftest / waveform / log）；`scripts/release_selftest.py` **PASS 19/19**（冻结 exe 打开 `axi4-verification`：查看/编辑/编译/仿真 UVM_ERROR=0 UVM_FATAL=0 / VCD+log / 英文默认+德语切换 UI）；`dist/SystemVerilogStudio.exe --selftest` **ALL GREEN**。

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
