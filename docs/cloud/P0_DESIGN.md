# svstudio 云端协同重构平台 — P0 基座设计与任务分解

> 范围：仅 P0 基座（依据 `docs/CLOUD_ARCHITECTURE.md` 第 7 节路线）。
> 交付：核心容器化无状态 Worker + 数据平面接入（对象存储/元数据库/事件总线）+ API 网关/BFF 雏形 + Cloud Studio 雏形（功能 1）。
> 原则：**复用优先、包而不重写（ADR-001）**；`Refactoring Core` 不依赖任何云组件（依赖图最底层叶子）；P0 必须在开发者本机 `pip install -e .` + 起服务后跑通最小闭环，不假设云端 K8s。

---

## 1. 实现方案 + 框架选型

### 1.1 核心难点与应对

| 难点 | 应对 |
|------|------|
| 现有引擎是无状态纯 Python，但 `refactor.rename_at` 默认落盘 | 云端只调用 `SVEngine.rename(project, …)`（**纯计算、永不落盘**），等价 `rename_at(apply=False)` 的语义；持久化交由网关/对象存储。算法零改动。 |
| 数据平面在本地无 S3/PG/Kafka | 抽象出 `ObjectStore` / `MetadataDB` / `EventBus` 三个 **Protocol 接口**；本地提供文件系统/SQLite/内存实现，云端切换为 S3/Postgres/Kafka。配置驱动（`SV_CLOUD_*` 环境变量）。 |
| 网关需转发到 Core Worker 且将来可水平扩展 | `RefactoringCore` 通过 `RpcClient` 接口暴露；P0 默认 `LocalCoreClient`（进程内调用，单进程可跑），并提供 `HttpCoreClient`（远程 Worker HTTP 调用，云端拆分部署时用）。 |
| 前端写死本地 `127.0.0.1:8765` | 新增 `web/config.js` 注入 `API_BASE` / `WS_BASE`；`app.js` 的 `apiGet/apiPost` 加上可配置前缀；保留 same-origin 默认以兼容本地 webapp。 |

### 1.2 框架与库选型

- **服务框架**：`FastAPI` + `uvicorn[standard]`。异步、自带 OpenAPI、与 Python 类型系统契合；Core Worker 与网关均为 FastAPI 子应用，P0 由单一入口 `svstudio cloud-serve` 启动（网关挂载 Core 路由 + 代理 Core）。
- **配置**：`pydantic-settings`（读 `SV_CLOUD_*` 环境变量 + `.env`）。
- **数据建模/校验**：`pydantic`（请求/响应 `schemas`）。
- **对象存储**：本地 `LocalObjectStore`（直接读写本地目录，无依赖）；云端 `S3ObjectStore`（`boto3`，兼容 MinIO）。
- **元数据库**：统一用 `SQLAlchemy>=2.0` 异步核心层 —— 本地 `sqlite+aiosqlite://`，云端 `postgresql+asyncpg://`，**同一套 schema、仅方言切换**（避免两套实现）。
- **事件总线**：本地 `InMemoryEventBus`（asyncio 进程内）；近云本地替代 `RedisStreamsBus`（`redis.asyncio`）；真云 `KafkaEventBus`（`aiokafka`）。
- **远程 Core 客户端 / 测试**：`httpx`（异步 HTTP 客户端，用于 `HttpCoreClient` 与网关集成测试）。
- **鉴权占位**：`AuthProvider` 接口；P0 默认 `NoneAuthProvider`（放行并注入假用户声明），预留 `JwtAuthProvider`（`PyJWT` 校验 Bearer，仅占位未接 IdP）。

### 1.3 架构模式

- **分层**：`cloud.core`（叶子，无云依赖） → `cloud.storage/db/bus`（数据平面抽象） → `cloud.gateway`（编排 + 路由 + 鉴权） → `web`（Cloud Studio 前端，仅依赖 `/api/*`）。
- **依赖方向**：gateway 依赖 core/storage/db/bus/auth；**core 不反向依赖任何 cloud 模块**（保证可独立测试、本地云端同构）。
- **部署形态**：P0 单进程（网关进程内调用 `LocalCoreClient`）；依赖图本身已支持将 Core 拆为独立 Pod（切 `SV_CLOUD_CORE_RPC_MODE=http` 即可）。

