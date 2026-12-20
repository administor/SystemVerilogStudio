# SV 开发套件 — 架构总纲（Architecture）

> 本文档是 **SV 开发套件（SV Dev Suite）** 的**唯一权威架构说明**：定位、选型依据、
> 分层、端口目录、套件脊柱、协同接缝、构建打包与演进路线。具体端口签名以
> `docs/INTERFACES.md` 为真相源；云端单独展开在 `docs/CLOUD_ARCHITECTURE.md`。
>
> 设计五条硬约束（用户总纲）：**高内聚低耦合 · 架构持续演进 · 功能可插拔 ·
> 可被别的工具复用 · 云端协同就绪**。本架构把这五条收敛到 `svstudio/ports`
> 一个文件边界 + `svstudio/kernel` 一个组合根 + `svstudio/suite` 一个门面。

---

## 0. 定位变更（最重要的一句）

**重构（refactor）不是产品本体，只是套件里注册进能力表的第 1 个能力。**

SV Studio 从"一个 IDE"升格为"一套 SV 开发套件"——多个**交付面**（CLI / 桌面 IDE /
Web IDE / LSP server / 云端网关）共享同一个内核，能力可插拔。代码落点：

| 层 | 模块 | 职责 |
|---|---|---|
| 套件门面 | `svstudio/suite.py` → `SVStudio` | 所有交付面的**唯一入口**；`capabilities()` 把能力并列展示 |
| 组合根 | `svstudio/kernel.py` → `StudioKernel` | 装配 ports + adapters + sync + bus |
| 冻结接口面 | `svstudio/ports/*` | 全部端口（Port）的**纯叶子**定义 |
| 交付面（薄壳） | `cli.py` / `app.py` + `webapp.py` / `server.py` / `cloud/` | 只调 `SVStudio`，不碰引擎内部 |
| 适配器 | `adapters/` `extensions/` `sync/` | 工具 / 插件 / 传输的具体实现 |

**验证状态**：全套件回归 **162 passed / 1 skipped / 0 failed**（含 GUI）。架构代码已冻结且绿灯。

---

## 1. 选型：分层六边形 + 端口-适配器 + 事件驱动 + 能力注册表

```
                 ┌──────────── 套件交付面（薄，只调 SVStudio）────────────┐
                 │ CLI │ 桌面 IDE(exe) │ Web IDE │ LSP server │ 云端网关     │
                 └───────────────────────────┬────────────────────────────┘
                                                │ 唯一入口
                                        ┌───────▼────────┐
                                        │   SVStudio   │  ← 套件统一门面
                                        │  capabilities  │     (svstudio/suite.py)
                                        └───────┬────────┘
                                  ports（冻结接口面）│  REGISTRY（工具适配器工厂）
                                        ┌───────▼────────┐
                                        │  StudioKernel  │  ← 组合根（svstudio/kernel.py）
                                        │ CapabilityReg. │    装配 ports + adapters + sync + bus
                                        └────────────────┘
```

- **端口（Port）**：系统对外的稳定契约，全部集中在 `svstudio/ports`（单一导入面），且**不反向依赖任何上层**（纯叶子）。
- **适配器（Adapter）**：端口的具体实现，可替换、可插拔；工具 / 语言 / 引擎 / 协同都是适配器维度。
- **组合根（Kernel）**：`StudioKernel` 把端口组装起来，是 IDE 与云端**共用**的内核。
- **套件门面（Suite）**：`SVStudio` 站在 Kernel 之上，是各交付面的唯一入口；它把"重构只是能力之一"变成代码事实。
- **事件总线（EventBus）**：审计事件、协同 presence 经发布-订阅解耦各层。
- **能力注册表（CapabilityRegistry）**：集中登记当前激活的能力实现，供其它工具 / 云端发现。

---

## 2. 架构依据（为什么能满足五条约束）

### 2.1 高内聚 / 低耦合
- 每一层只依赖**下层的端口**，绝不依赖具体实现。交付面只 import `svstudio.suite` /
  `svstudio.ports` 里的抽象，引擎、工具、协同实现可任意替换而不动调用方。
- 依赖方向单向且收敛：`交付面 → suite → kernel → ports → adapters/engines`。
  **`ports` 是叶子**，不 import `kernel` / `ide` / `cloud` / `cli`。
