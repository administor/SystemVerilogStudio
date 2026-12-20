# SV 开发套件 — 模块地图（Module Map）

> 配套 `docs/ARCHITECTURE.md`。本文把"架构代码"逐文件落到 `svstudio/` 包内，
> 标注每个模块的**职责、依赖方向、是否冻结**。阅读顺序：先看 `ports`（叶子）→
> `kernel`（装配）→ `suite`（门面）→ 交付面（薄壳）。

## 依赖方向（必须单向）

```
交付面(cli/app/webapp/server/cloud)  →  suite  →  kernel  →  ports  →  adapters/engines
        （只调 SVStudio）        （组合根）  （纯叶子，不反向依赖上层）
```

---

## 1. 冻结接口面 `svstudio/ports/`（叶子，绝不 import kernel/ide/cloud）

| 文件 | 内容 | 关键导出 |
|---|---|---|
| `ports/__init__.py` | 单一导入面；重导出既有端口 + 定义新端口；**不 re-export kernel** | 全部端口名 |
| `ports/eventbus.py` | 事件/感知总线 | `EventBus`(Protocol) / `InProcessEventBus` |
| `ports/project.py` | 工作区抽象 | `ProjectPort` / `FileSystemProject` |
| `ports/language.py` | 解析 / 语义查询 | `LanguageServicePort` / `TreeSitterLanguageService` |
| `ports/refactoring.py` | 重构核心门面 | `RefactoringPort` / `EngineRefactoringAdapter` |
| `ports/collaboration.py` | 多人协同编排 | `CollaborationSessionPort` / `LocalCollaborationSession` / `WebSocketCollaborationSession` / `UserPresence` |

> `StudioKernel` / `CapabilityRegistry` 住在 `svstudio.kernel`，**不**在此重导出。

---

## 2. 组合根 `svstudio/kernel.py`（装配层，**可**依赖 ports）

| 类 | 职责 |
|---|---|
| `CapabilityRegistry` | 集中登记当前激活的能力实现（`register/get/has/snapshot`） |
| `StudioKernel` | 组合根：组装 `ProjectPort`/`LanguageServicePort`/`RefactoringPort`/`SyncTransport`/`EventBus`/`CollaborationSessionPort` + `REGISTRY`；`load_extensions()` / `status()` / `shutdown()` |

构造函数签名（全可选，缺失能力优雅降级）：
```python
StudioKernel(root=None, project=None, language=None, refactoring=None,
             sync=None, collaboration=None, bus=None, tools_toml=None)
```

---

## 3. 套件门面 `svstudio/suite.py`（所有交付面的唯一入口）

| 符号 | 职责 |
|---|---|
| `Capability` | 单个能力的可见描述（`id`/`label`/`status`/`backed_by`/`note`） |
| `SVStudio` | 站 Kernel 之上：`capabilities()` 能力表；`rename/extract_variable/list_definitions`；`join_room/leave_room/publish_op/presence`；`lint/format/open_waveform/simulate`（走 `REGISTRY`，缺后端安全降级） |

---

## 4. 适配器（可插拔实现层）

| 路径 | 内容 |
|---|---|
| `adapters/base.py` | `ToolAdapter`(ABC) + `ToolKind`(editor/simulator/waveform/linter/formatter) + `ToolResult` + `AdapterRegistry` + 全局 `REGISTRY` + `Simulator/Waveform/Linter/FormatterAdapter`(抽象) |
| `adapters/editor.py` | `EditorAdapter` + `NormalEditorAdapter` / `VimEditorAdapter` |
| `adapters/tools.toml` | 工具适配器的激活配置（被 `StudioApp` / `StudioKernel` 读取） |
| `extensions/api.py` | `Extension` / `ExtensionContext` / `Command` / `ViewContribution`（插件契约） |
| `extensions/context.py` | `IDEExtensionContext`（持有 `RefactoringCore`） |
| `extensions/refactor.py` | `RefactorExtension`（首个插件，能力 #1 的载体） |
| `sync/base.py` | `DocumentOperation` / `OpType` / `SyncTransport`(Port) |
| `sync/local.py` | `LocalTransport`（loopback 实现） |

---

## 5. 引擎与领域（被端口实现包住，可替换）

| 文件 | 内容 |
|---|---|
| `engine.py` | `SVEngine`：解析 + 节点级 token 替换重命名；**`pyslang` 惰性导入**（line 357） |
| `core.py` | `RefactoringCore`：重构门面（rename/extract/analyze/build_graph/recommend） |
| `refactor.py` | 旧式 `Project` / `rename_at` / `summarise` / `undo_run`（CLI 兼容路径） |
| `symbols.py` | `Symbol` / `Location` / `SymbolKind` |
| `history.py` | `HistoryStore`（重命名历史 / 撤销） |
| `util.py` | `norm_path`（注意：小写盘符 `C:`→`c:`）、`make_diff` 等 |
| `graph.py` / `analysis.py` / `recommend.py` | 项目级分析 / 图 / 推荐（被 `RefactoringPort` 暴露） |

---

## 6. 交付面（薄壳，只调 `SVStudio` / 端口）

| 文件 | 交付物 | 当前状态 |
|---|---|---|
| `cli.py` | `svstudio` CLI 命令 | rename/extract/history/undo/symbols/serve/gui/web/cloud-serve；**待**统一改走 `SVStudio` |
| `app.py` | `StudioApp`：IDE 组合根（HTTP/webapp） | 当前自带装配逻辑；后续改为 `SVStudio` 的薄壳 |
| `webapp.py` | HTTP 后端（`Handler` 驱动，137 测试） | 被 `app.py` / `studio_main.py` 复用 |
| `desktop.py` | 原生窗口启动器（pywebview / 浏览器兜底） | 薄壳 |
| `server.py` | LSP server（pygls） | **`pygls`/`lsprotocol` 惰性导入**；独立部署 |
| `studio_main.py` | 桌面 exe 入口 | `webapp` 启动 + 原生窗口 |
| `cloud/run.py` | 云端网关入口（uvicorn+fastapi） | **独立部署单元，不冻结进 exe** |
| `web/` | Monaco 编辑器 + vis-network 前端 | 被 `studio.spec` 打包为 `datas` |

---

## 7. 构建与打包

| 文件 | 作用 |
|---|---|
| `packaging/pyinstaller/studio.spec` | 桌面 exe 的 PyInstaller spec。`hiddenimports` 用 `collect_submodules("svstudio")` 但**过滤掉 `svstudio.cloud.*`**；`excludes=["pytest","pyslang","svstudio.cloud"]` |
| `build_studio.ps1` / `build_studio.sh` | 触发上面 spec 的构建脚本 |

---

## 8. 测试（质量门）

| 位置 | 覆盖 |
|---|---|
| `tests/unit/test_ports.py` | 端口抽象性 + `FileSystemProject` + `TreeSitterLanguageService` + `EngineRefactoringAdapter` + 协同 + `StudioKernel` 装配 |
| `tests/unit/test_suite.py` | `SVStudio` 门面：能力表 / 重构走端口 / 工具缺失安全降级 / shutdown |
| `tests/gui/` | 拟人化 GUI 测试（服务 demo 的临时副本，隔离无污染） |
| `tests/unit/test_cloud_*` | 云端网关（auth / gateway / db） |

**全套件状态：162 passed / 1 skipped / 0 failed**（含 GUI）。