---

## 2. 文件列表及相对路径

路径均相对于仓库根 `D:\WorkBuddy\SystemVerilogStudio`。

```
svstudio/cloud/__init__.py               # 包导出
svstudio/cloud/config.py                 # Settings + get_settings()（读 SV_CLOUD_* / .env）
svstudio/cloud/schemas.py                # pydantic 请求/响应模型
svstudio/cloud/run.py                    # 入口：uvicorn 启动网关+Core（svstudio cloud-serve）
svstudio/cloud/core/__init__.py
svstudio/cloud/core/worker.py            # RefactoringCore（包裹 engine/analysis/graph/recommend）+ create_core_app()
svstudio/cloud/core/rpc.py               # RpcClient 接口 + LocalCoreClient + HttpCoreClient
svstudio/cloud/storage/__init__.py
svstudio/cloud/storage/object_store.py   # ObjectStore 接口 + LocalObjectStore + S3ObjectStore
svstudio/cloud/db/__init__.py
svstudio/cloud/db/metadata.py            # MetadataDB 接口 + SQLAlchemy 模型 + Sqlite/Postgres 实现
svstudio/cloud/bus/__init__.py
svstudio/cloud/bus/event_bus.py          # EventBus 接口 + InMemoryEventBus + RedisStreamsBus + KafkaEventBus
svstudio/cloud/gateway/__init__.py
svstudio/cloud/gateway/api.py            # create_gateway_app()：鉴权中间件 + 路由 + 持久化 + 发事件
svstudio/cloud/gateway/auth.py           # AuthProvider 接口 + NoneAuthProvider + JwtAuthProvider(占位)
svstudio/web/config.js                   # 【新增】注入 window.SV_CLOUD = {API_BASE, WS_BASE}
svstudio/web/index.html                  # 【修改】先于 app.js 加载 config.js
svstudio/web/app.js                      # 【修改】apiGet/apiPost 加 API_BASE 前缀 + WS 预留
tests/test_cloud_core.py                   # RefactoringCore 计算测试（无云依赖）
tests/test_cloud_storage.py                # ObjectStore 本地/内存实现测试
tests/test_cloud_db.py                     # MetadataDB SQLite 实现测试
tests/test_cloud_bus.py                    # EventBus 内存实现测试
tests/test_cloud_gateway.py                # 端到端重命名闭环（全本地后端）
docs/cloud/P0_DESIGN.md                    # 本文
docs/cloud/sequence-diagram.mermaid        # 提取的时序图
docs/cloud/class-diagram.mermaid           # 提取的类图
```

> 注：`pyproject.toml` 需新增 `[project.optional-dependencies].cloud` 分组（见第 6 节），并在 `svstudio` console script 增加 `svstudio cloud-serve` 入口（或复用 `svstudio` CLI 子命令）。

---

## 3. 数据结构与接口（类图）

