---
description: Implement or fix a SystemVerilogStudio feature end-to-end (DDD + patterns, contract-first, tests, docs)
argument-hint: <feature or bug description>
---
Use the `svstudio-feature-dev` and `svstudio-ddd-patterns` skills; follow
`docs/ARCHITECTURE_GUIDELINES.md` by default.

任务：$ARGUMENTS

流程：
1. 读 `docs/ARCHITECTURE_GUIDELINES.md`、`docs/INTERFACES.md` 与相关模块；确认限界上下文、
   通用语言术语、分层（domain / application / ports / adapters / presentation）与现有测试。
2. 先写简短设计说明：用例、领域模型（值对象/实体/领域服务）、端口与防腐层、
   选择的最小设计模式集合、依赖方向检查（禁止业务规则进路由/前端，禁止新增全局可变状态）。
3. 若涉及公共契约，先更新 `docs/INTERFACES.md` 与 `tests/contract/`。
4. 先写领域/契约测试，再实现最小正确改动；长任务实现为带真实取消的 Job 状态机；
   避免字符串替换式重构，使用解析树节点。
5. 跑聚焦测试 → 全量 pytest → `python -m svstudio.selftest`（涉及发行/前端时加
   `node --check`、三语 i18n、`scripts/verify_delivery.py`、必要时重建 exe 并跑
   `scripts/release_selftest.py`）。
6. 对照 `docs/ARCHITECTURE_GUIDELINES.md §7` 评审清单自检，更新 `CHANGELOG.md`
   （及 `README.md` 若用法变化），清理临时文件，汇报改动、设计说明与测试结果。
   除非我明确要求，不要 commit/push。
