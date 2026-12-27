---
description: 按 DDD 与设计模式准则审查功能/模块/当前 diff
argument-hint: <路径或功能描述，默认当前 git diff>
---
使用 `systemverilog-studio` skill，依据 `docs/ARCHITECTURE_GUIDELINES.md`（尤其 §7 评审清单）。

对象：$ARGUMENTS

输出：
1. 上下文与通用语言：术语是否一致、有无同义词漂移。
2. 分层与依赖：domain 是否纯逻辑；业务规则是否误入 HTTP 路由/前端 JS；有无新增全局可变状态。
3. 模式落点：Ports&Adapters / Registry+Factory / Strategy / Composition Root 是否复用而非重复造轮子。
4. 契约与可插拔：是否经 `AdapterRegistry` / `ExtensionContext`；`is_available()` 是否真实探测；契约文档是否同步。
5. 每一项给「通过 / 风险 / 建议修改」，并附具体文件与行号。