```mermaid
classDiagram
    %% ===== Core（依赖图叶子，无云依赖） =====
    class RefactoringCore {
        +SVEngine engine
        +rename(project: Dict~str,str~, cursor_file, row, col, new_name) RenameResult
        +extract(project, file, start, end, new_name) RenameResult
        +metrics(project) dict
        +graph(project) dict
        +recommend(project) dict
    }
    class RpcClient {
        <<interface>>
        +rename(project, cursor_file, row, col, new_name) RenameResult
        +extract(project, file, start, end, new_name) RenameResult
        +metrics(project) dict
        +graph(project) dict
        +recommend(project) dict
    }
    class LocalCoreClient {
        -RefactoringCore _core
        +rename(...) RenameResult
    }
    class HttpCoreClient {
        -str base_url
        +rename(...) RenameResult
    }

    %% ===== 数据平面 =====
    class ObjectStore {
        <<interface>>
        +put_text(bucket, key, text) str
        +get_text(bucket, key) str
        +list_objects(bucket, prefix) List~str~
        +delete(bucket, key) void
    }
    class LocalObjectStore
    class S3ObjectStore
    class MetadataDB {
        <<interface>>
        +create_project(name, owner) ProjectRow
        +get_project(pid) ProjectRow
        +save_edit_session(...) EditSessionRow
        +list_projects() List~ProjectRow~
    }
    class SqliteMetadataDB
    class PostgresMetadataDB
    class EventBus {
        <<interface>>
        +publish(topic, event) void
        +subscribe(topic, handler) void
    }
    class InMemoryEventBus
    class RedisStreamsBus
    class KafkaEventBus

    %% ===== 网关 + 鉴权 =====
    class ApiGateway {
        +AuthProvider auth
        +RpcClient core
        +ObjectStore store
        +MetadataDB meta
        +EventBus bus
        +open_project(req) dict
        +rename(req) dict
        +get_file(pid, path) str
    }
    class AuthProvider {
        <<interface>>
        +resolve(token) Claim
    }
    class NoneAuthProvider
    class JwtAuthProvider

    %% ===== 配置 =====
    class Settings {
        +str cloud_env
        +str object_store_backend
        +str metadata_db_url
        +str event_bus_backend
        +str core_rpc_mode
        +str core_worker_url
        +str auth_mode
        +str log_level
    }

    %% ---- 关系 ----
    RpcClient <|.. LocalCoreClient
    RpcClient <|.. HttpCoreClient
    LocalCoreClient --> RefactoringCore
    ObjectStore <|.. LocalObjectStore
    ObjectStore <|.. S3ObjectStore
    MetadataDB <|.. SqliteMetadataDB
    MetadataDB <|.. PostgresMetadataDB
    EventBus <|.. InMemoryEventBus
    EventBus <|.. RedisStreamsBus
    EventBus <|.. KafkaEventBus
    AuthProvider <|.. NoneAuthProvider
    AuthProvider <|.. JwtAuthProvider
    ApiGateway --> RpcClient
    ApiGateway --> ObjectStore
    ApiGateway --> MetadataDB
    ApiGateway --> EventBus
    ApiGateway --> AuthProvider
    ApiGateway ..> Settings : get_settings()
```

**关键接口签名（节选）**

```python
# cloud/core/worker.py
class RefactoringCore:
    def __init__(self, backend: str = "auto"): ...
    def rename(self, project: Dict[str,str], cursor_file: str, row: int, col: int, new_name: str) -> RenameResult: ...
    # 直接调用 SVEngine.rename（纯计算，不落盘）；等价 refactor.rename_at(apply=False) 语义

# cloud/storage/object_store.py
class ObjectStore(Protocol):
    def put_text(self, bucket: str, key: str, text: str) -> str: ...
    def get_text(self, bucket: str, key: str) -> str: ...
    def list_objects(self, bucket: str, prefix: str) -> List[str]: ...
    def delete(self, bucket: str, key: str) -> None: ...

# cloud/db/metadata.py
class MetadataDB(Protocol):
    async def create_project(self, name: str, owner: str) -> ProjectRow: ...
    async def get_project(self, pid: str) -> Optional[ProjectRow]: ...
    async def save_edit_session(self, pid: str, user: str, edits: List[dict]) -> int: ...
    async def list_projects(self) -> List[ProjectRow]: ...

# cloud/bus/event_bus.py
class EventBus(Protocol):
    async def publish(self, topic: str, event: dict) -> None: ...
    def subscribe(self, topic: str, handler) -> None: ...

# cloud/gateway/api.py
class ApiGateway:
    def rename(self, req: RenameRequest) -> RenameResponse: ...
    # 1) auth.resolve  2) store 读取工程到内存  3) core.rename  4) store 回写变更文件
    # 5) meta.save_edit_session  6) bus.publish("refactor.applied", event)  # 审计占位
```

