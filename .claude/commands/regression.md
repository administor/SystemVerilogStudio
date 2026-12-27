---
description: Run batch SystemVerilog test-case regression and verify the report
argument-hint: <project-root> [list=regress.list] [jobs=4] [gate=1.0]
---
Use the `svstudio-regression` skill.

任务：对工程 $ARGUMENTS 执行用例批量回归。

步骤：
1. 检查工程 `.svproject.json`、`regress.list` 与测试用例；缺列表则帮助生成列表
   （每行 `top_module tb.sv`）。
2. 通过 CLI 或 MCP `svstudio_run_regression` 运行批量回归（并发 jobs、单用例 timeout、
   gate 门禁），生成 HTML 报告。
3. 对失败用例分析日志/波形，修复根因（RTL/TB/配置），只重跑失败集直到全绿。
4. 若为 UVM 工程（如 `<path-to-your-axi4-verification-project>`），
   使用项目回归脚本或 `scripts/release_selftest.py` 验证 release exe 全流程。
5. 汇总 total/passed/failed/gate、报告路径与剩余风险；不要 commit/push 除非我要求。
