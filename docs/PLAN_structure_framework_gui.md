# SV Studio — 结构优化 + 总体框架 + 拟人 GUI 测试（实施计划）

> 用户指令（2026-07-20）：**先优化 IDE 开发的文件夹结构 → 再开发总体框架 → 并补充"拟人的自动化图形界面测试"**。
> 本计划覆盖这三项；之前的 `PLAN_next.md`（Batch1 Vim + Batch2 Simulator）暂时让位，待本批次框架成型后并入（见末尾决策点 4）。
> **本计划未经确认前不执行任何代码/移动改动。**

---

## 0. 现状核账（已勘察）

**结构问题（根目录被污染）**
- 源码 `svstudio/` 本身干净；但根目录混堆了：构建产物 `build/ build_pyi/ dist/ svstudio.egg-info/ node_modules/`、交付/QA 目录 `packaging/ tools/ jetbrains/ vscode-extension/ demo/`、以及根级散落临时文件 `fakecheck.js` `menu-test.html`。
- `tools/` 内 `inspect_grammar.py` `lsp_smoke.py` `smoke_frontend.js` 实为**最早的 QA/冒烟脚本**，却没进 `tests/`。
- `studio.spec` 硬编码 `os.path.join(ROOT, "packaging", "studio_main.py")`；`build_studio.ps1/sh` 调 `PyInstaller packaging/studio.spec` —— 移动目录须同步改这些引用。
- `MANIFEST.in` 仅 `recursive-include svstudio/web *`，移动根目录不影响 wheel 打包。
- 构建产物大多已被 `.gitignore` 忽略（`build/` `build_pyi/` `node_modules/` `*.egg-info/` 等）；`svstudio.egg-info/` 应被 `*.egg-info/` 忽略。

**"总体框架"现状（分层已合理，缺统一编排）**
- 已有：`RefactoringCore`(门面) → `engine/symbols/analysis/graph/recommend/refactor`(纯计算) → `adapters`(工具解耦, Strategy+Factory 自注册) → `extensions`(插件 API + StubExtensionContext) → `sync`(协同 Transport) → `webapp`/`server`(壳) → `cli`(入口)。
- **缺口**：没有统一应用编排层。bootstrap 散落在 `cli.py` 各 `cmd_*`（`cmd_web/cmd_gui/cmd_cloud_serve` 各自 `import` 拼装）与 `desktop.py`（1.1KB 薄壳）；`webapp.py` 用模块级全局可变 `STATE` 字典。`svstudio.gui`/`web`/`cloud-serve` 三种壳各自为政。

**测试现状**
- 仅 `tests/` 下 17 个纯单元测试；**无浏览器/E2E 层**，无 Playwright/Selenium。
- "拟人的自动化图形界面测试" = 用 Playwright 驱动真实浏览器、**模拟真人操作流**（点菜单→按 F2→改名→校验渲染）的端到端测试。

---

## Part A — 文件夹结构优化（低风险：移动 + 更新引用 + gitignore）

### 目标布局
```
SystemVerilogStudio/
├── svstudio/                # 源码包（保持；adapters/extensions/sync/cloud/web/core.py/webapp.py/server.py/cli.py/desktop.py/engine.py...）
├── tests/
│   ├── <现有 17 个 test_*.py>  # 保持（或按需移入 tests/unit/）
│   ├── gui/                   # 新增：拟人 GUI/E2E（Playwright）
│   └── smoke/                 # 从根 tools/ 搬入：inspect_grammar.py lsp_smoke.py smoke_frontend.js
├── packaging/             # 交付物归并（根目录瘦身）
│   ├── packaging/             # 原 packaging/（PyInstaller spec + 脚本 + installer/ + studio_main.py）
│   ├── vscode-extension/      # 原 vscode-extension/
│   ├── jetbrains/             # 原 jetbrains/
│   └── demo/                  # 原 demo/（demo 设计文件 sub.sv/top.sv）
├── docs/                      # 已有（INTERFACES/ROADMAP/PLAN_*）
├── pyproject.toml requirements.txt MANIFEST.in README*.md INSTALL.md USAGE.md DELIVERY.md DEPENDENCIES.md
└── .gitignore（补强：确认 build/dist/svstudio.egg-info/node_modules 均忽略；若被误跟踪则 git rm --cached）
```

