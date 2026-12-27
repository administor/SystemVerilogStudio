# Contributing to SystemVerilogStudio

感谢参与 SystemVerilogStudio 开发。本项目按大型工程流程运作：**DDD + 设计模式默认准则、
契约优先、自动化 CI 闸门、可验证交付**。开始之前请先阅读：

- [docs/ARCHITECTURE_GUIDELINES.md](docs/ARCHITECTURE_GUIDELINES.md) — DDD + 设计模式默认开发准则
- [docs/DEVELOPMENT_WORKFLOW.md](docs/DEVELOPMENT_WORKFLOW.md) — 分支、PR、CI、覆盖率、发布流程
- [docs/INTERFACES.md](docs/INTERFACES.md) — 公共接口契约真相源
- [CLAUDE.md](CLAUDE.md) — 开发指南与 Skills/MCP/提示词索引（AI 协作必读）

## 快速开始

```bash
# 依赖：Python 3.10+、uv、Node.js 20+（前端语法检查）、GNU make（Windows 可在 Git Bash 中把 Cygwin bin 加入 PATH）
make bootstrap        # uv sync --extra test --extra gui-test
uv run playwright install chromium
make hooks            # 启用 .githooks/pre-commit（语法 + 契约测试）
```

## 日常开发循环

```bash
git switch -c feat/<area>-<summary>        # 或 fix/... refactor/... docs/...
# 1) 先做 DDD 设计说明：用例/上下文/模型/端口/模式（见 ARCHITECTURE_GUIDELINES §6）
# 2) 契约变化先改 docs/INTERFACES.md 与 tests/contract/
# 3) 写测试 → 实现 → 本地验证
make lint
make contract
make test
make ci-local   # 快速 CI 对齐（lint + contract + test + selftest）
```

提交前请确认 `make coverage` 不低于门槛（当前 20%，见 workflow 文档）、长任务有真实取消、
UI 文案三语齐全、无占位/假实现，并更新 `CHANGELOG.md`。PR 描述请使用
`.github/PULL_REQUEST_TEMPLATE.md` 的清单。

## 分支与发布

- `master` 受保护：所有变更通过 PR 合入，必需状态检查为 **`all-checks`**（见 CI workflow）。
- 标签 `vX.Y.Z` 触发原生构建（wheel / exe / vsix）与 GitHub Release 资产发布；
  发布前按 `docs/DEVELOPMENT_WORKFLOW.md` 执行四证闸门与 `scripts/release_selftest.py`。

## 许可证

贡献代码即表示同意以项目当前许可（非商业使用，商用需授权，见 [LICENSE](LICENSE)）发布；
并确认不引入不兼容许可证的第三方代码 / 二进制。
