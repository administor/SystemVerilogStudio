# SVStudio 开发准则：领域驱动设计（DDD）与设计模式

> 状态：**强制默认准则**（2026-12-27 起）。每次新增功能、修复缺陷、重构代码、评审 PR
> 都默认遵循本文件；除非有明确理由并在变更说明中记录例外。
>
> 关联文档：[INTERFACES.md](INTERFACES.md)（公共契约真相源）、
> [ARCHITECTURE.md](ARCHITECTURE.md)（架构总纲）、
> [DESIGN-PHILOSOPHY.md](DESIGN-PHILOSOPHY.md)（五支柱/五铁律）、
> [ROADMAP.md](ROADMAP.md)。契约优先（Contract-First）与本准则并行生效。

---

## 1. 总体立场：务实 DDD（DDD-lite）+ 函数式核心 / 命令式外壳

我们不追求形式化 DDD 的全部战术仪式，而坚持它的核心价值：

1. **业务语言统一（Ubiquitous Language）**：代码、测试、接口文档、UI 文案使用同一套领域术语。
2. **领域模型独立**：核心规则（解析/重构/度量/类图/推荐/回归判定/波形处理）保持纯 Python，
   不依赖 HTTP、subprocess、SQLite、前端 DOM 或打包环境。
3. **边界清晰**：按限界上下文（Bounded Context）划分模块；上下文之间通过显式端口/契约通信。
4. **依赖倒置**：外部工具（Verilator/iverilog/Verible/GTKWave/Git）、存储、协议都是可替换适配器，
   由组合根（Composition Root）注入。
5. **模式为变化点服务**：只在存在真实变化轴/隔离需求/测试替身需求时引入模式；不为模式而模式。

一句话：**Functional core, imperative shell** —— 纯领域逻辑在中心，I/O 与工具编排在外壳。

---

## 2. 限界上下文与模块归属

| 限界上下文 | 核心职责 | 现有主要模块 | 类型 |
|---|---|---|---|
| **重构与语言模型** | 解析、符号定位、重命名/提取、历史与撤销 | `svstudio/{engine,symbols,refactor,history}.py`、`svstudio/core/`、`svstudio/ports/{language,refactoring}.py` | 核心域 |
| **分析与设计洞察** | 复杂度度量、设计类图、智能推荐、诊断、索引 | `svstudio/{analysis,graph,recommend,diagnostics,index}.py`、`svstudio/features/` | 核心域 |
| **工程与配置** | 项目配置、文件清单、仿真参数、用户偏好、资源路径 | `svstudio/{project_config,user_settings,resources}.py` | 支撑域 |
| **验证与工具链** | 编译器/仿真器/Lint/格式/波形适配器、回归执行与报告 | `svstudio/adapters/*`、`svstudio/regress.py`、`svstudio/regress_report.py`、`svstudio/waveform.py` | 核心域 + 基础设施适配 |
| **应用编排** | 用例门面、适配器注入、生命周期、异步任务 | `svstudio/suite.py`（`SVStudio`）、`svstudio/app.py`（`StudioApp`）、`svstudio/kernel.py` | 应用层 |
| **扩展平台** | 插件契约、清单、上下文、首方扩展 | `svstudio/extensions/*`、`svstudio/extensions/api.py` | 平台域 |
| **交付界面** | HTTP API、LSP、CLI、桌面壳、Web 前端 | `svstudio/webapp.py`、`server.py`、`cli.py`、`desktop.py`、`svstudio/web/*`、`packaging/pyinstaller/*` | 表现层/入口 |
| **协作与云端** | 文档操作、同步传输、云端网关/存储（P0 冻结） | `svstudio/sync/*`、`svstudio/cloud/*` | 支撑域（部分冻结） |

**归属规则：**

- 先确定变更属于哪个上下文，再决定放哪一层；禁止把领域规则写进 `webapp.py` 路由、
  `cli.py`、`app.js` 或 `adapters/*`。
- 跨上下文调用：调用对方的**应用服务/端口**，不要 import 对方内部实现细节；
  不要跨上下文直接修改对方数据结构。
- 外部工具（EDA/Git/OS）一律视为外部系统，通过 **Anti-Corruption Layer（ACL）** 适配器翻译。

### 2.1 通用语言（Ubiquitous Language）核心词表