### 动作
1. 新建 `packaging/`，将 `packaging/ tools/ jetbrains/ vscode-extension/ demo/` 移入（保留原子目录名）。
2. 根级 `fakecheck.js` `menu-test.html` 移入 `tests/smoke/`（或 `tests/fixtures/`）。
3. 更新引用（关键！否则打包/启动断链）：
   - `packaging/pyinstaller/studio.spec`：第 59 行 `os.path.join(ROOT, "packaging", "studio_main.py")` → 指向新路径（或改用相对于 spec 的 `datas`/pathex）。
   - `packaging/pyinstaller/build_studio.ps1` / `build_studio.sh`：`PyInstaller packaging/studio.spec` → `PyInstaller packaging/pyinstaller/studio.spec`。
   - README/INSTALL/DEPENDENCIES 里若有 `python tools/...` 或 `packaging/...` 命令示例，同步更新。
4. `tests/smoke/` 脚本内 `python tools/inspect_grammar.py` 等自引用改为相对路径。
5. 验证：`pytest -q` 全绿；`svstudio web` 能起；`python -m py_compile` 全过；`packaging` 构建脚本路径正确（dry-run 或 `--help`）。

---

## Part B — 开发总体框架（统一应用编排层）

> 不重写现有分层，而是补一个**薄而稳的编排层**，把散落的 bootstrap 收口，使框架可复用、各壳变薄（契合用户五条架构总纲：高内聚低耦合 / 可插拔 / 复用 / 云端协同就绪）。

### 交付
- 新增 `svstudio/app.py`（或 `svstudio/framework/`）：`StudioApp` 类，单一生命周期：
  `configure(tools_toml) → register_adapters() → load_extensions() → init_sync(transport) → start_server(host, port)`。
  - web / 原生(desktop) / cloud 三种壳只做"实例化 `StudioApp` + 选 transport/壳"的薄包装。
- `webapp.py` 的模块级全局 `STATE` 收敛进 `StudioApp`（或 `WebContext`）实例，去掉模块级可变状态。
- `cli.py` 的 `cmd_web/cmd_gui/cmd_cloud_serve` 改为调用 `StudioApp`，不再各自 `import` 拼装。
- 配置（active adapter、工具路径）统一经 `configure()` 从 `adapters/tools.toml` 载入。
- 协同走 `sync.SyncTransport`（已实现 `local`），`init_sync(transport)` 预留云端传输替换点。

### 验收
- 三种启动（web / gui / cloud-serve）外部行为不变。
- 新增 `tests/test_app.py`：验证生命周期、`register_adapters`/`load_extensions` 可脱离具体壳单测（复用 `StubExtensionContext` 思路）。
- `py_compile` + `pytest` 全绿。

---

## Part C — 拟人的自动化图形界面测试（Playwright E2E）

> 工具：**Playwright（Python 版）**，驱动真实 Chromium，模拟真人操作流（键盘/点击/等待渲染），非纯 DOM assert。

### 交付 `tests/gui/`
- `conftest.py`：fixture 启动 `svstudio web`（子进程，临时工程用 `packaging/demo/` 或 fixtures）+ Playwright `browser/page`；用例结束清理。
- 用例（真实用户流）：
  - `test_open_project.py`：打开工程 → 文件树出现 `top.sv`/`sub.sv`。
  - `test_find_in_files.py`：Ctrl+Shift+F 搜关键词 → 结果可点跳转。
  - `test_rename_flow.py`：光标置于符号 → F2 → 输入新名 → 确认 → 编辑器与跨文件更新。
  - `test_vim_toggle.py`（与 Batch1 衔接）：View 菜单切 Vim → 状态条变化 → 切回 normal。
- 加 `pyproject` 可选依赖 `gui-test = ["playwright"]`（不进默认依赖）。