- ⚠️ **架构纪律（踩过的坑）**：曾让 `ports/__init__.py` 末尾 `from ..kernel import StudioKernel`，
  与 `kernel.py` 的 `from .ports.collaboration import ...` 形成**循环依赖**——仅当
  `ports` 先被 import 时侥幸不崩，`suite` 先 import `kernel` 即 `ImportError`。
  已修正：`ports` 改为纯叶子，组合根改从 `svstudio.kernel` 导入。**冻结接口层绝不反向依赖装配层。**

### 2.2 持续演进
- 换引擎（tree-sitter → slang → 云端 LSP）、换工具（iverilog → verilator）、换协同
  （local → WebSocket）都只是"新增一个适配器 + 改一行配置"，**主干零改动**。
- 演进新能力 = 加一个端口 + 在 `SVStudio` 登记一行；其余交付面零改动即可获得该能力。

### 2.3 功能可插拔
- 外部工具走 `ToolAdapter` 家族 + `AdapterRegistry`（策略 + 工厂）；缺失的工具种类
  静默跳过，套件不崩（`SVStudio.capabilities()` 标记 `no-adapter` / `backend-missing`）。
- 首部功能走 `Extension` / `ExtensionContext` 插件契约；禁用扩展后其命令/视图消失且无残留。

### 2.4 可被别的工具复用
- `StudioKernel` 无 I/O 绑定、不绑定 HTTP，`SVStudio` 亦如此；CLI、GUI、桌面壳、
  云端 gateway、甚至第三方工具都能 `from svstudio.suite import SVStudio` 直接复用 90%+ 的代码。
- `CapabilityRegistry` 让外部工具"查表即知能力"，无需 import 任何具体实现。

### 2.5 云端协同就绪
- 文档以 **operation**（非全量快照）表达（`DocumentOperation`），`SyncTransport` 是底层传输端口；
  `CollaborationSessionPort` 是更高层的**多人协同编排**（进/退房间、presence/awareness、收敛、权限）。
  两者分离，本地与云端同构。
- 本地默认 `LocalTransport` + `LocalCollaborationSession`（loopback）；云端换
  `WebSocketTransport` + `WebSocketCollaborationSession` 仅改组装处，下游零改动。
- presence 与文档模型**严格分离**（presence 走独立 `EventBus` 通道），避免污染协同收敛逻辑。

---

## 3. 端口目录（svstudio/ports 单一导入面）

| 端口 | 职责 | 默认实现 | 状态 |
|---|---|---|---|
| `ToolAdapter` 家族 | 外部工具（editor/sim/wave/lint/fmt）解耦 | `NormalEditorAdapter` / `VimEditorAdapter`；Sim/Wave/Lint/Fmt 待落 | 接口冻结 |
| `Extension` / `ExtensionContext` | 功能插件化契约 | `IDEExtensionContext` + `RefactorExtension` | ready |
| `ProjectPort` | 工作区抽象（来源可替换） | `FileSystemProject` | ready |
| `LanguageServicePort` | 解析 / 语义查询 | `TreeSitterLanguageService` | ready |
| `RefactoringPort` | 重构核心门面（rename/extract/symbols） | `EngineRefactoringAdapter` | ready（能力 #1） |
| `SyncTransport` + `DocumentOperation` | 文档操作传输（协同接缝） | `LocalTransport` | ready |
| `EventBus` | 事件/感知发布-订阅 | `InProcessEventBus` | ready |
| `CollaborationSessionPort` | 多人协同编排（云端 co-dev） | `LocalCollaborationSession` / `WebSocketCollaborationSession` | 本地 ready / 云端就绪 |
| `StudioKernel` + `CapabilityRegistry` | 共用组合根 + 能力登记 | — | ready（在 `svstudio.kernel`） |

> `StudioKernel` / `CapabilityRegistry` **不在** `ports` 内重新导出（保持 ports 为纯叶子），
> 由上层从 `svstudio.kernel` 导入。

---

## 4. 套件脊柱：SVStudio（重构 = 能力 #1 的代码体现）

`svstudio/suite.py` 是"套件"二字落地的关键。所有交付面只调它：