| 术语（代码/文档统一） | 含义 | 备注 |
|---|---|---|
| `Project` / `root` | 已打开工程及其根目录 | 不复用 `workspace` 指同一概念 |
| `ProjectConfig` | `.svproject.json`：simulator、sim_params、filelist、regress | 值对象/配置聚合 |
| `SourceFile` / `TextDocument` | 工程内源文件及当前编辑文本 | 路径统一 `norm_path`/`normcase` |
| `Target` / `Symbol` / `Scope` | 重构目标、符号定义、作用域 | 见 `engine.py`/`symbols.py` |
| `RefactorResult` / `RunRecord` | 一次重构结果、可撤销历史记录 | `HistoryStore` 负责持久化 |
| `ToolResult` / `Capability` / `Stage` | 工具执行结果、能力探测、阶段日志 | 适配器统一返回契约 |
| `SimulatorAdapter` / `Compiler` | 仿真器/编译器适配器 | `adapters/sim_*.py` |
| `CompileRequest` / `SimulationRun` / `Artifact` | 编译/仿真请求与产物（可执行文件、VCD、log） | 不要混用 `job` 与 `run` |
| `TestCase` / `RegressionList` / `TestResult` | 回归用例、`regress.list`、单测结果 | `RegressionRunner` |
| `Gate` / `Report` | 通过率门禁、HTML 报告 | `gate` ∈ [0,1] |
| `Job` | 后台异步任务（可轮询、可取消） | 新异步端点统一命名 `job_id` |
| `Extension` / `Manifest` / `Context` | 插件及其声明与上下文 | `extensions/*` |
| `UserSettings` | 全局偏好（theme/font/language/vim/默认仿真器） | 与 `ProjectConfig` 分开 |
| `Pane` / `Dock` | 可停靠/独立窗口的面板 | `pane_bus.py` / `app-dock.js` |

新增领域概念时：先在相关文档/本词表登记，再在代码中使用；禁止同一概念出现多个近义名
（如 `task`/`run`/`job` 混用）。

---

## 3. 分层与依赖规则

```
┌──────────────────────────────────────────────────────────────┐
│ Presentation  webapp.py / cli.py / server.py / desktop.py     │
│               svstudio/web/*  (只做展示与调用用例，不放规则)    │
└───────────────────────────┬──────────────────────────────────┘
                            │ 只调用应用服务/端口，传 DTO
┌───────────────────────────▼──────────────────────────────────┐
│ Application   SVStudio (suite.py) / StudioApp (app.py)        │
│               用例编排、事务边界、任务/作业、适配器注入          │
└───────────────┬───────────────────────────┬──────────────────┘
                │ 使用领域模型/端口           │ 依赖接口
┌───────────────▼─────────────────┐   ┌──────▼──────────────────┐
│ Domain  engine/refactor/analysis │   │ Ports  svstudio/ports/* │
│ graph/recommend/diagnostics/...  │◀──│ 与适配器契约（Protocols）│
│ 纯 Python、无 I/O、无框架依赖     │   └──────▲──────────────────┘
└─────────────────────────────────┘          │ 实现
                                   ┌──────────┴──────────────────┐
                                   │ Adapters / Infrastructure   │
                                   │ sim_* / lint_* / format_*    │
                                   │ wave_* / sync/* / cloud/*    │
                                   │ HistoryStore(SQLite)/文件配置 │
                                   └─────────────────────────────┘
```

**硬性规则：**

1. `Domain`（纯逻辑模块 + `svstudio/core/`）禁止 import `webapp`、`adapters`、`desktop`、
   `subprocess`、`http.server`、`sqlite3`（若必须访问存储，定义端口由外部注入）。
2. `Adapters` 实现 `ports/` 或 `adapters/base.py` 契约；不得反向依赖 `webapp/cli/web`。
   适配器负责把外部工具输出翻译成领域对象（`ToolResult`/`Diagnostic`/`Stage`）。
3. `Application`（`SVStudio`/`StudioApp`）是唯一编排领域 + 端口的层；`StudioApp` 是
   **Composition Root**：解析 `tools.toml`、创建/注入适配器、启动服务器/CLI。
4. `Presentation`（HTTP/CLI/LSP/desktop/frontend）只做参数校验、DTO 转换、渲染与调用用例；
   业务判断、重试策略、路径规范化策略属于应用/领域/适配器。
5. **依赖只能向内**：外层依赖内层，内层不知道外层。禁止循环依赖；跨上下文走端口/事件。
6. 旧代码例外：`webapp.py` 的模块级 `STATE`、`adapters` 中少量共享 helper 属历史遗留；
   修改相关代码时优先把逻辑下沉到应用服务；**禁止新增全局可变状态/隐式单例**。

---

## 4. 战术 DDD 规则（按需使用，不搞形式主义）

