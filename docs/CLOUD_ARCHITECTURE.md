# 云端协同重构平台 — 扩展架构设计（基于现有 svstudio）

> 目标：在现有 **本地 / 单机** 的 `svstudio`（引擎 + CLI + LSP + Studio 前端 + VSCode/JetBrains 插件）之上，
> 扩展出 **云端 IDE + 百人协同 + 全量审计 + 导出 + 云端仿真 + 回归 + 本地导入 + Git/SVN 双仓库** 的能力。
> 本文明确各功能模块的职责、相互依赖关系与数据流，并给出关键架构决策（ADR）与分阶段路线。

---

## 0. 设计原则

1. **复用内核，不重写**：现有 `svstudio.engine / analysis / graph / recommend / refactor` 是**纯 Python、无状态**的核心，
   云端直接作为「重构计算核心」复用，正确性保证与本地完全一致。
2. **本地能力 = 云端的「离线单租户模式」**：云端平台是本地模式的「超集」，二者共用同一引擎与前端。
3. **仓库即真相源（VCS-as-source-of-truth）**：代码以 Git（及 SVN 镜像）为准，云端工作副本只是缓存。
4. **写操作即事件**：所有变更走事件总线 → 审计服务落盘，天然获得可追溯 / 可回溯。
5. **并发用分支，而非 OT/CRDT**：RTL 重构是粗粒度操作，Git 分支 + 合并队列足以支撑百人协同。

---

## 1. 现状评估：哪些可直接复用，哪些必须新建

| 现有模块 | 云可移植性 | 处理方式 |
|----------|-----------|----------|
| `svstudio.engine`（SVEngine） | ✅ 无状态，输入 `project: Dict[str,str]` | **直接复用**为云端「重构计算核心」 |
| `analysis` / `graph` / `recommend` | ✅ 纯函数式 | **直接复用**（度量 / 类图 / 推荐） |
| `refactor.rename_at(..., apply=False)` | ✅ 已支持不落盘 | 云端用它**只计算编辑**，由服务层持久化 |
| `svstudio/web`（VSCode 风格 Studio 前端） | ✅ 纯前端 | **复用为 Cloud Studio**，仅把 API 指向云端 |
| `server.py`（svls LSP）/ `cli.py` | 🟡 单机进程 | 云端由「重构服务」替代；LSP 仍可本地代理 |
| `history.py`（HistoryStore：本地 SQLite） | ❌ 文件级、单用户 | **被「事件溯源审计服务」替代**（多租户、不可变） |
| `webapp.py`（stdlib HTTP 单机后端） | 🟡 单机 | 云端由 API 网关 + 微服务替代 |

**结论**：核心算法 100% 复用；需要新建的是「云平台层」（多租户、协同、审计、仿真、回归、VCS 网关、导出）与「数据平面」（对象存储 / 事件总线 / 元数据库）。

---

## 2. 目标架构总览（C4 容器级）

```
┌──────────────────────────────────────────────────────────────────────────────┐
│  客户端层                                                                       │
│  [ 浏览器 Cloud Studio ]   [ 本地导入代理(桌面/CLI) ]   [ VSCode / JetBrains 插件 ] │
└───────────────┬───────────────────────┬──────────────────────┬───────────────┘
                │ HTTPS / WebSocket      │ 推送本地工程           │ LSP/API
                ▼                        ▼                        ▼
┌──────────────────────────────────────────────────────────────────────────┐
│  API 网关 / BFF（鉴权、限流、路由、WebSocket 隧道）                          │
└───────────┬──────────────────────────────────────────────────────────────┘
            │
┌───────────┴──────────────── 应用服务层（每个均为独立可水平扩展服务） ────────┐
│  Identity&Tenancy │ Project │ VCS Gateway │ Collaboration │ Audit/History │   │
│  Simulation │ Regression │ Export │ (复用) Refactoring Core (无状态纯Python) │   │
└─────┬──────────┬──────────────┬─────────────┬──────────────┬──────────────┘
      │          │              │             │              │
┌─────┴──────────┴──── 数据平面 ─┴─────────────┴──────────────┴──────────────┐
│ 对象存储(S3) │ 元数据库(PostgreSQL) │ 事件存储(追加写) │ 事件总线(Kafka/NATS) │ 缓存(Redis) │
└──────────────────────────────────────────────────────────────────────────┘
```

