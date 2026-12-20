# SVStudio 设计哲学（团队共识）

> 本文档与 [`INTERFACES.md`](./INTERFACES.md) 平级：`INTERFACES.md` 冻结"**我们承诺什么**"（接口契约，其中 **§11 语义索引与诊断** 是 core 语义内核的契约面），本文件说明"**我们为什么这么设计**"（原则与取舍）。
> 三文并用，互为闭环（团队共识 = 承诺 ＋ 为何 ＋ 边界）：`INTERFACES.md`（承诺）＋ `DESIGN-PHILOSOPHY.md`（为何）＋ [`ARCHITECTURE-CORE.md`](./ARCHITECTURE-CORE.md)（**什么是 core、core 边界在哪**）。
> 任何架构评审、PR 合并、新能力接入，都应以本文为"尺子"——满足五支柱与五铁律，才谈得上细节。

---

## 0. 一句话核心

现代 IDE / 协作工具的命根子不是"能写代码"，而是：

> **把"人脑里的意图"与"机器验证过的正确"之间的差距，压到最小，并让它可复用、可传递。**

落到工程上，就是五根支柱 + 五条架构铁律。

---

## 1. 五根支柱（Why）

### 支柱一 · 语义理解，不是文本处理
编辑器必须**懂代码**：跳转定义、跨文件重命名、实时诊断、上下文补全。这背后是 LSP + 跨文件符号表。
- 落地点：`svstudio/index.py`（`SymbolIndex`）、`svstudio/diagnostics.py`（`collect_diagnostics`）、`svstudio/server.py`（LSP `publishDiagnostics` / hover）。
- 反例：没有语义层的 IDE，再漂亮也只是"带高亮的记事本"。

### 支柱二 · 可插拔 / 高内聚低耦合
工具能力（编译器、仿真器、linter、格式化、AI）必须能**即插即用、不污染主干**。新增能力 = 新增 adapter / extension + 一行配置，而非改 IDE 主干。
- 落地点：`svstudio/adapters/`（自注册 `AdapterRegistry`）、`svstudio/extensions/`（仅依赖 `ExtensionContext` 契约，可用 `StubExtensionContext` 脱离 IDE 单测）。

### 支柱三 · 实时反馈闭环
诊断红线、保存即编译、改一行立刻知道错在哪——反馈越短，人的上下文切换损耗越小。**快反馈 = 省脑子**。
- 落地点：前端 Monaco markers + 实时诊断面板、`/api/diagnostics`、`/api/chat` 即时响应。

### 支柱四 · 协作 = 隐性知识 → 显式契约
团队工具的真正核心不是聊天框，而是**单一事实源 + 契约稳定 + 可追溯**。
- 落地点：`docs/INTERFACES.md`（冻结接口）、`tests/contract/`（契约测试当闸门）、`scripts/bump_version.py` + `CHANGELOG.md`（版本单源、变更可查）、`.github/workflows/ci.yml`（CI 当质量守门员）。
- 反例：靠"老张记得别动那块"传递知识。

### 支柱五 · 自动化机械活，把人留给判断
编译、仿真、lint、打包、发版——确定性工作全部交给流水线。人的价值在**设计决策**，不在"敲命令等结果"。
- 落地点：`Makefile`（`make ci-local`）、`scripts/release.py`、`uv build`、CI 矩阵（exe / vsix 由 `v*` tag 触发）。

---

## 2. 五条架构铁律（How — 验收底线）

| # | 铁律 | 含义 | 对应落地点 |
|---|------|------|-----------|
| 1 | **高内聚低耦合** | 组件职责单一；跨层仅经 `INTERFACES.md` 契约通信，禁止跨层直依赖实现 | 所有 adapter / extension 边界 |
| 2 | **架构持续演进** | 新增能力 = 新增 adapter/extension + 配置一行，**不改主干**（Strategy+Factory + 自注册） | `adapters/base.py` 注册表、`extensions/api.py` |
| 3 | **功能可插拔** | 外部能力经 `AdapterRegistry`（kind+name 切换）或 `ExtensionContext`（命令/视图贡献）接入，active 由 `tools.toml` 驱动 | `adapters/tools.toml` 的 `active` |
| 4 | **可被别的工具复用** | adapter 是独立 Python 类；extension 只依赖 `ExtensionContext`，可 `StubExtensionContext` 脱 IDE 单测——不绑定本 IDE 私有 API | `extensions/testing.py` |
| 5 | **云端协同就绪** | 协同走 `sync/` 的 `SyncTransport` 抽象层（已实现 `local`），网络实现后期可替换，不改动上层 | `svstudio/sync/base.py`、`svstudio/sync/local.py` |

### 须持续盯防的耦合风险（每批 PR 前自查）
- 任何 adapter 的 `is_available()` **必须真实探测**，禁止"假设可用"的空头支票。
- 工具类能力（compile / simulate / lint / wave）**必须经 `AdapterRegistry` 取 active adapter**，禁止在 webapp 里硬写子进程调用。
- 未来能力（AI Chat 等）须做成 adapter / extension，不得硬编码进前端/后端主干。
- **契约变更先改 `INTERFACES.md` 再实现**——`tests/contract/` 会当场抓出漂移（L2 的 `SymbolIndex` 就曾漏冻，被契约测试逮到）。

---

## 3. 与协作工具同理（横向共识）

把这五支柱抽象掉"IDE"二字，就是一切团队工具的核心：

- **单一事实源**：一个版本、一份接口、一份真相，不要散落多处的副本。
- **契约稳定 > 实现炫酷**：对外承诺的接口冻住了，内部怎么重构都不影响协作者。
- **流水线替人盯质量**：把"记得跑测试"变成"CI 不绿不让合"。
- **可追溯**：谁改了什么、为什么改，有历史可查（`CHANGELOG` / git log）。

> 选型/自研时只问一句：**它能不能让"对的人，在对的时刻，拿到对的、验证过的上下文"？** 能，就是现代工具；不能，就是高级记事本。

---

## 4. 评审纪律（怎么用这份文档）

1. **新能力接入**：先问"它走 adapter 还是 extension？"——若答案变成"改主干"，先回来读支柱二/铁律 2。
2. **改接口前**：先更新 `INTERFACES.md`，再写代码；契约测试不绿不许合。
3. **PR 自查清单**：铁律 1–5 是否全部满足？`is_available()` 真探测？工具调用经注册表？新增机械活是否进了流水线？
4. **文档漂移即 bug**：本文件、`INTERFACES.md` 或 `ARCHITECTURE-CORE.md` 任一与代码不符，视同缺陷，当场修（三文互为闭环，任一漂移即破坏共识）。

---
*本文档为团队共识，随架构演进而更新；更新须同步评审纪律第 4 条。*
