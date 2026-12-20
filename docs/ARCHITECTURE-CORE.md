# SVStudio 目标 Core 架构（冻结草案 v0.1.0）

> 三文并用，互为闭环（团队共识 = 承诺 ＋ 为何 ＋ 边界）：
> - [`DESIGN-PHILOSOPHY.md`](./DESIGN-PHILOSOPHY.md) —— 为什么这样设计（五支柱 + 五铁律）。
> - [`INTERFACES.md`](./INTERFACES.md) —— 我们承诺什么（接口契约，Single Source of Truth）；其中 **§11 语义索引与诊断** 正是本文件 `core/` 语义内核（`SymbolIndex` / `collect_diagnostics` / `SemanticCore`）对外冻结的契约面。
>
> 本文件回答一个更底层的问题：**什么是 core，什么不是。** 它是对
> "从 SV 重构工具长成 SV 开发全套件" 这一 pivot 的架构回应。

---

## 0. 动机：为什么现在的 core 名不副实

SVStudio 起点是 "一个 SV 重构工具"，因此 `svstudio/core.py` 的
`RefactoringCore` 天然站在了代码中心。但全套件的语义里，**重构只是
feature 之一**（与 Simulate / Lint / Wave / Chat / Git 平级），不该是
core。

现实代码证明确实如此漂移了：

| 证据 | 文件:行 | 问题 |
|---|---|---|
| `RefactoringCore` 仍被注入为 IDE 的核心 | `app.py:193` `IDEExtensionContext(core=RefactoringCore(backend="auto"))` | core 名分被重构引擎占据 |
| Kernel 也把 `RefactoringCore` 当 core 校验 | `kernel.py:101` `if not isinstance(core, RefactoringCore): core = RefactoringCore(...)` | 同上，且强耦合类型 |
| `/api/chat` 绕过 aichat 扩展直接硬编码 | ~~`webapp.py:604-608` `from .chat import chat`~~ **已修复（步骤 4）**：改为经 `aichat` 扩展注册的 `POST /api/chat` 路由分发，trunk 不再硬编码聊天后端 | 破坏铁律 #2/#3（可插拔），已存在的 `extensions/aichat` 扩展形同虚设 |
| `webapp.py` 曾为上帝处理器 | ~~`_api_get` + `_api_post` 共 35+ 个 `if route ==` 分支~~ **已修复（步骤 5）**：改为基于 `_GET_ROUTES`/`_POST_ROUTES`/`_PUT_ROUTES` 路由表的薄分发层（`_dispatch` + `_r_*` handler），每加套件功能只增一条表项，不再往主干塞分支 | 每次加套件功能就往主干塞分支，core 名实皆胖 |
| 重构被双重实现 | `core.py:RefactoringCore` **与** `extensions/refactor/RefactorExtension` 并存 | 重构既在 core 又在扩展，边界混乱 |

**结论**：不是 "要不要改 core"，而是 "**core 的定义错了**"——该扶正的是
**语义模型**，该降级的是 `RefactoringCore`。本文件把正确边界钉死。

---

## 1. 现代参考模型（为什么这样选）

| 参考 | core 是什么 | 关键原则 |
|---|---|---|
| **IntelliJ Platform** | **PSI（Program Structure Interface）= 语言无关语义模型 + 索引 + 增量分析** | "PSI powers a lot of functionalities... code inspections, find usages, **and code rewriting, for refactorings**." —— 重构是建在 PSI 之上的 feature，永不是 core |
| **VS Code** | **语言无知的宿主 + 协议客户端**（智能全甩给 LSP 进程） | "Language Servers can be implemented in any language and run in their own process." —— core 对语言无知，智能通过 LSP(JSON-RPC) 委托 |
| **Eclipse Theia** | **DI 容器 + 贡献点（contribution points）** | "Extend through contribution points, not patches... patching core is almost never necessary." —— 扩展通过贡献点注册，core 几乎不用碰 |