### 4.1 实体与值对象

- **值对象（Value Object）**：没有身份、按值相等、不可变。用 `@dataclass(frozen=True)`
  或不可变结构表示，如编译/仿真选项、范围/字节偏移、文件清单、诊断、版本号、`ToolResult` 等。
- **实体（Entity）**：有生命周期与身份，如 `Project`、`RefactorRun`、`Job`、`Extension`。
- 避免“贫血模型”：当你发现一组规则总是围绕同一组数据（如复杂度阈值、回归门禁、路径
  规范化、波形解析），把它放进领域对象/领域服务，而不是散落在路由/前端/脚本里。

### 4.2 聚合与不变量

- 聚合根维护一致性边界：例如项目配置变更通过 `ProjectConfig` 校验后落盘；重构变更通过
  `run` 记录保证“文件写入 + 历史记录”一致（先算完整结果，再写文件并记历史）。
- 外部只能修改聚合根或通过应用服务提交命令；不要绕过不变量直接改内部字段。
- 跨聚合一致性用应用服务/领域事件/补偿，不用跨库事务。

### 4.3 领域服务（Domain Service）

- 无状态纯计算，不属于单个实体/值对象：`SVEngine` 重命名、`analyze_project`/`summarize`、
  `build_graph`、`recommend` 规则引擎、波形解析/渲染、回归门禁判定。
- 领域服务不访问 I/O；需要工具时通过端口接口接收适配器。

### 4.4 应用服务（Use Case）

- 每个用户可见动作对应一个明确用例（如“运行回归”“编译工程”“重命名并应用”）。
- 应用服务负责：权限/参数校验 → 读取聚合/配置 → 调用领域服务与端口 → 记录结果/产物 →
  返回 DTO。HTTP 路由只做薄封装（当前 `webapp.py` 的 `_r_post_*` 应保持薄）。
- 异步长任务定义 `Job` 状态机：`queued → running → done | cancelled | error`；
  取消要真正传递给执行层（终止子进程/设置取消信号），不能只在结束后打标记。

### 4.5 仓储（Repository）与防腐层（ACL）

- 持久化抽象为仓储/端口：如历史记录（SQLite `HistoryStore`）、配置读取、项目文件访问。
  路由/领域代码不直接拼 SQL 或散落 `open()`；测试可用内存替身。
- 外部工具适配器是 ACL：Cygwin/Verilator/iverilog/Verible/Git 的 argv、环境变量、日志格式、
  退出码、编码差异全部在适配器内消化，输出统一领域结果。
- `is_available()` 必须真实探测；失败要返回可行动错误，不允许静默替代工具（工程铁律 #2）。

### 4.6 领域事件（轻量使用）

- 需要解耦“发生了什么”而非直接调用时使用现有 `EventBus` 端口/回调（如扩展事件、窗格事件、
  云端事件）；不要为简单同步流程强上事件总线。
- 事件名/载荷属于契约，新增需在 `docs/INTERFACES.md` 登记。

---

## 5. 设计模式准则（GoF + 架构模式）

### 5.1 选型原则

1. **先识别变化轴**：工具可替换（仿真器/Lint/格式/波形）、编辑器模式、工艺规则、存储后端、
   交付面（Web/CLI/LSP/Desktop）。
2. **Rule of Three / 可预期变化**：至少两个实现或明确契约要求时才抽象；一次性逻辑保持简单函数。
3. **组合优于继承**：优先 Strategy/Decorator/组合，避免深继承树和“上帝基类”。
4. **注入优于查找**：依赖通过构造器/参数/工厂注入；禁用 Service Locator、隐式全局单例。
5. **契约稳定**：公开接口变更先改 `docs/INTERFACES.md` 并补契约测试。
6. **可测试性**：模式应让核心逻辑能纯单元测试、外部工具可替身；若抽象后更难测试，退回简单实现。

### 5.2 允许/推荐使用的模式与本项目落点