---

## 4. 调用流程（时序图）— 一次云端重命名

```mermaid
sequenceDiagram
    autonumber
    actor U as Cloud Studio（浏览器）
    participant FE as web/app.js（API_BASE 指向网关）
    participant GW as ApiGateway（FastAPI）
    participant Auth as AuthProvider（占位）
    participant OS as ObjectStore
    participant RPC as RpcClient（LocalCoreClient）
    participant Core as RefactoringCore
    participant META as MetadataDB
    participant BUS as EventBus

    U->>FE: F2 重命名 (file, line, col, newName)
    FE->>GW: POST /api/projects/{pid}/rename
    GW->>Auth: resolve(Bearer token)
    Auth-->>GW: Claim{user, scopes}
    GW->>OS: list_objects + get_text(bucket, projects/{pid}/files/*)
    OS-->>GW: project: Dict[str,str]（内存）
    GW->>RPC: rename(project, file, row, col, new_name)
    RPC->>Core: SVEngine.rename(...)  # 纯计算
    Core-->>RPC: RenameResult{changed_files}
    RPC-->>GW: RenameResult
    GW->>OS: put_text(bucket, projects/{pid}/files/{f}, new_text)  # 每个变更文件
    GW->>META: save_edit_session(pid, user, edits)
    GW->>BUS: publish("refactor.applied", event)  # 审计占位（P0 仅记录）
    BUS-->>GW: ack
    GW-->>FE: {code:0, data:{changed:[...], edits:[...]}}
    FE->>GW: GET /api/projects/{pid}/file?path=f  # 逐个刷新
    GW->>OS: get_text(...)
    OS-->>GW: new_text
    GW-->>FE: {path, content}
    FE-->>U: 编辑器更新
```

> 说明：P0 以**对象存储充当工作副本缓存**（ADR-003 中"VCS 为真相源"的 P0 占位；真正 Git/SVN 接入在 P1 VCS Gateway）。写操作一律经 `EventBus` 异步发事件，为 P2 审计服务的事件溯源预留一致边界。

---

## 5. 有序任务列表（工程师直接消费，按依赖排序）

> 遵循「最大 5 个任务 / 每任务 ≥3 文件 / 首个为基础设施」的硬约束。T01 为全部依赖根；T02–T04 互相独立、并行可行；T05 依赖 T01–T04。

### T01 — 项目基础设施：包骨架 + 配置 + 入口 + 依赖声明  **[P0]**
- **源文件**：`svstudio/cloud/__init__.py`、`svstudio/cloud/config.py`、`svstudio/cloud/schemas.py`、`svstudio/cloud/run.py`、`svstudio/cloud/core/__init__.py`、`svstudio/cloud/storage/__init__.py`、`svstudio/cloud/db/__init__.py`、`svstudio/cloud/bus/__init__.py`、`svstudio/cloud/gateway/__init__.py`、`pyproject.toml`（新增 `.cloud` 可选依赖与 `cloud-serve` 入口）
- **依赖**：无
- **交付**：可 `pip install -e ".[cloud]"`；`get_settings()` 读 `SV_CLOUD_*`；`svstudio cloud-serve` 能起一个空 FastAPI（健康检查 `/healthz`）。

### T02 — 核心封装 RefactoringCore + RPC  **[P0]**
- **源文件**：`svstudio/cloud/core/worker.py`、`svstudio/cloud/core/rpc.py`、`tests/test_cloud_core.py`
- **依赖**：T01
- **交付**：`RefactoringCore` 包裹 `SVEngine`/`analysis`/`graph`/`recommend`（**不重写算法**）；`create_core_app()` 暴露 `/core/rename|extract|metrics|graph|recommend`；`LocalCoreClient`（进程内）+ `HttpCoreClient`（远程）实现 `RpcClient`。