> 图示：`docs/diagrams/architecture.svg`（容器图）、`docs/diagrams/dataflow.svg`（一次重构操作的数据流）。

---

## 3. 模块划分与职责（8 大功能 → 服务映射）

| # | 未来功能 | 对应模块 / 服务 | 职责 |
|---|----------|----------------|------|
| 1 | 云端重构 IDE（免本地配置） | **Cloud Studio** + **API 网关** | 浏览器内运行复用后的 Studio 前端；后端全托管，用户零环境配置 |
| 2 | 百人团队并发开发 | **Collaboration Service** + **VCS Gateway** | 每用户/每特性一个工作分支；合并队列 + 三路合并 + 冲突解决 UI；在线状态 |
| 3 | 详细历史记录（追溯/回溯） | **Audit/History Service**（事件溯源） | 所有操作的不可变事件日志；时间线、差异对比、一键回滚 |
| 4 | 数据导出（兼容主流工具） | **Export Service** | 代码→Git Patch；发现项→SARIF；度量/历史→CSV/JSON；类图→IP-XACT/JSON |
| 5 | 云端仿真 | **Simulation Service** | 沙箱容器内运行 iverilog/Verilator + GTKWave，产出波形/日志 |
| 6 | 回归用例管理执行 | **Regression Service** | 测试用例目录 + CI 式运行器 + 结果历史与门禁 |
| 7 | 本地项目导入（保留结构） | **Project Service** + **本地导入代理** | 扫描本地工程、保留目录/配置，推送至云端仓库（结构零丢失） |
| 8 | Git / SVN 双版本管理 | **VCS Gateway** | 同时对接 Git 与 SVN；导入、双向同步、提交、合并、冲突检测 |

**复用核心（被所有写/分析服务调用，自身不依赖任何云端组件）：**
`Refactoring Core` = `engine` + `analysis` + `graph` + `recommend` + `refactor(apply=False)`。
它在「重构服务 / 协同服务 / 仿真 / 回归 / 导入度量」中被调用，是整张依赖图的**最底层叶子**。

---

## 4. 模块依赖关系（依赖方向 = 箭头指向被依赖方）

```
Cloud Studio ──▶ API 网关 ──▶ { Project, Collaboration, Audit, Simulation, Regression, Export }
        │                                  │
        │                                  └──▶ VCS Gateway ──▶ 对象存储 / 元数据库
        │                                          │
        └──────────────────────────────────────────┘
Audit/History ──▶ 事件总线 ◀── {所有写服务: Collaboration, Simulation, Regression, Project, Export}
        │
        └──▶ 事件存储 + 元数据库

Refactoring Core  ◀── { Collaboration, Project, Simulation, Regression }   (核心被依赖，不依赖任何人)
VCS Gateway ◀── { Collaboration, Project(导入), Export(取快照) }
```

**关键不变量**：
- `Refactoring Core` 不依赖任何云服务/存储 → 可独立测试、可本地/云端同构运行。
- 所有**写**服务通过**事件总线**异步通知 `Audit/History`，不直接写审计库（解耦一致性边界）。
- `VCS Gateway` 是唯一能与「代码真相源」对话的边界；其它服务读写代码都经它或经其镜像的对象存储。

---

## 5. 关键数据流（按功能）

### 5.1 云端重构 IDE（功能 1）
浏览器 Cloud Studio → API 网关 → 拉取工程文件（VCS Gateway / 对象存储缓存）→ 前端 Monaco 编辑。
用户按 `F2` 重命名：前端把 `{file, line, col, newName}` 发到 **重构服务** → 调 `Refactoring Core.rename(project, …, apply=False)`
得到 `changed_files` → 写回对象存储 + 经 VCS Gateway 提交到工作分支 → 发 `RefactorApplied` 事件。

