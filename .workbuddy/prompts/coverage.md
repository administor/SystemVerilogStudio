---
description: 测量并提升 SystemVerilogStudio 的 Python 测试覆盖率（CI 门禁 20%）
argument-hint: <模块或路径或 all> [--min N]
---
使用 `systemverilog-studio` skill。

任务：分析并提升 $ARGUMENTS 的测试覆盖率（默认全量 `svstudio`）。

步骤：
1. `python scripts/coverage_report.py --html`（或 `--pytest-args` 聚焦），读 `deliverables/coverage/latest/summary.json`。
2. 优先补失败/取消/边界/Windows 路径分支的行为测试；**禁止用 `# pragma: no cover` 刷分**。
3. 复跑 `python scripts/coverage_report.py --html --min 20`（当前基线 21.61%；目标路线 20→35→55→70）。
4. 若提高门槛，同步 `ci.yml`、`Makefile`、`docs/DEVELOPMENT_WORKFLOW.md`、`CONTRIBUTING.md`、PR 模板。