### 三家的共同内核（SVStudio 直接复用）
1. **core = 语义模型**（PSI 生产者），而不是任何具体功能。
2. **core 通过协议/契约对外暴露**（LSP = 语言智能的契约）。
3. **一切功能 = 贡献/扩展**（feature 建在 core 之上，可插拔、可关、可换）。

---

## 2. SVStudio 的目标 core 定义

```
                        ┌─────────────────────────────────────────┐
                        │                 CORE                      │
                        │  (语言无关语义模型，永不为加套件而改)        │
                        │                                           │
                        │  engine.py     解析/AST/list_definitions   │  ← PSI producer
                        │  index.py      SymbolIndex 跨文件索引      │
                        │  diagnostics.py 语义分析/inspection        │
                        │  symbols.py     符号数据模型               │
                        │  services.py    Facade: parse/symbols/     │
                        │                 diagnostics/rename/        │
                        │                 references/hover/format    │
                        │                                           │
                        │  ExtensionContext.core = 上述 facade       │  ← 注入的是语义模型
                        └───────────────┬───────────────┬───────────┘
                                        │ 协议           │ 贡献点
                                        ▼               ▼
                        ┌──────────────────────┐   ┌──────────────────────────┐
                        │  server.py (LSP)      │   │  adapters/  (外部工具)     │
                        │  diagnostics/hover/   │   │  sim / lint / wave /      │
                        │  rename/references    │   │  format / editor          │
                        └──────────────────────┘   └──────────────────────────┘
                                        ▲               ▲
                                        │               │
                        ┌───────────────┴───────────────┴───────────────────────┐
                        │  features/ (语言 feature，与 adapters 平级)            │
                        │    refactoring.py  ← 原 core.py 迁此（降级为 feature） │
                        │    simulate / lint / wave / ...                       │
                        ├───────────────────────────────────────────────────────┤
                        │  extensions/ (平台能力 = 贡献点)                       │
                        │    aichat/  refactor/  git/  sync/  recommend/        │
                        │    通过 ExtensionContext.register_command/view 接入   │
                        ├───────────────────────────────────────────────────────┤
                        │  webapp.py  (薄分发层：register_route，只分发不改 core) │
                        └───────────────────────────────────────────────────────┘
```

### 2.1 什么属于 CORE（冻结，永不改动以加套件功能）
- `engine.py` —— 解析 / AST / `list_definitions`。新增语言特性在此，但**不**为"加一个套件按钮"而改。
- `index.py` —— `SymbolIndex` 跨文件语义索引。
- `diagnostics.py` —— 语法 + 语义分析（inspection）。
- `symbols.py` —— 符号数据模型。
- `services.py`（建议新增）—— 把上面统一成 **Service Facade**，作为 `ExtensionContext.core` 注入对象。**替代现在的 `RefactoringCore` 占位**。

### 2.2 什么不是 CORE（一律走 feature / adapter / extension）
- **重构** (`RefactoringCore`) → 降级为 `features/refactoring.py`（或 `extensions/refactor/` 已有 shell），消费 core facade。
- **仿真 / lint / 波形 / 格式化 / 编辑器** → `adapters/`（已规范，不动）。
- **AI Chat / Git / Sync / Recommend** → `extensions/`（已存在 `aichat`/`refactor` 扩展骨架，需补全接线）。
- **HTTP 路由** → `webapp.py` 只做 `register_route` 分发，业务逻辑在 feature/extension 内。

---

## 3. 当前状态地图（实测，非臆测）

### 3.1 已经对的部分（保留，不回退）
- ✅ **扩展模型已存在**：`extensions/api.py`（`ExtensionContext.register_command/register_view`）、`extensions/testing.py`（`StubExtensionContext` 可脱离 IDE 单测）、`extensions/aichat/`、`extensions/refactor/` 带 `manifest.json`。
- ✅ **adapter 注册表已规范**：`adapters/base.py` 的 `ToolKind` / `ToolAdapter` / `AdapterRegistry.register/create/names`。
- ✅ **LSP 服务已存在**：`server.py` 暴露 `publishDiagnostics / hover / rename / references / documentSymbol`。
- ✅ **加载机制已存在**：`app.py:28` `app.load_extensions()`、`kernel.py:98` `load_extensions()`。