### 5.2 百人并发（功能 2）
每个开发者打开工程 → Collaboration 为其分配**个人工作分支**（基于 main 的轻量分支）。
A 在分支 A 重命名 `foo→bar`；B 在分支 B 重命名 `baz→qux`。各自提交后经**合并队列**依次合入 main：
三路合并（base/A/B）若无文本冲突则自动合入；有冲突则在 Cloud Studio 内启动**冲突解决 UI**（复用 Monaco diff）。
> 不采用 OT/CRDT 实时同编辑：RTL 重构为粗粒度、低频操作，分支模型更简单、在 100 人规模下更稳健。

### 5.3 详细历史 / 回溯（功能 3）
每一次写操作（重构、导入、仿真、回归）都 `emit(event)` 到**事件总线** → Audit 服务 **追加**写入**事件存储**（不可变）。
- 追溯：按 `(project, time, actor, op)` 查询时间线。
- 回溯：取某事件前后的工程快照（对象存储版本）做 diff；或重放核心的逆向编辑（`rename_at` 的旧值已在事件中保存）。
> 本地 `HistoryStore`（SQLite）保留为**离线单用户模式**；云端用事件溯源替代它。

### 5.4 数据导出（功能 4）
Export 服务订阅/查询事件存储 + 元数据库 + 对象存储，按目标工具产出：
- 代码变更 → **Git Patch**（可被 `git apply` / Gerrit / Phabricator 消费）
- 复杂度/推荐发现项 → **SARIF**（可被 CodeQL / GitHub code scanning / SonarQube 消费）
- 度量/历史 → **CSV / JSON**（Excel / BI）
- 设计类图 → **IP-XACT / JSON**（主流 EDA / 文档工具）

### 5.5 云端仿真（功能 5）
用户点「运行仿真」→ Simulation 服务从对象存储取出工程快照 → 在**临时沙箱容器**（资源受限）内调用
iverilog/Verilator 编译 + 运行 testbench → GTKWave 生成波形 → 产物回写对象存储 + 发 `SimFinished` 事件。
前端轮询/订阅结果，内嵌波形查看器。

### 5.6 回归用例（功能 6）
Regression 服务维护**测试用例目录**（testbench ↔ 顶层模块映射，存元数据库）。
一键「跑回归」→ 对用例集逐一在沙箱容器执行（复用 Simulation 运行器）→ 汇总通过/失败/覆盖率 →
结果进入事件存储 + 看板；可设门禁（失败则阻塞合入）。

### 5.7 本地项目导入（功能 7）
本地导入代理（桌面/CLI，复用现有 `collect_sv_files` 逻辑）扫描本地工程 → **保留目录结构与配置文件**
（`.sv`/`.svh`、脚本、约束、README）→ 经 Project 服务初始化云端仓库（Git）并提交首版 → 可选推 SVN 镜像。
导入后在 Cloud Studio 中结构与本地完全一致。

### 5.8 Git / SVN 双版本（功能 8）
VCS Gateway 对 **Git 原生支持**；对 **SVN 通过双向同步桥**建模为「SVN ↔ Git 镜像分支」：
- 导入 SVN：checkout → 建 Git 镜像 → 推云端。
- 云端改动回写 SVN：Git 提交 → 桥接层 `git-svn`/`svn dcommit` 同步。
- 冲突：SVN 端冲突在桥接层转换为 Git 合并冲突，复用同一冲突 UI。
> 取舍：SVN 并发语义弱（无廉价分支），故以 Git 为协同主通道，SVN 作为兼容来源/汇。

---

## 6. 关键架构决策（ADR，含取舍）

### ADR-001 复用纯 Python 引擎为无状态核心（Wrap, don't rewrite）
- **决策**：云端以 RPC/Worker 形式承载现有 `SVEngine` 等，不重写算法。
- **代价**：需把 `refactor.rename_at` 的本地落盘改为 `apply=False` 由服务层持久化（小改）。
- **收益**：零逻辑重复；本地与云端重构行为 100% 一致；核心可独立测试。