### T03 — 数据平面抽象与本地实现  **[P0]**
- **源文件**：`svstudio/cloud/storage/object_store.py`、`svstudio/cloud/db/metadata.py`、`svstudio/cloud/bus/event_bus.py`、`tests/test_cloud_storage.py`、`tests/test_cloud_db.py`、`tests/test_cloud_bus.py`
- **依赖**：T01
- **交付**：`ObjectStore`（Local/S3）、`MetadataDB`（SQLAlchemy 异步：SQLite/Postgres 同 schema）、`EventBus`（InMemory/Redis/Kafka）三个 Protocol 与本地默认实现；工厂函数按 `Settings` 选择后端。

### T04 — 网关 + 鉴权占位 + 闭环路由  **[P0]**
- **源文件**：`svstudio/cloud/gateway/api.py`、`svstudio/cloud/gateway/auth.py`、`tests/test_cloud_gateway.py`
- **依赖**：T01、T02、T03
- **交付**：`create_gateway_app()` 含 `AuthProvider` 中间件（None/JWT 占位）、`/api/projects`(上传/列出)、`/api/projects/{pid}/tree`、`/api/projects/{pid}/file`、`/api/projects/{pid}/rename`；rename 走「读工程→core.rename→回写对象存储→存 meta→发事件」闭环。

### T05 — 前端指向云端 + 集成联调  **[P0]**
- **源文件**：`svstudio/web/config.js`、`svstudio/web/index.html`、`svstudio/web/app.js`（以及复用 T04 的 `test_cloud_gateway.py` 做端到端联调）
- **依赖**：T01、T04
- **交付**：`config.js` 注入 `API_BASE`/`WS_BASE`（默认 same-origin）；`app.js` 的 `apiGet/apiPost` 加可配置前缀；`/api/open` 兼容云端 `projectId`；预留 `WS_BASE`（`/ws` 占位端点，不实现实时协同）；跑通「指向云端 → 拉取 → 编辑 → 提交重命名」最小闭环。

---

## 6. 依赖包列表（新增第三方依赖，标注本地替代）

新增于 `pyproject.toml` 的 `[project.optional-dependencies].cloud`：

```
- fastapi>=0.110           # Core Worker + 网关（本地/云端同用）
- uvicorn[standard]>=0.29  # ASGI 服务器（本地/云端同用）
- pydantic>=2.6            # schemas（本地/云端同用）
- pydantic-settings>=2.2   # 读 SV_CLOUD_* 环境变量 + .env（本地/云端同用）
- httpx>=0.27              # HttpCoreClient + 集成测试（本地/云端同用）
- sqlalchemy>=2.0          # 统一 ORM/异步核心（本地 SQLite / 云端 Postgres 同 schema）
- aiosqlite>=0.20          # 本地元数据库驱动
- asyncpg>=0.29            # 云端元数据库驱动（PostgreSQL 异步）
- boto3>=1.34              # 云端对象存储（S3/MinIO，均兼容 boto3）
- redis>=5.0               # 近云本地事件总线替代（Redis Streams）
- aiokafka>=0.11           # 真云事件总线（Kafka）
- pyjwt>=2.8               # 鉴权占位 JwtAuthProvider（仅校验，未接 IdP）
```

**能力 → 本地默认 / 云端实现 / 本地替代** 对照：

| 能力 | 本地默认实现 | 云端实现 | 本地可跑替代 |
|------|-------------|---------|-------------|
| 对象存储 | `LocalObjectStore`（文件系统） | `S3ObjectStore`（boto3 → S3/MinIO） | 本地起 MinIO（boto3 兼容） |
| 元数据库 | `SqliteMetadataDB`（sqlite+aiosqlite） | `PostgresMetadataDB`（postgresql+asyncpg） | — |
| 事件总线 | `InMemoryEventBus`（进程内） | `KafkaEventBus`（aiokafka） | `RedisStreamsBus`（redis.asyncio） |
| 鉴权 | `NoneAuthProvider`（放行+假用户） | `JwtAuthProvider`（校验 Bearer） | — |
| Core RPC | `LocalCoreClient`（进程内） | `HttpCoreClient`（远程 Worker） | — |

---