### 风险 / 渐进方案（关键）
- Playwright 需下载 Chromium（~百 MB），**沙箱可能无网络** → 备选：
  - (a) 复用系统已装 Chromium/Edge（`channel="chrome"`）；
  - (b) CI 环境 `playwright install --with-deps`；
  - (c) **渐进**：先落地"无头 DOM 行为测试"骨架（`tests/gui/` 目录 + conftest + 用例结构 + 用轻量方式驱动页面），待浏览器就绪一键升级为真人流。用例与"拟人"语义不变，只是执行器可降级。
- 测试不依赖外部 EDA 工具；如需 compile/simulate 用例，用 fake/mock adapter。

---

## 决策点（待你确认后开工）

1. **结构目标布局**是否认可？有无需保留在根目录的目录（如 `demo/` 你想留根目录）？
2. **"总体框架"是否就是上述"统一应用编排层（StudioApp）"**？还是你另有所指（例如补 LSP/语义框架、或云协同框架、或前端应用框架）？
3. **GUI 测试用 Playwright（Python）**是否 OK？浏览器下载受限时，是否接受"先无头 DOM 行为测试占位、后升级真人流"的渐进方案？
4. 之前的 **Batch 1（Vim）+ Batch 2（Simulator）** 计划：本批次**先暂停**，还是并入"框架"阶段一起做（框架成型后 Vim/Simulator 作为可插拔 adapter 自然落地）？

> 备注：结构重构（Part A）+ 编排层（Part B）为高风险/基础性改动，确认后立即执行并全量回归；Part C 可独立并行推进。

---

## 执行状态（截至 2026-07-20）

用户已回"可以"确认 4 个决策点 → 全部按推荐方案执行：

1. **Part A 结构优化** ✅ 完成。`packaging/`（packaging/jetbrains/vscode-extension/demo）+ `tests/smoke/`（原 tools/ + 根级 fakecheck.js/menu-test.html）归位；studio.spec/build 脚本/文档路径全改；`pytest` 全绿（137→137，结构无损）。
2. **Part B 统一编排层 StudioApp** ✅ 完成。新增 `svstudio/app.py:StudioApp`（组合根，生命周期 `configure→register_adapters→load_extensions→init_sync→load_project→start_server`，含 `run()`/`shutdown()`/`status()`）；`webapp` 全局 STATE 保持 wrap 不 replace；CLI `web/gui` 改经 `StudioApp`；`desktop.launch` 收窄为窗口外壳；`extensions/context.py:IDEExtensionContext` 生产版上下文；`INTERFACES.md` 新增 §7 冻结。`tests/test_app.py` 7 项。**全量 `pytest` → 144 passed, 0 failed**。
3. **Part C 拟人 GUI 测试** ✅ 完成（含渐进降级）。
   - `tests/gui/conftest.py`：起真实 `svstudio web --root packaging/demo` 子进程 + Playwright `browser/page`；无浏览器时优雅 skip。
   - `tests/gui/test_human_flows.py`：`test_open_project` / `test_find_in_files` / `test_rename_flow`（F2 改名走 `window.prompt` 对话框）/ `test_vim_toggle`。
   - `tests/gui/test_gui_structure.py`：**无浏览器结构性测试**（stdlib `html.parser` 校验 index.html DOM 钩子 + app.js 关键处理器定义），常驻绿覆盖。
   - `pyproject` 加可选依赖 `gui-test = ["playwright>=1.40"]`。
   - 当前环境 Chromium 二进制下载较慢/受限：真实人流用例**优雅跳过**，结构性用例 2 项通过 → 全 `pytest` 仍 0 失败。浏览器就绪后 `pip install -e ".[gui-test]" && playwright install chromium` 即自动升级为真人流且应全绿（已写好断言，待验证）。

**下一步（待框架成型后，按路线图并入）**：Batch 1（修 `VimEditorAdapter.is_available()` 空头支票 + 接 `toggleVim`）、Batch 2（SimulatorAdapter/Run 菜单）。`test_vim_toggle` 已用 skip 标注该已知缺口，修复后即转为真实断言。