### ADR-002 VCS（Git）为真相源，SVN 经双向同步桥
- **决策**：协同以 Git 分支模型为主；SVN 作为镜像源/汇。
- **代价**：SVN 端语义（eol/keywords/externals）需桥接层处理，存在少量语义差。
- **收益**：百人并发必须依赖 Git 的廉价分支/合并；避免直接支撑 SVN 的弱并发模型。

### ADR-003 审计历史用事件溯源（追加写），不扩展 SQLite
- **决策**：所有写操作发事件 → 不可变事件存储；回溯 = 重放/快照 diff。
- **代价**：多一套基础设施 + 最终一致性；查询需物化视图。
- **收益**：天然多租户、可追溯、可重放、回滚免费；本地 SQLite 仅留作离线模式。

### ADR-004 并发用「分支 + 合并队列」，不用 OT/CRDT 实时同编辑
- **决策**：每用户/特性一分支 + 三路合并 + 冲突 UI；编辑器光标/在线状态可加轻量 CRDT。
- **代价**：非 Google-Docs 式逐字实时合并。
- **收益**：契合 RTL 粗粒度重构工作流；100 人规模下更简单、稳健、可审计。

### ADR-005 仿真/回归运行于临时沙箱容器
- **决策**：每任务一个资源受限的临时容器（iverilog/Verilator/GTKWave）。
- **代价**：冷启动延迟。
- **收益**：多租户隔离、可复现、单任务故障不影响平台。

### ADR-006 导出格式面向主流工具兼容
- **决策**：Git Patch / SARIF / CSV·JSON / IP-XACT·JSON。
- **代价**：发现项映射 SARIF 需一层规则映射。
- **收益**：直接对接 Gerrit/CodeQL/SonarQube/Excel/EDA，降低采用门槛。

---

## 7. 分阶段落地路线

| 阶段 | 范围 | 交付的能力（功能#） |
|------|------|---------------------|
| **P0 基座** | 核心容器化（无状态 Worker）+ 对象存储 + 元数据库 + 事件总线；Cloud Studio 指向新 API | 1（雏形） |
| **P1 导入与版本** | Project Service + VCS Gateway(Git) + 本地导入代理 | 7、8(Git) |
| **P2 协同与审计** | Collaboration（分支/合并队列/冲突 UI）+ Audit(事件溯源) | 2、3 |
| **P3 仿真与回归** | Simulation Service + Regression Service | 5、6 |
| **P4 兼容与加固** | SVN 同步桥 + Export Service + 扩容/多租户隔离/鉴权限流 | 4、8(SVN) |

---

## 8. 风险与开放问题

- **SVN↔Git 语义差异**：eol、svn:keywords、externals 的桥接保真度。
- **百人仿真负载**：仿真/回归是重计算，需配额 + 队列 + 优先级。
- **协同预期管理**：明确「分支模型」而非「实时同编辑」，避免需求误解。
- **沙箱成本与许可**：iverilog/Verilator 为开源；GTKWave 许可与商用需确认。
- **数据驻留与合规**：云端代码存储需满足用户数据地域/合规要求。
- **前端改动面**：Cloud Studio 需把「本地 webapp REST」改为「云端 API + WebSocket（实时状态/仿真日志流）」。

---

## 9. 对现有代码的最小改动点

1. `refactor.py`：`rename_at/extract` 默认 `apply=False`，由调用方（云端服务）负责持久化。
2. `history.py`：保留为离线模式；云端新增 `audit` 包（事件溯源）。
3. `svstudio/web/app.js`：API base 从 `http://127.0.0.1:8765` 改为可配置云端地址 + WS。
4. 新增 `cloud/` 包（服务编排）、`cloud/gateway`、`cloud/audit`、`cloud/vcs`、`cloud/sim`、`cloud/regression`、`cloud/export`。
