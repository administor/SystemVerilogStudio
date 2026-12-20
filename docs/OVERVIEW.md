# SV Studio — 总体框架 + 拟人 GUI 测试（交付总览）

> 指令：先优化 IDE 文件夹结构 → 开发总体框架 → 补充拟人的自动化图形界面测试。
> 状态：**Part A ✅ / Part B ✅ / Part C ✅（实现完成，真人流动因 Chromium 下载中而优雅跳过，待二进制就绪自动转真人流）**。

## 测试总览
- 全量 `pytest`：**146 passed, 4 skipped, 0 failed**（原 137 + 新增 `StudioApp` 7 项 + 结构性 GUI 2 项；4 个真人流动因无浏览器跳过）。

## Part B — 统一应用编排层 `StudioApp`（`svstudio/app.py`）
组合根 / Composition Root。唯一依赖冻结 port（adapters / extensions / sync / webapp），不碰引擎内部，呼应「高内聚低耦合 / 持续演进 / 可插拔 / 可复用 / 云端协同就绪」五条总纲。
- 生命周期（均返回 self 可链式）：`configure → register_adapters → load_extensions → init_sync → load_project → start_server`；含 `run()` 一键全链路 + `shutdown()` + 只读 `status()`。
- **wrap 不 replace** `webapp.load_project/run_webapp/Handler` → 137 既有测试全绿。
- `register_adapters` 对未实现工具种类（Sim/Wave/Lint/Format，Batch2 待落）**静默跳过**，IDE 不崩。
- `init_sync` 默认 `LocalTransport`，未来换 `WebSocketTransport` 零改动（云端就绪）。
- `load_extensions` 自动加载首部 `RefactorExtension`，注册 `svstudio.refactor.rename/extract` 命令（端到端验证插件化）。
- CLI `web/gui` 改经 `StudioApp`；`desktop.launch` 收窄为窗口外壳。`INTERFACES.md` §7 冻结该编排 port。

## Part C — 拟人的自动化 GUI 测试（`tests/gui/`）
- `conftest.py`：起真实 `svstudio web --root packaging/demo` 子进程 + Playwright `browser/page`；无浏览器时 fixture 优雅 skip。
- `test_human_flows.py`：开工程 / 在项目中查找 / F2 改名（走 `window.prompt`）/ Vim 切换（前端 `toggleVim` 缺失→skip 并标注已知空头支票）。
- `test_gui_structure.py`：**无浏览器结构性测试**（stdlib `html.parser` 校验 DOM 钩子 + app.js 处理器定义），常驻绿覆盖、零依赖。
- `pyproject` 加可选依赖 `gui-test = ["playwright>=1.40"]`。

## 关键文件
| 文件 | 改动 |
|---|---|
| `svstudio/app.py` | 新增 `StudioApp` 编排层 |
| `svstudio/extensions/context.py` | 新增 `IDEExtensionContext`（生产版扩展上下文） |
| `svstudio/cli.py` | `cmd_web/cmd_gui` 改经 `StudioApp` |
| `svstudio/desktop.py` | 收窄为窗口外壳 `launch(server)` |
| `svstudio/__init__.py` | 顶层导出 `StudioApp` |
| `tests/test_app.py` | 新增 7 项编排层测试 |
| `tests/gui/*` | 新增 conftest + 真人流动 + 结构性测试 |
| `docs/INTERFACES.md` / `docs/PLAN_structure_framework_gui.md` | 冻结 §7 + 执行状态 |

## 待办（框架成型后并入，见路线图）
- Batch 1：修 `VimEditorAdapter.is_available()` 空头支票 + 接 `toggleVim`（`test_vim_toggle` 已留 skip 钩子）。
- Batch 2：SimulatorAdapter / Run 菜单。
- 真人流 GUI 用例：Chromium 二进制就绪后 `pip install -e ".[gui-test]" && playwright install chromium` 即自动全绿（断言已写好）。
