---
description: 端到端实现或修复一个 SystemVerilogStudio 功能（DDD + 契约先行 + 测试 + 文档）
argument-hint: <功能或 Bug 描述>
---
使用 `systemverilog-studio` skill；遵循 `docs/ARCHITECTURE_GUIDELINES.md` 与 `docs/INTERFACES.md`。

任务：$ARGUMENTS

流程：
1. 先读契约与准则，确认限界上下文、通用语言、分层落点与现有测试；公共契约变化先改 `docs/INTERFACES.md` + `tests/contract/`。
2. 输出 3–8 行设计说明（用例/模型/端口/最小模式集合），再实现领域 → 应用 → adapter → presentation。
3. 禁止：webapp 硬写子进程、恒真 `is_available()`、新增全局可变状态、硬编码开发机绝对路径、静态链接 GPL/LGPL 二进制。
4. 验证：`make lint && make contract && make test`，涉及覆盖率/UI/验证链路补 `make coverage` / `make gui-test` / `make e2e`。
5. 更新 `CHANGELOG.md`（用法变化同步 `README.md`），检查 `docs/ARCHITECTURE_GUIDELINES.md §7` 评审清单。