### 3.2 漂移点（本文件要消除的）
1. **`RefactoringCore` 仍占 core 名分**（`app.py:193`、`kernel.py:101`）。
2. **重构双重实现**：`core.py:RefactoringCore` 与 `extensions/refactor/RefactorExtension` 并存 → 收敛到单一来源。
3. **`/api/chat` 硬编码**（`webapp.py:604-608`）绕过已有 `aichat` 扩展 → **已修复（步骤 4）**：`aichat` 扩展经 `register_route` 贡献 `POST /api/chat`，webapp 通过 `_extension_route` 分发，删除 `from .chat import chat` 硬编码。
4. **`webapp.py` 上帝处理器**（35+ 路由分支）未表化 → **已修复（步骤 5）**：改为基于 `_GET_ROUTES`/`_POST_ROUTES`/`_PUT_ROUTES` 路由表的薄分发层，每加功能只增一条表项。

---

## 4. 目标目录（建议，非强制重命名所有文件）

```
svstudio/
  core/                      # 新增：语言无关语义模型 = 真正的 core（永不动）
    __init__.py              # 导出 SemanticCore facade
    engine.py                # 解析/AST/list_definitions   ← PSI producer
    index.py                 # SymbolIndex 跨文件索引
    diagnostics.py           # 语义分析/inspection
    symbols.py               # 符号数据模型
    services.py              # SemanticCore facade（注入 ExtensionContext.core）
  server.py                  # LSP server：把 core.services 暴露为协议
  features/                  # 语言 feature（与 adapters/extensions 平级）
    refactoring.py           # 原 core.py 迁此，注册为 feature
  adapters/                  # 外部工具（已规范，不动）
  extensions/                # 平台能力 = 贡献点（已存在，补全接线）
    aichat/  refactor/  git/  sync/  recommend/
  webapp.py                  # 薄分发层（register_route），只分发不改 core
```

**为什么适合 SVStudio 而非照搬**：
- IntelliJ 的 PSI 是多语言语义模型，SVStudio 只有 SV 一种语言 → `core/` 比 PSI 简单得多，但 "**语义模型是 core、feature 建其上**" 这条原则完全通用。
- VS Code 的 LSP 契约**已有**（`server.py`），只需让 UI 统一走它、别再直连 engine。
- Theia 的 "贡献点" 用 `adapters/` 的 registry + `extensions/` 的 `ExtensionContext` 就能实现，**不必上 DI 框架**（Python 场景过度设计）。

---

## 5. 迁移计划（增量、带测试、core 零改动）

