## 变更摘要

<!-- 这个 PR 解决什么问题？对用户可见的行为变化是什么？ -->

## DDD / 设计说明（默认要求，见 docs/ARCHITECTURE_GUIDELINES.md）

- **用例 / 限界上下文**：
- **通用语言术语**：
- **领域模型（值对象 / 实体 / 领域服务）**：
- **应用服务 / 端口与适配器（ACL）**：
- **选用的最小设计模式集合**：
- **分层与依赖方向检查**（domain 保持纯逻辑；路由/前端不含业务规则；无新增全局可变状态）：

## 测试证据

- [ ] `make lint` 通过（node --check + compileall）
- [ ] `make contract` 通过（公共契约未破坏，或已先更新 `docs/INTERFACES.md`）
- [ ] `make test` 通过（附失败/跳过说明）
- [ ] `make coverage` ≥ 20%（新代码已补测试，无 `# pragma: no cover` 刷分）；涉及验证链路附 `make e2e` 结果
- [ ] `make gui-test` / `make selftest` / `make regress`（涉及 UI / 仿真 / 回归时附结果）
- [ ] 长任务具备真实取消/超时/错误路径测试（如涉及）

## 契约、UI 与文档

- [ ] 公共 API / 配置键 / 事件变更已更新 `docs/INTERFACES.md` 与 `tests/contract/`
- [ ] UI 新文案已翻译 en（默认）/ de / zh；使用设计 token；保持离线无外链
- [ ] 无占位/假按钮/假取消/误导文案；错误可行动
- [ ] `CHANGELOG.md` 已更新（用法变化同步 `README.md`）

## 风险与回滚

<!-- 风险点、兼容性影响、回滚方式 / 后续任务 -->