| 模式 | 解决的问题 | 本项目落点 / 允许用法 | 护栏 |
|---|---|---|---|
| **Ports & Adapters（六边形）** | 隔离外部工具与交付面 | `svstudio/ports/*`、`adapters/base.py`、`StudioApp` 注入 | 领域不反向依赖适配器；外部工具只走子进程 |
| **Strategy（策略）** | 同能力多算法/多实现可替换 | 仿真器（iverilog/Verilator/Questa）、Linter（verible/iverilog/verilator）、Formatter、Waveform、EditorAdapter（normal/vim）、推荐规则/门禁策略 | 通过注册表/配置选择；每个策略自述能力与真实可用性 |
| **Adapter（适配器）** | 转换外部接口/数据格式 | `sim_*.py`、`lint_*.py`、`format_*.py`、`sync/local.py` | 只做翻译与进程/IO 编排，不再嵌套业务判断 |
| **Registry + Factory（注册表/工厂）** | 按 id/配置获取实现 | `adapters` 的 `REGISTRY`、`tools.toml` 解析、`StudioApp.register_adapters()` | 注册表不做运行时业务决策；新增实现需注册 + 测试 |
| **Facade（门面）** | 给交付面提供稳定用例入口 | `SVStudio`（suite.py）、`StudioApp`（app.py）、`RefactoringCore` | 门面只编排，不塞领域算法；避免上帝类，按上下文拆分 |
| **Composition Root / DI** | 统一装配、避免全局状态 | `StudioApp.configure().register_adapters()...` `build_suite` | 新服务由构造器/显式参数注入；测试替换适配器无需 monkeypatch 全局 |
| **Repository（仓储）** | 隔离持久化 | `HistoryStore`（历史 DB）、配置/项目存储封装 | 路由/领域不直接写 SQL；仓储返回领域对象/DTO |
| **Value Object / DTO / Assembler** | 边界数据稳定、防止内部泄漏 | `ToolResult`、诊断、请求/响应 dataclass/dict、`ProjectConfig`/`UserSettings` | DTO 在边界转换；不要把外部工具原始对象传入核心 |
| **Command（命令）** | 把操作封装为可记录/可撤销对象 | 文档操作（`DocumentOperation`）、重构/编辑历史、未来 Job 命令 | 命令应可审计/撤销；与历史记录语义一致 |
| **Memento（备忘录）** | 撤销/快照恢复 | 重构 undo 快照、类图 before/after 快照 | 快照不可变；只保存恢复所需最小状态 |
| **Observer / Event Bus** | 跨模块/跨窗格松耦合通知 | `ports/eventbus.py`、`pane_bus.py`、cloud `event_bus.py`、扩展事件 | 只广播已发生事实；关键业务链路不依赖异步事件保证正确性 |
| **State（状态机）** | 明确异步任务/会话生命周期 | 回归 Job（running/done/cancelled/error）、未来编译/仿真 Job、同步会话 | 状态迁移集中管理；取消/错误路径必须测试 |
| **Template Method / 钩子** | 复用多工具共同流程 | 适配器公共基类/runner（进程调用、重试、环境清理） | 基类只放骨架与通用 I/O；工具差异用钩子/策略组合 |
| **Policy / Rule Registry** | 可配置业务规则 | 复杂度阈值/推荐规则 R1–R8、回归门禁、诊断分级 | 规则纯函数、可独立测试；阈值集中定义 |
| **Chain / Pipeline（链）** | 多步骤处理/诊断流水线 | 编译→同步→make→仿真阶段、diagnostics 收集 | 每步输入输出清晰、错误可定位到 stage |

**当前代码中**：`SVStudio`/`StudioApp`、`ToolAdapter` 家族、`REGISTRY`、`ToolResult`、
`DocumentOperation`、`HistoryStore`、`EventBus`、`Recommend` 规则引擎已是上述模式的落点；
新功能优先复用这些既有落点，不要另起一套平行抽象。

### 5.3 避免的模式滥用（反模式）

- ❌ **God Class / God Module**：一个类/文件承担解析 + I/O + HTTP + 持久化。
- ❌ **Anemic Domain**：领域对象只有字段，所有规则写在 `webapp.py`/`app.js` 或适配器。
- ❌ **Service Locator / 全局可变单例**：新代码不得新增模块级可变状态；`webapp.STATE`
  是遗留，新增状态走应用上下文/对象字段。
- ❌ **过度抽象**：单一实现的接口、纯转发层、为未来假想需求写框架。
- ❌ **Leaky Abstraction**：把工具 stdout/退出码/绝对路径/Cygwin 细节直接抛给前端/领域。
- ❌ **隐式副作用**：领域函数里写文件/起进程/发网络请求。
- ❌ **重复规则**：同一业务规则（如门禁判定、超时、路径规范化）在前后端/CLI 各写一份。
- ❌ **模式刺猬**：为炫技堆叠多层 Factory/Strategy/Manager；优先可读、可测、贴合上下文。

### 5.4 模式决策小抄

