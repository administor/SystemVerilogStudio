---
description: 对完整 SystemVerilog/UVM 验证工程执行编译、仿真、波形与覆盖率 E2E 或批量回归
argument-hint: <工程根目录> [--tests t1,t2] [--list regress.list]
---
使用 `systemverilog-studio` skill；可用 MCP `svstudio_*` 工具或 CLI。

任务：对 $ARGUMENTS 执行真实验证。

步骤：
1. 检查 `.svproject.json`、`filelist`、UVM `uvm_home` 与 `verilator_root`；路径应可从仓库相对解析，禁开发机硬编码。
2. 全链路 E2E：`python scripts/real_project_e2e.py --project <root> --in-place --tests ... --report deliverables/real-project-e2e.json`，核对编译、UVM verdict（`--- UVM Report Summary ---` 且 ERROR/FATAL=0）、VCD 波形渲染、覆盖率证据≥2 独立来源。
3. 批量用例：`SystemVerilogStudio regress --root <root> --list regress.list --jobs 4 --timeout 600 --gate 1.0 --report regress_report.html`。
4. 沙箱限制子进程写工作区外目录时，先把工程源码复制到工作区内再跑；并行任务使用不同 `--basetemp`。
