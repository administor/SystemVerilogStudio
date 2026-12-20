# SV Studio — 全量测试套件回归修复（2026-07-20）

## 本轮做了什么
接上一轮"结构优化→总体框架→拟人 GUI 测试"的收尾验证。上一轮修复了 27 失败回归（event-loop 泄漏、TestWebConfig 路径、GUI 缺 `#projectName`），全量跑完发现**还有第 4 个隐藏问题**——本次定位并修复。

## 第 4 个回归：GUI 套件非幂等（test pollution）
- **现象**：Chromium 下载完成后 GUI 转真实跑，全量 `pytest` 报 `1 failed, 148 passed, 1 skipped`。挂的是 `tests/gui/test_human_flows.py::test_rename_flow`（`wait_for_function` 等"重命名完成"超时 15s）。
- **根因**：`test_rename_flow` 通过 `doRename()` 把 demo 里的 `clk` 重命名为 `clk_renamed` **写回共享 fixture `packaging/demo/top.sv`**，且从不还原。而 `studio_server` 直接服务这份共享 demo。
  - 第一次跑：改名成功，demo 被污染。
  - 之后每次跑：光标下已是 `clk_renamed`，而测试用 `dialog.accept("clk_renamed")` 答字面量（=同名不重命名），`doRename` 判定无操作、不打印"重命名完成" → 永久超时。
  - 结论：**套件跑通一次后永远挂**，丧失可重入性。
- **修复**：
  1. `tests/gui/conftest.py` 的 `studio_server` 改为 `shutil.copytree(DEMO_ROOT, mkdtemp()/"demo")` 起**临时副本**服务，teardown `shutil.rmtree` 清掉；repo 内 demo 永不被污染，每次会话从干净 demo 开始。
  2. 还原被污染的 `packaging/demo/top.sv`（`clk_renamed` → `clk`）。
- **验证**：`py_compile conftest.py` OK；GUI 子集 `3 passed, 1 skipped`（原 `1 failed`）；全量 `149 passed, 1 skipped, 0 failed`（8 警告均为既有的 jwt 密钥长度/资源回收类，非失败）。

## 当前套件总览
- **149 passed / 1 skipped / 0 failed**（~87s）。
- 1 skipped = `test_vim_toggle`：前端 `toggleVim()` 未接线（已知缺口，对应 `VimEditorAdapter.is_available()` 空头支票，待 Batch1 修）。
- 分层：146 单测/云测 + 3 GUI 真人流动（open_project / find_in_files / rename_flow）+ 无浏览器结构性测试常驻绿。

## 经验沉淀
凡 GUI/E2E 测试要对源文件落盘改写，必须服务**隔离副本**（temp dir / 独立 fixture），绝不能动 repo 内共享样例，否则污染会让整套管测试丧失可重入性。

## 下一步（待确认）
- **Batch1**：修 `VimEditorAdapter.is_available()` 空头支票（真实探测 `web/vendor/monaco-vim`）+ 前端 `toggleVim()` 接线，消除 vim_toggle 的 skip。
- **Batch2**：SimulatorAdapter / Run 菜单（见 `docs/PLAN_next.md`）。
- 临时调试文件 `_debug_gui.py` / `_compile_check.py` 已清理。