| 如果需求是… | 首选做法 |
|---|---|
| 新增一个 EDA 工具/模拟器实现 | 新建 `adapters/*` 实现 + 注册 + Strategy/Factory 接入，输出 `ToolResult` |
| 新增一个后端可调用能力 | 领域/应用用例放入纯逻辑/`SVStudio`，再在 `webapp.py` 加薄路由 + 契约测试 |
| 新增一个 UI 菜单动作 | 先在应用层定义用例/API；前端只调用 API、只做展示；补 i18n 与菜单注册表 |
| 新增持久化/外部存储 | 定义 Port/Repository，适配器实现，应用层注入 |
| 新增长时任务（编译/仿真/回归/覆盖率） | Job 应用服务 + 状态机 + 取消信号 + 轮询/进度 API；不要在路由线程里同步阻塞 |
| 需要跨模块通知 | 先考虑直接调用；确需解耦时走 `EventBus` 端口，事件载荷纳入契约 |
| 发现重复规则/分支 | 先提取纯函数/领域服务；有多个可替换实现时再上 Strategy/Registry |

---

## 6. 默认开发流程（每次写功能/改代码都执行）

1. **澄清用例与上下文**：明确用户场景、属于哪个限界上下文、用到的通用语言术语；
   若引入新术语/新边界，先更新本文档/`docs/INTERFACES.md`。
2. **建模先行（轻量）**：列出参与的值对象/实体/领域服务/端口；识别不变量与错误路径；
   明确哪些逻辑纯领域、哪些是 I/O、哪些是编排。
3. **契约优先**：涉及公共 API/路由/配置键/适配器契约/事件时，先更新
   `docs/INTERFACES.md` 与契约测试。
4. **选择模式**：对照 §5 选择最少必要的模式；检查依赖方向（§3）与反模式（§5.3）。
5. **实现顺序**：领域纯逻辑/测试 → 端口/应用服务 → 适配器 → 表现层/UI；
   前端只做展示与调用用例，业务规则留在后端领域/应用层。
6. **测试矩阵**：
   - 领域规则：纯单元测试（快速、无 I/O）；
   - 端口契约：`tests/contract/`；
   - 适配器：真实可用性探测 + 失败/降级路径测试；
   - 用例/端到端：`tests/e2e/`、`tests/gui/`；
   - 前端改动：`node --check` + 三语 i18n + 可访问性检查。
7. **真实性与可观测性**：错误可行动；不静默降级；任务/工具结果包含阶段/产物/诊断；
   不新增假按钮/空实现/误导文案（见工程铁律）。
8. **收尾**：更新 `CHANGELOG.md`（用法变化更新 `README.md`）、清理临时文件、
   自检 diff 是否违反分层/模式规则；提交前跑聚焦 + 全量测试与必要交付闸门。

---

## 7. 代码评审 / 自评审清单（Red Flags）

- [ ] 领域模块是否保持纯逻辑、无框架/子进程/网络/DB 依赖？
- [ ] 业务规则是否在领域/应用层，而不是 HTTP 路由、CLI 命令、适配器或前端 JS？
- [ ] 是否用了恰当的端口/适配器隔离外部工具？`is_available()` 是否真实探测？
- [ ] 是否引入不可变值对象/明确 DTO？有没有把内部可变结构泄漏到边界？
- [ ] 是否新增全局可变状态/隐式单例/Service Locator？能否通过注入替代？
- [ ] 新增长任务是否有 Job 状态、取消、错误处理、超时与测试？
- [ ] 依赖方向是否向内？有没有跨上下文直接 import 内部实现？
- [ ] 是否新增了无人调用的抽象/单一实现接口/过度分层？
- [ ] 命名是否与通用语言一致？是否引入同义词漂移？
- [ ] 公共契约是否先更新 `docs/INTERFACES.md` 并有契约测试？
- [ ] 前端是否只做展示？新增文案是否三语齐全、设计 token 化、无外链？
- [ ] 是否有测试覆盖成功/失败/边界/取消路径？是否诚实返回错误而非假成功？

---

## 8. 与现有文档/工具的关系

- **`docs/INTERFACES.md`**：公共接口冻结与变更的唯一真相源；本准则不替代它，而是约束其内部实现方式。
- **`.claude/skills/svstudio-feature-dev`**：每次功能开发的默认工作流，已内置本准则步骤。
- **`.claude/skills/svstudio-ddd-patterns`**：设计/重构/评审时用于上下文建模与模式选型。
- **架构决策**：影响限界上下文划分、公共端口/适配器契约、持久化或核心模式的决策，
  在 `CHANGELOG.md` 与相关文档中记录背景与取舍（重大决策写入 `docs/ADRS.md` 或本文件补充）。
