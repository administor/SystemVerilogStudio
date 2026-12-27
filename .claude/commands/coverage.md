---
description: Run pytest coverage for SystemVerilogStudio and raise coverage on weak modules
argument-hint: [module-or-path or "all"] [--min N]
---
Use the `svstudio-test-coverage` skill.

任务：分析并提升 $ARGUMENTS 的测试覆盖率（默认全量 `svstudio`）。

步骤：
1. 若缺少 `pytest-cov`，先 `uv pip install pytest-cov`。
2. 运行 `python scripts/coverage_report.py --html`（或加 `--pytest-args` 聚焦），
   读取 `deliverables/coverage/latest/summary.json` 的总体覆盖率和低覆盖文件。
3. 针对有业务意义的未覆盖分支补充行为级测试（成功/失败/边界/Windows 路径），
   禁止用 `# pragma: no cover` 刷分。
4. 重跑聚焦测试与完整套件；报告 baseline → 提升后覆盖率、新增测试列表。
   除非我要求，不要 commit/push。
