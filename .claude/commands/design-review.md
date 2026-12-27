---
description: Review a feature/module/diff against DDD and design-pattern guidelines
argument-hint: [path or feature description]
---
Use the `svstudio-ddd-patterns` skill and `docs/ARCHITECTURE_GUIDELINES.md`.

对象：$ARGUMENTS（未指定则审查当前 `git diff` 与相关模块）。

请输出：
1. **上下文与语言**：涉及的限界上下文、领域术语是否一致；是否存在同义词漂移。
2. **分层与依赖**：domain / application / ports / adapters / presentation 是否各归其位；
   domain 是否保持纯逻辑；路由/前端是否夹带业务规则；是否新增全局可变状态。
3. **战术建模**：值对象/实体/聚合/领域服务/仓储/ACL 是否合理，不变量与错误路径是否明确。
4. **模式审查**：使用了哪些模式、是否恰当最小；是否存在 God class、贫血模型、
   过度抽象、泄漏外部工具细节、假取消/假按钮等反模式。
5. **差距与改进建议**：按 P0/P1/P2 列出具体文件/行号与建议重构方案（给出目标模式与分层）。
6. **测试缺口**：应补的领域单元测试、端口契约测试、失败/取消/边界测试。
7. 若我要求，则按建议直接实施修复并运行验证；否则只输出评审报告，不修改代码。