| 步骤 | 动作 | 风险 | 验证 |
|---|---|---|---|
| 1 | **✅ 已落地（2026-07-23）**：`core.py` 转为 `svstudio/core/__init__.py`（`RefactoringCore` 导出不变，6 处依赖零改动），新增 `core/services.py:SemanticCore` 语义门面 + 语义模块重导出（`SVEngine`/`SymbolIndex`/`collect_diagnostics`/`SEVERITY_*`） | 低 | `import svstudio.core` 全绿；契约 + 核心消费层 53 测试通过（仅 2 个 teardown 受沙箱 safe-delete 限制，非回归） |
| 2 | **✅ 已落地（2026-07-23）**：`app.py` / `kernel.py` 的 `core=RefactoringCore(...)` 注入改为 `core=SemanticCore(...)`；扩展契约 `api.py`/`context.py`/`testing.py` 的 `get_core()` 返回类型由 `RefactoringCore` 改为 `SemanticCore`；`refactor` 扩展的 `_rename`/`_extract` 现从 `SemanticCore` 取重命名/提取能力（不再返回 core 占位） | 低（仅改注入对象 + 类型注解） | `StubExtensionContext` 单测 + 契约测试 `SemanticCore` 入表 + `import svstudio.core` 全绿 |
| 3 | **✅ 已落地（2026-07-23）**：`RefactoringCore` 类整体迁到 `svstudio/features/refactoring.py`（`svstudio.core` 仅做兼容 re-export，消除 core 内重复实现）；`ports/refactoring.py` 直接 import 自 `features`；新增 `tests/unit/test_ext_refactor.py` 锁定"单一实现归属 + 扩展消费 SemanticCore" | 中（需对齐 API） | `test_ext_refactor` + `test_ports` + 契约测试 `svstudio.core.RefactoringCore` 入表 |
| 4 | **✅ 已落地（2026-07-23）**：`webapp.py` `/api/chat` 改为调用 `aichat` 扩展经 `register_route` 贡献的路由；删除 `from .chat import chat` 硬编码；聊天后端从 trunk 的 `svstudio/chat.py` 完全迁进扩展自身（`extensions/aichat/backend.py`），`svstudio/chat.py` 已删除 | `webapp.py:604-608` 硬编码已消除 | `test_chat.py` 端到端经扩展路由 + `test_ext_aichat.py` 路由注册锁 + `test_chat.py` 后端单测 |
| 5 | **✅ 已落地（2026-07-23）**：`webapp.py` 的 35+ `if route ==` 上帝链改为基于 `_GET_ROUTES`/`_POST_ROUTES`/`_PUT_ROUTES` 路由表的薄分发层（`Handler._dispatch` + `_r_*` handler，返回 `(status, body[, ctype])`）；扩展路由仍优先（`_extension_route`）；新增 `tests/unit/test_webapp_routes.py` 锁路由表完整性 / 404 / 守卫 / 扩展优先 | 主干不再有硬编码分支，每加套件功能只增一条表项 | `test_webapp_routes.py` 锁测试 + `test_webapp_*` 全绿（33 passed） |
| 6 | **✅ 已落地（2026-07-23）**：文档闭环——本文件 + `INTERFACES.md` §11 + `DESIGN-PHILOSOPHY.md` 三文互引（header 互为链接、§11 标注为 core 语义内核契约面、DESIGN-PHILOSOPHY §4 评审纪律纳入三文漂移共查） | 无 | 三文并用、互为闭环 |

> 每一步可独立 PR、独立回滚。**步骤 1–6 全部完成**：core 包化 + `SemanticCore` 门面（步骤 1）；`ExtensionContext.core` 注入切到 `SemanticCore`（步骤 2）；`RefactoringCore` 降级为 `features/refactoring.py` 单一归属（步骤 3）；`/api/chat` 改经 `aichat` 扩展 `register_route` 贡献、删除 `from .chat import chat` 硬编码（步骤 4）；`webapp.py` 35+ `if route==` 上帝链改为路由表薄分发层（步骤 5）；`ARCHITECTURE-CORE.md` + `INTERFACES.md` §11 + `DESIGN-PHILOSOPHY.md` 三文互引评审闭环（步骤 6）。**架构漂移全部消除，core = 语义模型 在运行时、代码组织与文档共识上均已生效。**

---

## 6. 评审红线（PR 自查清单）

- [ ] 新增套件功能时，`svstudio/core/`（语义模型）**未被修改**？
- [ ] 新能力走 `adapters/`（工具）或 `extensions/`（平台能力），**未**硬塞进 `webapp.py` 分支？
- [ ] `ExtensionContext.core` 注入的是 `SemanticCore`，**不是**某个具体 feature？
- [ ] 改了对外接口？→ 先改 `docs/INTERFACES.md`，契约测试不绿不许合。
- [ ] 新增扩展带 `manifest.json` + 经 `register_command/register_view` 接入？

---

## 7. 一句话总结

> **Core = 语义模型（PSI 内核）+ 协议（LSP 契约）+ 贡献点（Theia 式可插拔）。**
> **重构、仿真、Chat 都是建在 core 之上的 feature，不是 core 本身。**
> 把 `RefactoringCore` 从 core 降级、把 `webapp.py` 瘦成薄分发层，
> 架构就对得起了设计哲学——而且这些都已 90% 具备，只是没扶正。