```python
suite = SVStudio()                 # 内部组装一个 StudioKernel
caps  = suite.capabilities()         # 能力表：refactor/language/collaborate 恒 ready
                                    #          sim/wave/lint/fmt 按后端可用性申报
# 同一能力，多交付面，同一结果：
suite.rename(project, file, row, col, "new")   # 走 RefactoringPort
suite.extract_variable(...)                     # 走 RefactoringPort
suite.join_room("proj-x"); suite.publish_op(op) # 走 CollaborationSessionPort
suite.lint(files) / format(text) / simulate(files) / open_waveform(path)  # 走 REGISTRY，缺后端安全降级
```

`capabilities()` 返回的 `Capability` 列表把**重构和仿真/波形/检查/格式化并列**——这正是
"重构只是其中一个能力"的可视化证明。新增能力 = 在 `SVStudio` 加一个方法 + 在
`capabilities()` 登记，`CLI/IDE/LSP/云端` 四个交付面同时获得，零改动。

---

## 5. 协同接缝（云端 co-dev 的演进路径）

```
本地（今天）                       云端（P1+）
─────────────────────────         ─────────────────────────────────
LocalTransport  ─ loopback ─▶      WebSocketTransport ─ 网络 ─▶ CRDT/OT 服务
LocalCollaborationSession          WebSocketCollaborationSession
  ├ publish_local_op              （同构接口，仅注入不同 transport/bus）
  ├ on_remote_op                  多端收敛 / 排序 / 持久化 / 权限：留在云端
  └ presence(本地)                 presence 经 EventBus 跨端广播
```

- 本地先做 **hybrid-authority** 收敛（操作直接生效 + 版本向量）；云端补排序 / 持久化 / 权限。
  接口冻结，切换零改动。
- 重要：**云端后端（`svstudio.cloud`，fastapi/uvicorn/pydantic 全栈）是独立部署单元**，
  经 `svstudio cloud-serve` 在普通 Python 环境运行，**不冻结进桌面 exe**（`studio.spec`
  已把 `svstudio.cloud` 从桌面构建中排除）。IDE 经 `WebSocketCollaborationSession` 保持云就绪。

---

## 6. 构建与打包（多交付面共享同一内核）

| 交付物 | 入口 | 说明 |
|---|---|---|
| 桌面 IDE（exe / app） | `packaging/pyinstaller/studio_main.py` | PyInstaller；`collect_submodules("svstudio")` 自动打包全部 `svstudio` 子模块，**但排除 `svstudio.cloud`**（见 §5） |
| Python wheel / CLI | `svstudio/cli.py` | `svstudio` 命令；后续各子命令统一改走 `SVStudio` |
| LSP server | `svstudio/server.py` | pygls 惰性导入，独立部署 |
| 云端网关 | `svstudio/cloud/run.py` | 普通 Python 服务，不在冻结 exe 内 |
| 编辑器扩展 | VS Code / JetBrains 扩展 | 走 LSP / CLI，复用同一内核 |

构建卫生要点：
- 桌面 exe 的 `hiddenimports` 显式剔除 `svstudio.cloud.*`（16 个子模块），避免把 web 服务栈打进桌面二进制。
- `pyslang`（slang 后端）在 `engine.py` 内**惰性导入**；`pygls`/`lsprotocol` 在 `server.py` 内**惰性导入**——启动永不依赖这些可选重依赖。

---

## 7. 演进路线（与路线图衔接）

1. **现在（已冻结）**：ports 接口 + `StudioKernel` + `SVStudio` 门面；IDE 在其上叠加 HTTP/webapp 层；重构作为能力 #1 已端到端可用。
2. **Batch 1/2**：补 `SimulatorAdapter` / `WaveformAdapter` / `LinterAdapter` / `FormatterAdapter`（端口已冻结），让能力表从 `no-adapter` 变 `ready`。
3. **云端 P1+**：实现 `WebSocketTransport` + `WebSocketCollaborationSession` + 云端 `EventBus`（Redis/Kafka），把同一内核跑在云端 worker 上。
4. **引擎可替换**：`LanguageServicePort` / `RefactoringPort` 后续可接 slang / 云端 LSP，调用方零改动。

> 任何组件开工前必须先冻结接口于 `docs/INTERFACES.md`；契约经评审后并行独立开发，
> 消费方用 Stub/Fake 先行，提供方按契约落地，契约测试做集成闸门。