## 7. 共享知识（跨文件约定）

- **配置来源**：统一 `svstudio.cloud.config.get_settings()`；键名大写前缀 `SV_CLOUD_*`，支持 `.env` 覆盖。`cloud_env ∈ {local, cloud}` 决定后端默认值。
- **对象存储键约定**：工程文件键 `projects/{pid}/files/{rel_path}`；`rel_path` 经 `svstudio.util.norm_path` 归一化（复用现有工具，避免路径穿越）。
- **元数据库表**：`projects(id, name, owner, created_at)`、`edit_sessions(id, pid, user, edits_json, created_at)`；事件由 `EventBus` 承载，P0 不在库内落事件表（为 P2 事件溯源留接口）。
- **统一响应体**：`{"code": int, "data": Any, "message": str}`；`code==0` 成功；HTTP 状态 `400/401/404/409/500` 对应客户端/鉴权/未找到/冲突/服务端错误。
- **行/列约定**：前端 Monaco 为 **1-based**；引擎为 **0-based**。网关在边界做 `row-1, col-1` 转换（与现有 `webapp.py` 一致），Core 内部保持 0-based。
- **字符与编码**：文件内容一律 UTF-8；`norm_path` 归一化路径；变更以 `RenameResult.changed_files: Dict[file, new_text]` 表示。
- **时间**：统一 ISO-8601 UTC（`datetime.now(timezone.utc)`）。
- **日志格式**：`svstudio.cloud.*` logger；结构化字段 `ts, level, svc, trace_id, msg`（`structlog` 或标准 logging JSON formatter）。
- **模块边界（硬约束）**：`svstudio.cloud.core` **禁止 import** `storage/db/bus/gateway`；gateway 依赖 core+数据平面；前端只依赖 `/api/*`。Core 因此可独立单测、本地云端同构。
- **异步一致性**：所有写操作经 `EventBus.publish` 异步通知（审计占位）；P0 审计订阅者仅记录日志/内存累计，不阻断主流程（最终一致性边界）。
- **WebSocket 预留**：网关暴露占位端点 `GET /ws`（返回 101 或 426 说明未启用）；前端 `WS_BASE` 默认空，非空时后续阶段接入实时状态/仿真日志流。

---

## 8. 待明确事项（P0 内仍需确认）

1. **鉴权方案**：P0 用占位（None/JWT stub）。是否需在 P0 即接入 OIDC/租户 IdP？正式方案与令牌发放方待定。
2. **WebSocket 范围**：P0 仅"预留"端点，不实现实时协同（P2）。需确认前端 WS 用途边界（仅状态/仿真日志？还是协同光标？）。
3. **工程如何"装入云端"**：VCS Gateway 在 P1。P0 通过 `POST /api/projects`（上传文件到对象存储）或本地目录导入来 bootstrap 工程；需确认 P0 接受"上传式"初始化（而非 git clone）。
4. **容器编排**：P0 不假设 K8s；Core 以"可分离部署"为目标但单进程运行。是否需提供 `Dockerfile` / `compose.yaml` 待定。
5. **多租户隔离**：P0 单租户占位（user claim 来自 auth 占位）；租户级数据前缀/RLS 留 P4。
6. **事件 schema 演进**：ADR-003 要求版本化事件，具体向后兼容策略留 P2 细化。
7. **extract 是否纳入 P0**：建议与 rename 共用一套闭环（同走纯计算），但需确认 P0 范围是否含 `extract` 提交。
8. **前端"Open Project"交互**：本地 `pick_folder` 与云端 project picker 的切换 UX（建议用 `?api=` 或 `config.js` 注入）方案待定。

---

## 附：任务依赖图

```mermaid
graph TD
    T01[T01 基础设施/配置/入口/依赖] --> T02[T02 Core+Rpc]
    T01 --> T03[T03 数据平面]
    T01 --> T04[T04 网关+鉴权]
    T02 --> T04
    T03 --> T04
    T01 --> T05[T05 前端指向云端]
    T04 --> T05
```
