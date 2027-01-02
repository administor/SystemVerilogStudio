# SV Studio — 接口契约（Contract-First · 冻结 v0.1.0）

> **本文件是接口唯一真相源（Single Source of Truth）。** 任何组件开工前必须先在此冻结接口契约；契约经评审后，各组件按契约**并行独立开发**（消费方用 Stub/Fake 先行，提供方按契约落地，契约测试做集成闸门）。
>
> 配套原则见 `docs/ROADMAP.md` §3（接口先行 / 设计模式 / 并行开发）。本文件随代码冻结 **v0.1.0**，破坏性变更走 major 并显式弃用期。
>
> 三文并用，互为闭环（团队共识 = 承诺 ＋ 为何 ＋ 边界）：本文冻结"**承诺什么**"（接口契约）；[`DESIGN-PHILOSOPHY.md`](./DESIGN-PHILOSOPHY.md) 说明"**为何如此**"（五支柱 + 五铁律）；[`ARCHITECTURE-CORE.md`](./ARCHITECTURE-CORE.md) 钉死"**什么是 core、core 边界在哪**"——其中 `core/`（语义模型）是本文件全部契约的归属根基。评审时三文并用。
>
> 所有契约以**现有引擎真实 API** 为基准（见文末「现状映射」），新增/调整须回溯更新本文档。

---

## 0. 通用约定（Conventions）

| 项 | 约定 |
|---|---|
| **坐标系统** | 行/列：**1-based**（人类/编辑器/LSP 友好）；字节偏移：**0-based byte offset**（引擎内部 splice 用）。文档模型统一用 `start_byte/end_byte`(0-based) 表达区间。 |
| **位置序列化** | `Location {file, line(1), col(1), start_byte(0), end_byte(0)}`（见 `svstudio/symbols.py`）。 |
| **版本化** | 语义化版本 `MAJOR.MINOR.PATCH`；接口破坏性变更 = MAJOR，并保留弃用期。 |
| **错误契约** | 同步 Python 接口抛 `ValueError`/`KeyError`（输入错误）或领域异常；REST 用 HTTP 状态码 + `{"error": "...", "code": N}`；工具适配层统一 `ToolResult{ok, error, exit_code, stderr}`。 |
| **JSON 编码** | 所有跨进程/跨网络载荷为 UTF-8 JSON；`bytes` 以 base64 或 hex 字符串表示。 |
| **不可逆操作** | 写盘/改名/编译前必须支持 `dry_run`/`apply=False` 预览（见 Core API）。 |

---

## 1. Core 引擎 API（重构核心门面 / Facade）

> 归属：`svstudio.core.RefactoringCore`（Facade，聚合 `engine`/`analysis`/`graph`/`recommend`/`refactor`）。**扩展与 IDE 只依赖此门面，不依赖引擎内部模块**（§4.3 复用保证）。
>
> **2026-07-23 重构第一步 + 第二步 + 第三步**：`svstudio.core` 现为包（原 `core.py` 转为 `svstudio/core/__init__.py`）。语义模型面（`SVEngine` / `SymbolIndex` / `collect_diagnostics` / `SEVERITY_*`）与 `SemanticCore` 门面（语言无关语义内核，**已是 `ExtensionContext.core` 的注入对象**，见 `docs/ARCHITECTURE-CORE.md` 步骤 2）在此导出。`RefactoringCore` 在**步骤 3 已迁到 `svstudio/features/refactoring.py`**（重构是 feature，非 core）；`svstudio.core.RefactoringCore` 仅为兼容 re-export（供 `ports/refactoring.py` 与云侧复用），其实现单一归属 `features/`，`core/__init__.py` 不再含重复实现。现有契约测试零改动。

### 1.1 低层引擎 `SVEngine`（稳定，来自 `svstudio/engine.py`）
```python
SVEngine(backend: str = "auto")          # "auto" | "treesitter" | "slang"

parse(text: str) -> "Tree"              # 返回 tree-sitter Tree
classify(tree, row: int, col: int) -> Optional[Target]
rename(project: Dict[str,str], cursor_file: str, row: int(0-based line),
       col: int(0-based byte col), new_name: str) -> RenameResult
extract_variable(project: Dict[str,str], file: str,
       start: int(0-based byte), end: int, new_name: Optional[str]=None) -> RenameResult
list_definitions(text: str, file: str="") -> List[Symbol]
```

### 1.2 门面 `RefactoringCore`（推荐入口）
```python
RefactoringCore(backend: str = "auto")

# 重构（与 1.1 同语义，经 Facade 暴露）
rename(project, cursor_file, row, col, new_name) -> RenameResult
extract_variable(project, file, start, end, new_name=None) -> RenameResult
list_definitions(text, file="") -> List[Symbol]

# 分析 / 图 / 推荐（聚合自 analysis/graph/recommend）
analyze_project(texts: Dict[str,str]) -> dict            # summarize() 后的聚合指标
build_graph(texts: Dict[str,str]) -> DesignGraph
recommend(texts: Dict[str,str]) -> List[Recommendation]
```

### 1.3 历史感知层（来自 `svstudio/refactor.py`）
```python
Project.load(root: str) -> Project
rename_at(engine, project, cursor_file, row, col, new_name,
          history: Optional[HistoryStore]=None, apply: bool=True) -> RenameResult
undo_run(history, run_id: int, project: Optional[Project]=None) -> Dict[str,str]
```
- `apply=False` 时只计算 `RenameResult`，**不落盘**（满足 §0 不可逆预览契约）。

### 1.4 核心数据结构（冻结）
```python
RenameKind = "type" | "scoped"
Target{kind, old_name, scope_file, scope_start, scope_end, project_wide, enclosing_kind?}
Edit{file, start(0-based byte), end, old, new, line(1-based), col(1-based)}
RenameResult{edits: List[Edit], changed_files: Dict[file,new_text], target: Optional[Target]}
Symbol{name, kind: SymbolKind, decl: Location, scope?, scope_file?, references: int}
SymbolKind = module|interface|package|class|program|port|signal|variable|
             parameter|localparam|typedef|enum_member|struct|enum|function|task|
             instance|macro|other
Recommendation{...}  # 见 recommend.py
DesignGraph{ nodes: List[GraphNode], edges: List[GraphEdge] }
```

---

## 2. ToolAdapter 家族（外部工具解耦，§6）

> 归属：`svstudio/adapters/`。每个外部工具包一个 Adapter，实现统一基类；配置驱动切换（§6.3 合规）。**替换/升级工具 = 新增一个 adapter 文件 + `tools.toml` 一行，不改 IDE 主干。**

### 2.1 基类契约（来自 `adapters/base.py`）
```python
class ToolAdapter(ABC):
    kind: ToolKind                      # EDITOR|SIMULATOR|WAVEFORM|LINTER|FORMATTER
    name: str                           # 稳定 id，如 "verilator"
    display_name: str
    @abstractmethod
    def is_available(self) -> bool: ... # 后端二进制是否可用
    @abstractmethod
    def run(self, *args, **kwargs) -> ToolResult: ...

@dataclass
class ToolResult:                       # 统一结果信封
    ok: bool
    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0
    data: Dict[str, object] = {}        # 结构化载荷（诊断/波形 url 等）
    error: Optional[str] = None

class AdapterRegistry:                  # Strategy + Factory
    def register(self, kind, name, cls): ...
    def create(self, kind, name, **cfg) -> ToolAdapter: ...
    def names(self, kind) -> List[str]: ...
```

### 2.2 各工具接口
```python
class EditorAdapter(ToolAdapter):       # kind=EDITOR
    mode: EditorMode = "normal"|"vim"|"emacs"
    activate(editor, status_node=None) -> None     # 附加交互层（vim 模式）
    deactivate() -> None                            # 还原 normal
    is_active() -> bool

class SimulatorAdapter(ToolAdapter):    # kind=SIMULATOR
    compile(files: List[str], opts: Dict[str,str]) -> ToolResult   # 产物/诊断
    simulate(artifact: str, opts: Dict[str,str]) -> ToolResult     # 可能产 VCD/FST

class WaveformAdapter(ToolAdapter):     # kind=WAVEFORM
    open(path: str) -> str              # 返回可预览 URL / 启动查看器

class LinterAdapter(ToolAdapter):       # kind=LINTER
    lint(files: List[str], opts) -> ToolResult   # data["diagnostics"]: List[Diag]

class FormatterAdapter(ToolAdapter):    # kind=FORMATTER
    format(text: str, opts) -> ToolResult        # data["formatted"]: str
```

### 2.3 子进程协议（合规铁律）
- GPL/LGPL 工具（iverilog/GPL、Verilator/LGPL、GTKWave/GPL）**仅以独立子进程调用**，绝不静态链接或内联源码 → IDE 本身可闭源商用。
- 交互：stdout/stderr + 退出码 + 临时文件；结构化结果写 `ToolResult.data`。
- 工具路径由 `tools.toml` 配置，IDE 不分发 GPL 二进制。

```toml
# adapters/tools.toml
[editor]  active = "normal"            # normal | vim
[simulator] active = "iverilog"        # iverilog | verilator
[waveform]  active = "gtkwave"         # gtkwave | surfer
[linter]    active = "verible"         # verible(Apache-2.0) | verilator
[formatter] active = "verible"
```

---

## 3. Extension API（首部功能插件化 / 可独立发布，§8）

> 归属：`svstudio/extensions/`。**自研功能（智能重构/度量/类图/推荐）与第三方扩展走同一 `Extension` 契约**。IDE 平台只提供 `ExtensionContext`，功能全部外置。禁用扩展后其命令/视图消失且无残留 = 解耦成立。

### 3.1 契约（来自 `extensions/api.py`）
```python
@dataclass
class Command: id: str; title: str; run: Callable[..., Any]

@dataclass
class ViewContribution: id: str; title: str; factory: Callable[[ExtensionContext], Any]

@dataclass
class Route:                            # 扩展贡献的 HTTP 路由（端口）
    method: str                         # "GET" | "POST" | "PUT"
    path: str                           # 精确路由串，如 "/api/chat"
    handler: Callable[[ExtensionContext, Any], Any]  # (ctx, data) -> 可序列化载荷

class ExtensionContext:                 # IDE 平台提供给扩展的服务
    register_command(cmd: Command) -> None
    register_view(view: ViewContribution) -> None
    register_route(route: Route) -> None
    get_route(method: str, path: str) -> Optional[Route]
    get_core() -> SemanticCore          # 扩展依赖语义内核门面（port），不依赖引擎内部
    settings(key: str, default=None) -> Any

class Extension(ABC):
    id: str; version: str
    activate(ctx: ExtensionContext) -> None
    deactivate() -> None
```

### 3.2 Manifest（独立发布单元）
每个扩展含 `manifest.json`（`id`/`name`/`version`/`engines.core`/`contributes.commands`/`contributes.views`）。可单独版本化、上架市场。示例见 `extensions/refactor/manifest.json`。

### 3.3 测试替身（Consumer-First，§3.4）
`extensions/testing.py: StubExtensionContext` —— 内存实现，使扩展可在**无 IDE 运行**时开发/测试。

---

## 4. Webapp REST + LSP JSON-RPC（前端 ↔ 后端，§10/§11）

> 归属：`svstudio/webapp.py`（REST）、`svstudio/server.py`（LSP）。新增端点须先在此冻结 schema。

### 4.1 REST 端点（已存在，冻结）
| 方法 | 路径 | 请求 | 响应 |
|---|---|---|---|
| GET | `/api/status` | — | `{status, version}` |
| GET | `/api/pick_folder` | — | 原生文件夹选择：`{root}`（`root` 为**绝对路径**；非桌面外壳/无原生对话框时 `root:null`，前端回退路径输入）。**前端取项目根目录绝对路径的唯一契约入口** |
| GET | `/api/tree` | — | 文件树 |
| GET | `/api/file?path=` | — | 文件内容 |
| GET | `/api/metrics` | — | 复杂度报告 |
| GET | `/api/graph` | — | 设计图（重构前） |
| GET | `/api/history?db=` | — | 重构历史 |
| GET | `/api/tools` | — | 工具可用性（经真实 AdapterRegistry 探测，含内置工具）：`{tools:{verilator,iverilog,vcs,xrun}, paths:{verilator,iverilog}}` |
| GET | `/api/git_status` | — | Git 状态 |
| GET | `/api/version` | — | 版本 |
| POST | `/api/open` | `{root}` | 加载工程：`{root, files, project_files:[根目录一级 *.svstudio 文件名]}` |
| POST | `/api/rename` | `{file, line, col, newName}` | `RenameResult` |
| POST | `/api/extract` | `{file, start, end, newName}` | `RenameResult` |
| POST | `/api/extract_module` | `{file, start, end, newName, ports?:[{name,direction}]}` | `{changed:[relPath...], ports:[{name,direction,reason}], module:string, instance:string}` |
| POST | `/api/extract_port` | `{file, signal, module?, direction?}` | `{changed:[relPath...], signal:string, direction:"input"\|"output"\|"inout", inferred:bool}` |
| POST | `/api/recommend` | — | 推荐列表 |
| POST | `/api/graph_after` | — | 重构后设计图 |
| POST | `/api/undo` | `{db, run}` | 还原映射 |
| POST | `/api/project_save` | `{path?}` | 另存项目配置副本：返回 `{saved, config}`。**始终写入当前完整配置**（`simulator`/`sim_params`/`filelist`/`regress` 一并保留，不再退化为最小骨架）；`path` 缺省时写回 `<root>/.svproject.json`，给出 `path` 时写该目标副本且不动原文件 |
| POST | `/api/compile` | `{opts:{top?,out?}}` | 仅编译：`ToolResult`（`data.artifact` + `data.diagnostics`） |
| POST | `/api/simulate` | `{opts:{top?}}` | 编译→仿真：`ToolResult`（`data.waveform` + `data.log`） |
| POST | `/api/regress` | `{list?:str, opts?:{root,files}, async?:bool}` | 读 `regress.list` 跑回归。**同步（默认，向后兼容原有测试）**：返回 `{total,passed,failed,results[],report_path,report_url}`；**`async:true`**：立即返回 `{job_id, status:"running"}`，回归在后台线程跑，可被 `/api/regress_stop` 取消 |
| POST | `/api/regress_stop` | `{job_id}` | 取消运行中回归：`{ok:bool, job_id, status}`，未知 job → `{ok:false, error}` |
| GET  | `/api/regress_status` | `?job=<id>` | `{job_id, status:"running"\|"done"\|"cancelled"\|"error", result}`，未知 job → `404` |
| GET  | `/api/regress_report` | `?check=1` | 报告存在性探针：**恒返回 200** `{exists:bool, path:str}`（前端先探后取，避免空态 404 在浏览器控制台留下错误）；不带 `check` 时返回报告 HTML，无报告 → `404 {"error":"no report yet; run a regression first"}` |
| POST | `/api/git_push` | `{remote?, branch?}` | 推送当前分支：`{ok, output?\|error}`（argv-only，无 shell） |
| POST | `/api/git_pull` | `{remote?, branch?}` | 拉取：`{ok, output?\|error}` |
| POST | `/api/git_branch` | `{action:"list"\|"create"\|"checkout", name?}` | `list`→`{branches:[...], current}`；`create`/`checkout`→`{ok, branch}`（name 缺失→`400`） |
| POST | `/api/sync_snapshot` | `{}` | 导出当前工程快照 zip（`application/zip` 字节流；忽略 `.git`/`.pytest-tmp`/`__pycache__`/`.svn`/`node_modules`） |
| POST | `/api/shutdown` | `{}` | 停止本地服务：`{ok:true, stopping:true}`。前端「退出」在**浏览器/无边框应用窗口**下调用它（原生壳里是 `window.close()`）；只有桌面启动器置位 `STATE.exit_on_shutdown` 时才会结束进程，测试/嵌入方调用它不会自杀 |
| POST | `/api/waveform` | `{path}` | 打开波形：`ToolResult`（后端缺失）或 `{"opened": <status>}` |
| PUT | `/api/save` | 文件内容 | 写盘 |
| GET | `/api/settings` | — | 全局首选项 `UserSettings`：`{version, theme, font_size, vim_default_on, default_simulator}` |
| POST | `/api/settings` | 部分补丁 `{theme?, font_size?, vim_default_on?, default_simulator?}` | 合并持久化后返回 `UserSettings`（`svstudio.user_settings.UserSettings.load/save/apply_update`） |

**提取重构契约（2026-12-05 冻结）**：
- 两个新端点均为 `guard=project`，与 `/api/extract` 共享「写盘 + `HistoryStore.record(kind, summary, changes)` + 刷新 `STATE["project"].texts`」流程；失败返回 `{"error": "...", "code": 400}`，不抛栈。
- `extract_module` 以**选中连续字节区间** `[start,end)`（UTF-8 byte offset）为输入，在其所属 `module_declaration` 内把该段提为新 module 并以 `.name(name)` 形式的实例替换原文本。`ports` 缺省时由 tree-sitter 做 **best-effort 启发式推断**（片段内被赋值且定义在外→`output`；只被读且定义在外→`input`；片段内声明→内部 `logic`），响应必须逐端口给出 `reason` 供前端预览让用户确认；端口连接一律用命名端口，保证可编译。跨文件搬迁不在本期范围。
- `extract_port` 把模块内部信号提升为端口；`direction` 缺省时启发式推断（只写→`output`、只读→`input`、读写→`inout`），返回 `inferred:false` 表示用户显式指定。已在端口列表中则**幂等**（`changed:[]`，不记历史）。
- 引擎层返回 `RenameResult`（复用 `Edit` / `_apply_edits` 字节偏移原语），高层 `svstudio/refactor.py` 暴露 `extract_module` / `extract_port` 写盘与 undo 包装，与 `rename_at` 同构。
- 纯标准库 / tree-sitter 实现，无外部工具、无子进程；不改变 GPL/LGPL 子进程边界。

**仿真/回归契约**（归属 `svstudio/adapters/sim_verilator.py` + `svstudio/regress.py`）：
- `ToolResult.data`：`compile` → `{"artifact":str,"mdir":str,"diagnostics":[{severity,file,line,column,message}]}`；`simulate` → `{"waveform":str,"log":str}`。
- **商用化诚实契约（2026-11-07）**：`compile` 结果新增 `runnable:bool`（`True`=生成可执行仿真产物；`False`=仅 `--lint-only` 精化，**不可仿真**）、`auto_timing:bool`（是否因 `NEEDTIMINGOPT` 自动启用 `--timing`）、`elaborated:bool`。降级路径的 `stages[].note` 必须写明降级原因（含预检查路径）。自动 `--timing` 是**错误驱动的一次性重试**，不改无延时设计的语义，用户显式传 `timing` 时完全尊重。
- **门面后端标注**：`SVStudio.compile` / `SVStudio.simulate` 在 `data` 注入 `requested_backend` / `actual_backend` / `backend_warning`。pin 的后端不可用而静默回退时 `backend_warning` 必须非空，避免把 B 后端的诊断归因给 A。`simulate()` 结果同时无条件携带 `artifact` / `runnable` / `auto_timing` / `diagnostics`（编译证据），一次调用即可证明编译+仿真两条链。
- **`runnable=False` 短路**：`SVStudio.simulate()` 检测到编译未产出可执行产物时直接返回带修复建议的失败，不再把空 `artifact` 下传给适配器。旧适配器未提供 `runnable` 时按 `bool(artifact)` 回退，行为不变。
- **自测试三态**：`python -m svstudio.selftest` / `svstudio selftest [--json]` 每一步为 `PASS` | `FAIL` | `SKIP`；`SKIP` 必须带 `reason` 且不计失败。`summary.all_green` 要求零 FAIL **且** `chains.compile` / `chains.simulate` / `chains.refactor` 均有真实证据（全 SKIP 不算绿灯）。结果保留 `iverilog`/`regress`/`verilator_emu`/`real_verilator`/`real_verilator_uvm` 既有键，新增 `backends` / `e2e` / `refactor` / `summary`。
- **产物命名契约（Verilator `--binary`）**：适配器固定传 `--Mdir <dir> --prefix <p>`，可执行文件落在 `<dir>/<p>`（Windows 加 `.exe`），`artifact` 即该绝对路径；`simulate` 以 `cwd=dirname(artifact)` 运行它。名字**就是 prefix 本身，前面没有 `V`**——生成的 makefile 链接目标是 `$(VM_PREFIX)`（实测 `--prefix uart_uvm` → `default: uart_uvm`）；常见的 `Vtop` 只是因为缺省 prefix 恰为 `V<top>`。真实 Verilator 与自测用的 CLI 模拟器（`svstudio/selftest/verilator_emu.py`）必须同名，否则契约两端漂移。
- **可执行 shim 回退**：`simulate` 先找 `artifact` 本身，找不到再按 `.cmd`/`.sh`/`.py` 顺序找同名脚本 shim（`_resolve_run_target`），使"生成脚本代替二进制"的后端（如自测模拟器）也满足同一契约。
- 诊断解析正则对齐 Verilator：`%Error|%Fatal|%Warning[-TAG]: file:line:col: msg`。
- `regress.list` 格式：每行一条 `top_module  tb.sv`（`#` 注释，留空 top 则自动探测）；每条以"全工程源集 + 测试台"喂给 `suite.simulate`，有 error 诊断即判失败。
- **异步回归取消语义**：`async:true` 时 `_r_post_regress` 起一个 daemon 线程跑 `_suite().regress`，并写入 `REGRESS_JOBS[job_id]`（`status/cancel/result`）。`/api/regress_stop` 置 `cancel` 事件；后台任务跑完后若 `cancel.is_set()` 则结果带 `cancelled:true`。同步路径（无 `async`）保持原阻塞契约，原有测试不受影响。
- **Git 端点安全边界**：`git_push/pull/branch` 全部走 argv-only `subprocess.run(["git", ...])`，**无 shell、消息/分支名作独立参数**，杜绝 flag 注入；`branch` 名缺失返回 `400`，远程不存在则 `ok:false` 带错误信息（不崩溃）。
- **快照导出**：`/api/sync_snapshot` 以 `zipfile` 遍历工程根，跳过 VCS/缓存目录，返回字节流（前端 `Blob` 下载 `svstudio-snapshot.zip`）。云端协同实现可后期替换（见 §6 `SyncTransport`），此处仅为本地离线快照。
- 许可证约束：Verilator/GTKWave 仅作独立子进程调用，绝不内联/链接（ROADMAP §6.3）。

**错误契约**：`{"error": "<msg>", "code": <int>}`；未知路由 `404`。

**项目根路径解析契约（铁律 · 2026-07-26 冻结，2026-07-26 修订）**：
- 前端**只能经原生对话框获取项目根目录的绝对路径**，再 `POST /api/open {root}` 加载。两条合法来源：
  1. **桌面外壳（pywebview exe，首选）**：`chooseProject()` 调用 `window.pywebview.api.pick_folder()` （`svstudio/desktop.py` 的 `StudioApi.js_api` 暴露）。它用 pythonnet/clr 直接弹 **Windows 文件夹选择对话框**（`FolderBrowserDialog`，无 owner 的 `ShowDialog` 跨线程安全），返回绝对路径；取消返回 `null`。
  2. **纯网页 / 无原生外壳**：`chooseProject()` 回落到 `GET /api/pick_folder`，后端返回 `root:null`，前端**回退为"输入绝对路径"文本框**（仍须是绝对路径）。
- **禁止**前端用浏览器 `<input type="file" webkitdirectory>` 或 `window.showDirectoryPicker()` 自行解析项目路径——现代浏览器与 WebView2（桌面 exe 内核）出于安全**不再向网页暴露绝对路径**：`File.path` 已被 Chrome 移除，`webkitRelativePath` 只给"项目名/子目录/文件"这种相对片段。若前端据此把"项目名"当 `root` 传给后端，`os.listdir("项目名")` 相对 cwd 解析后几乎必然失败，表现为"打开文件夹后资源管理器目录树为空"。
- **禁止**调用 `webview.windows[0].create_file_dialog(FOLDER_DIALOG)`（即 pywebview 内置 `create_file_dialog`）来弹文件夹框：该实现（`platforms/winforms.py`）从工作线程访问窗体 `parent.Handle`，在 pywebview 的 HTTP 处理线程 / js_api 线程上会抛**跨线程异常被静默吞掉**、恒返回 `None` → 永远掉回手动填路径。**必须**走 `StudioApi.pick_folder()`（clr + `FolderBrowserDialog`）这条。
- **禁止**把 `apiPost`（POST）打到 `/api/pick_folder`——该路由只在 `_GET_ROUTES` 注册，POST 会 `404` 并静默落到路径输入框，原生对话框形同虚设。
- 反模式自查：任何一个"打开项目/打开文件夹"入口，最终都必须流经 `chooseProject()`；**不得**出现直接 `doPickFolder()`/`<input webkitdirectory>` 分支，也不得出现 `create_file_dialog(FOLDER_DIALOG)` 调用。契约测试（见 `tests/contract/`）应锁定此路径。

**设计图 Graph 响应 schema**（`GET /api/graph` 与 `POST /api/graph_after` 同构；L3 分层增强）：
- `nodes[]`：`{id, label, kind, file, line, level, group}`
  - `level`：分层层级。基于 `instantiation` / `extends` 边对 DAG 做**最长路径分层**——顶层模块 / 包 / 根类 = `0`，被实例化的子模块、被继承的父类 = `+1`；`import` 边不计入分层（包是容器而非层级）。环（如相互继承）经松弛迭代封顶，保证有限。
  - `group`：聚类 / 折叠键 = **源文件 stem**（同一 `.sv`/`.svh` 内的 module/interface/package/class 归一组，供"按文件折叠"一键收拢）。
- `edges[]`：`{from, to, kind, label}`（`kind ∈ instantiation | extends | import`；`extends` 前端以虚线表示）。字段名 `from`/`to` 与 vis-network 直接对齐。
- `stats`：`{nodes, edges}`——**向后兼容，计数不变**。
- `layers`：`{ "<level>": <nodeCount> }`——各层节点数，供分层统计 / UI badge。
- `groups`：`{ "<group>": [nodeId, ...] }`——分组→成员列表，供前端一键折叠。

> 该 schema 由 `svstudio/graph.py:DesignGraph.to_json()` 产出；`level`/`group` 经 `compute_levels` / `compute_groups` 计算。新增字段不影响既有 `nodes/edges/stats` 消费方。

### 4.2 LSP JSON-RPC（已存在，冻结）
| method | 说明 |
|---|---|
| `textDocument/rename` | 跨文件 type 改名 / 作用域内改名 → `WorkspaceEdit` |
| `textDocument/references` | 列出符号引用 |
| `textDocument/hover` | 类型 / 作用域信息 |
| `textDocument/documentSymbol` | 定义列表 |
| `workspace/symbol` | 工作区符号 |
| `textDocument/publishDiagnostics` | 诊断推送（语法/未声明/端口不匹配），L2 实时化 |

- 传输：`pygls`，默认 TCP `port=2087`（`server.start_tcp`）。
- 诊断项 schema：`{range:{start,end}, severity, message, source}`（LSP 标准）。

---

## 5. Document Operation 契约（协同接缝，§9）

> 归属：`svstudio/sync/`。缓冲区以 **operation** 表达（非全量快照），为云端协同预留干净接缝。presence 与内容分离。

```python
OpType = "insert" | "delete" | "replace"

@dataclass
class DocumentOperation:
    file: str
    type: OpType
    start_byte: int          # 0-based
    end_byte: int            # 0-based；纯 insert 时 == start
    text: str = ""           # 新文本（delete 为空）
    version: int = 0         # 每文件单调递增版本向量
    author: str = "local"    # local | user-id
    op_id: str
    ts: float
    to_dict() -> Dict        # 序列化（JSON / WebSocket 帧）
    @classmethod from_dict(d) -> "DocumentOperation"
```
- 序列化格式：UTF-8 JSON；用于本地 loopback 与未来 WebSocket 帧同构。
- 混合权威模型（§4.2）：本地 operation 收敛，云端加排序/持久化/权限。

---

## 6. SyncTransport 接口（协同传输适配层，§9）

> 协同是 IDE 的**又一个 adapter 维度**，与工具适配层同构。

```python
class SyncTransport(ABC):
    send(op: DocumentOperation) -> None                     # 推送本地操作
    subscribe(cb: Callable[[DocumentOperation], None]) -> None  # 接收远程操作（与 presence 解耦）
    close() -> None

# 实现：
#   LocalTransport     —— 进程内 loopback（当前默认，无网络）
#   WebSocketTransport —— 云端协同（未来；消息协议同 DocumentOperation）
```
- **presence 独立通道**：他人光标/选区走独立 EventBus，永不进入 `DocumentOperation`。
- 切换传输 = 换一个 `SyncTransport` 实现；文档模型/扩展/适配层零改动（§4.3 复用）。

---

## 7. StudioApp 应用编排层（总体框架 / Composition Root，§12）

> 归属：`svstudio/app.py`，并在 `svstudio/__init__.py` 顶层导出 `StudioApp`（供 CLI / GUI / 云端 / 第三方工具复用）。**它是唯一的组合根**：把解耦的各子系统（adapters / extensions / sync / webapp）按生命周期串起来，但只依赖上文冻结的 port，不依赖任何引擎内部。

### 7.1 生命周期（每步返回 `self`，可链式）
```python
app = StudioApp(tools_toml: Optional[str] = None)   # 默认 adapters/tools.toml

app.configure(tools_toml=None)   -> self   # 读 tools.toml（缺失不致命）
app.register_adapters()          -> self   # 按 tools.toml 经 REGISTRY 解析 active 工具
app.load_extensions(exts=None)   -> self   # 激活首部扩展 + 调用方提供的扩展
app.init_sync(transport=None)    -> self   # 安装 SyncTransport（默认 LocalTransport）
app.load_project(root)           -> dict   # 委托 webapp.load_project（wrap，非 replace）
app.start_server(host, port, open_browser=False) -> ThreadingHTTPServer
app.run(host, port, root=None, open_browser=False) -> ThreadingHTTPServer  # 一键全链路 + serve_forever
app.shutdown()                   -> None   # 关停 server + sync
```

### 7.2 对外只读接口（供状态展示 / 测试 / 其他工具）
```python
app.active_adapter(kind: ToolKind) -> Optional[ToolAdapter]   # 某工具当前解析到的 adapter
app.adapter_summary()     -> Dict[str, Optional[str]]         # kind -> active adapter name（缺失为 None）
app.extension_commands()  -> Dict[str, Command]               # 已注册命令
app.extension_views()     -> Dict[str, ViewContribution]
app.status()              -> Dict[str, Any]                   # root/adapters/extensions/commands/sync 快照
```

### 7.3 关键不变量（架构护栏）
- **可插拔 / 优雅降级**：`register_adapters` 对未实现的工具种类（如 Simulator/Waveform，Batch 2 待落）静默跳过（返回 `None`），IDE 不崩溃、其余功能正常。
- **插件化无残留**：`load_extensions` 中任一个扩展激活失败被捕获，不影响整体启动。
- **云端就绪**：`init_sync` 默认 `LocalTransport`；未来换 `WebSocketTransport` 仅改此一处，下游零改动。
- **wrap 不 replace**：HTTP 后端仍由 `svstudio.webapp` 的 `Handler`/`load_project`/`run_webapp` 提供，因此直接驱动 `Handler` 的既有测试（test_webapp.py 等）保持全绿。

---

## 8. ports 模块（单一稳定接口面，v0.2.0 新增）

> 归属：`svstudio/ports/`（包）。**这是全部端口的权威导入点（Single Frozen
> Surface）**。IDE / CLI / GUI / 云端网关 / 第三方工具都只从这里 import 接口，绝不
> 依赖具体实现。既有的 `ToolAdapter` 家族、`EditorAdapter`、`Extension`、
> `ExtensionContext`、`SyncTransport`/`DocumentOperation` 在此**重新导出**；`EventBus`
> 在此定义权威副本；`ProjectPort`/`LanguageServicePort`/`RefactoringPort`/
> `CollaborationSessionPort`/`StudioKernel` 在此定义。

```python
# 全部端口从这一个地方导入
from svstudio.ports import (
    ToolAdapter, ToolKind, ToolResult, AdapterRegistry, REGISTRY,
    EditorAdapter, Extension, ExtensionContext,
    DocumentOperation, SyncTransport, EventBus,
    ProjectPort, FileSystemProject,
    LanguageServicePort, TreeSitterLanguageService,
    RefactoringPort, EngineRefactoringAdapter,
    UserPresence, CollaborationSessionPort,
    LocalCollaborationSession, WebSocketCollaborationSession,
    StudioKernel, CapabilityRegistry,
)
```

---

## 9. CollaborationSessionPort（云端协同高层端口，v0.2.0 新增）

> 协同是 IDE 的**又一个 adapter 维度**，但比 `SyncTransport` 高一层的"多人编排"。
> `SyncTransport` 只收发操作字节流；本端口负责进/退房间、presence/awareness、
> 本地操作发布与远端操作收敛、权限。本地默认 `LocalCollaborationSession`（pass-through），
> 云端用 `WebSocketCollaborationSession`（注入 WebSocket `SyncTransport` + 云端 `EventBus`）。
> 两者同构，IDE 本地↔云端切换零改动。文档模型与 presence 严格分离。

```python
@dataclass
class UserPresence:                       # awareness，永不进入 DocumentOperation
    user: str
    color: str = "#888888"
    cursor_file: Optional[str] = None
    cursor_byte: int = 0
    selection_start: int = 0
    selection_end: int = 0
    last_seen: float

class CollaborationSessionPort(ABC):
    join(room: str, user: Optional[str] = None) -> None
    leave() -> None
    publish_local_op(op: DocumentOperation) -> None        # 推送本地编辑
    on_remote_op(cb: Callable[[DocumentOperation], None]) -> None
    update_presence(presence: UserPresence) -> None        # 广播/记录感知
    presence() -> List[UserPresence]
    on_presence(cb: Callable[[List[UserPresence]], None]) -> None
    close() -> None
```

- **收敛策略**：本地先做 hybrid-authority（操作直接生效 + 版本向量）；云端加排序/
  持久化/权限（ROADMAP §4.2）。接口冻结，切换零改动。
- `WebSocketCollaborationSession` 只做"编排"：本地操作经 transport 出、远端操作经
  transport 收、presence 经 `EventBus` 跨端广播；多端收敛与权限留在云端服务侧。

---

## 10. StudioKernel 共用组合根（v0.2.0 新增）

> 归属：`svstudio/kernel.py`。**IDE 与云端网关共用的内核**：只依赖
> `svstudio.ports` 的冻结端口，把 ProjectPort/LanguageServicePort/RefactoringPort/
> AdapterRegistry/ExtensionContext/SyncTransport/CollaborationSessionPort/EventBus
> 组装起来。`StudioApp` 在其上叠加 HTTP/webapp 层；云端网关可直接复用同一内核。

```python
class CapabilityRegistry:                 # 能力登记，供其它工具发现
    register(name: str, impl) -> None
    get(name: str) -> Optional[Any]
    has(name: str) -> bool
    snapshot() -> Dict[str, str]          # name -> impl class name

class StudioKernel:
    def __init__(self, root=None, project=None, language=None, refactoring=None,
                 sync=None, collaboration=None, bus=None, tools_toml=None): ...
    def load_extensions(self, extensions=None) -> "StudioKernel"   # 激活扩展
    def status(self) -> Dict[str, Any]     # root/capabilities/sync/collab/exts
    def shutdown(self) -> None
```

- **优雅降级**：工具/扩展/协同缺失不崩，IDE 照常跑。
- **无 I/O 绑定**：可在进程内、线程、或云端 worker 中等同运行。

---

## 11. 语义索引与诊断（L2，SymbolIndex / collect_diagnostics）

> 归属：`svstudio.index.SymbolIndex`（跨文件语义符号表）与 `svstudio.diagnostics.collect_diagnostics`
> （语法 + 语义诊断）。L2 实时诊断（LSP `publishDiagnostics` / Web `/api/diagnostics`）依赖此层；
> 后端为 tree-sitter（slang 为可选升级）。本接口随 L2 一并纳入冻结面。
>
> 这是 [`ARCHITECTURE-CORE.md`](./ARCHITECTURE-CORE.md) 所定义的 **core = 语义模型** 的对外契约面：`SemanticCore` 门面（`core/services.py`）聚合 `SVEngine` / `SymbolIndex` / `collect_diagnostics`，并作为 `ExtensionContext.core` 注入对象（见该文步骤 1–2）。设计动机见 [`DESIGN-PHILOSOPHY.md`](./DESIGN-PHILOSOPHY.md) 支柱一（语义理解，不是文本处理）。

### 11.1 跨文件符号索引 `SymbolIndex`
```python
SymbolIndex()

add_file(path: str, text: str) -> None          # 增量建索引（文件级缓存）
remove_file(path: str) -> None                  # 删除后剔除符号
build(root: str, exts: tuple = (".sv", ".svh")) -> None   # 全工程扫描
build_async(root, on_done=None)                  # 异步版（不阻塞主线程）
lookup_type(name: str) -> Optional[Symbol]       # 已知 module/类型定义
lookup_package_member(pkg: str, member: str) -> Optional[Symbol]
definitions_in(path: str) -> List[Symbol]        # 单文件定义
all_definitions() -> List[Symbol]                # 全工程定义
package_names() -> List[str]                     # 已知 package 列表
is_known_package(pkg: str) -> bool
```

### 11.2 诊断 `collect_diagnostics`
```python
collect_diagnostics(text: str, index: Optional[SymbolIndex] = None) -> List[Diagnostic]
# Diagnostic = {line, col, end_line, end_col, severity, message}
#  Family 1 语法：tree-sitter ERROR / MISSING 节点
#  Family 2 语义（需 index）：未知 module 实例化、未知 pkg::member；内置类型不误报
SEVERITY_ERROR = 1
SEVERITY_WARNING = 2
```

---

## 12. 独立运行与交付契约（原则 10 · 2026-11-08 新增）

> 架构原则层第 10 条「**多平台独立运行 · 依赖自包含**」的可验证契约。
> 本节条款是**验收判据**而非设计建议；所有交付面（CLI / Web / LSP / desktop / 冻结包）均受约束。
> 变更本节 = 契约变更，须先改文档、再同步实现与契约测试。

### 12.1 四条条款

| 条款 | 契约 | 判定方式 |
|---|---|---|
| **10.1 自足启动** | 核心能力（重构 / LSP / CLI / Web IDE / 波形预览）在 Windows / Linux / macOS 上不依赖系统级 Python 包或系统级 EDA 工具即可启动 | 冻结包 `--version` / `--doctor` / Web 返回 200；portable 目录自检 |
| **10.2 依赖归位** | 构建、自测、验收所需资源全部位于开发目录 `svstudio/`（冻结后 `sys._MEIPASS/svstudio/`）；可选外部工具唯一落点为 `svstudio/tools/<platform>/` | `dependency_manifest()` 每项 `inside_dev_root=True`；代码中禁止硬编码开发机绝对路径 |
| **10.3 可选工具降级** | 外部 EDA 工具经 `AdapterRegistry` 真实探测；缺失时明确 `SKIP` / `runnable=False`，核心能力不受影响 | 契约测试 + selftest 三态报告 |
| **10.4 每次交付四证** | 每次交付同时给出：①可独立运行的软件 ②测试用例通过 ③SV 用例波形 ④仿真 log。缺一不算交付 | `scripts/verify_delivery.py` EXIT 0/1 + JSON 报告 |

> 与许可证铁律的关系：10.2 约束的是**开发 / 验收依赖归位**，不推翻「GPL/LGPL 二进制不随发行版分发」；
> 发行版只自包含 Python 运行时与宽松许可资源，可选 EDA 工具在运行时经 adapter 探测。

### 12.2 依赖解析 API（`svstudio/resources.py`，纯函数）

```python
def dev_root() -> str                                   # _MEIPASS 优先，否则包父目录
def platform_key() -> str                               # "win" | "linux" | "darwin"
def tools_dir(platform: Optional[str] = None) -> str    # <dev_root>/svstudio/tools/<key>
def dependency_manifest() -> dict
```

`dependency_manifest()` 返回：

```json
{
  "dev_root": "...", "platform": "win", "tools_dir": "...",
  "items": [
    {"name": "web", "path": "...", "inside_dev_root": true,
     "present": true, "kind": "bundled", "required": true}
  ]
}
```

- `inside_dev_root` 用 `os.path.commonpath` 判定，拒绝「恰好落在开发机上」的假自包含。
- `kind` ∈ `bundled`（必须随包）| `optional-tool`（缺失可降级）；`required=false` 的缺失项不得导致闸门 FAIL。
- 平台 key 统一 `win` / `linux` / `darwin`；历史 `windows/` 为 legacy 别名，不做破坏性删除。

### 12.3 波形渲染契约（`svstudio/waveform.py`，仅标准库）

```python
@dataclass
class Signal:
    name: str; width: int; code: str
    changes: List[Tuple[int, str]]          # (time, value)，时间升序、去重

@dataclass
class VcdTrace:
    timescale: str; signals: List[Signal]; end_time: int

def parse_vcd(text: str) -> VcdTrace
def render_svg(trace: VcdTrace, title: str = "") -> str
def render_html(trace: VcdTrace, title: str = "") -> str
def render_file(vcd_path: str, out_html: str) -> str
```

- 必须支持 `$var` 标量与矢量、`$scope`/`$upscope`、`#<time>`、`0/1/x/z` 与 `b<bits> <code>`；未知态不得被静默改成 0。
- 生成的 HTML **不得含** `http://`、`https://`、`<script src=`、`@import`、`url(http` —— 否则视为破坏 10.1「零外部依赖」。
  - **允许内联脚本**：`<script>`（无 `src`）、内联 `<style>`、内联 JSON 数据（如 `data-trace`）均合规；交互能力（缩放/平移/游标/信号树）必须全部内联实现，不得引用任何外部资源、CDN 或外部字体。
  - `render_html()` 返回**自包含交互页面**；`render_svg()` 保持纯静态 SVG（无脚本），供契约测试与独立复用。
- 渲染器不得 import 任何 IDE 主干模块，保证可独立复用（架构五底线之「可被复用」）。

### 12.3.1 波形交互契约（`render_html` 产物）

| 能力 | 约定 |
|---|---|
| 数据源 | 结构化 VCD 数据以 JSON 内联于 `<script id="wave-data" type="application/json">`；键：`timescale`, `end_time`, `signals[{name,width,changes:[[t,value],...]}]` |
| 时间窗 | 状态 `[t0, t1]` ⊂ `[0, end_time]`，最小跨度 1；滚轮以光标为锚缩放，拖拽/Shift+滚轮平移，越界钳制 |
| 游标 | 点击置主游标 A，Shift+点击置参考游标 B；面板显示 `tA` / `tB` / `Δt = abs(tA - tB)`；数值随缩放不变（时间为绝对量） |
| 重绘 | 仅绘制落在可见时间窗内的跳变段（viewport 裁剪），刻度按 1/2/5×10^n 自适应 |
| 信号树 | 名称过滤、折叠/展开、悬停读取游标时刻值；未知态 `x/z` 不得被静默改成 0 |
| 可测性 | 交互函数须暴露为 `window.__wave`（`setWindow/fit/zoomAt/valueAt/…`）供 CDP 验收脚本调用；页面不含任何外链 |

### 12.4 交付报告 schema（`scripts/verify_delivery.py`）

```json
{
  "generated_at": "...", "platform": "win", "out_dir": "...",
  "checks": {
    "standalone": {"status": "PASS|FAIL|SKIP", "path": "...", "sha256": "...", "reason": ""},
    "tests":      {"status": "...", "path": "...", "sha256": "...", "reason": ""},
    "selftest":   {"status": "...", "path": "...", "sha256": "...", "reason": ""},
    "waveform":   {"status": "...", "path": "...", "sha256": "...", "reason": ""},
    "log":        {"status": "...", "path": "...", "sha256": "...", "reason": ""}
  },
  "all_pass": true
}
```

- `path` 为相对 `out_dir` 的路径；`sha256` 为空表示该项无文件产物；FAIL / SKIP 时 `reason` 必填。
- `evaluate(report) -> (bool, List[str])` 为纯函数；**waveform 与 log 在本机不得 SKIP**（完整 Verilator root 可用，必须真产出）。
- 闸门工作目录固定在 `<out_dir>/work/`，不得使用系统 Temp；pytest 的 `TMP`/`TEMP` 与 `--basetemp` 必须分离。

---

### 12.5 窗格独立窗口契约（`svstudio/pane_bus.py` + `desktop.StudioApi`，2026-11-15 新增）

**用户可见语义**：任何 `[data-pane]` 拖出/弹出后，必须运行在**真正独立于主窗口的 OS/浏览器窗口**中；禁止用主页面 DOM 浮层冒充。关闭或点击「嵌回主窗口」后回到原 DOM 位置。

#### 12.5.1 两条打开路径（唯一 mode = `"window"`）

| 环境 | 路径 | 说明 |
|------|------|------|
| 原生桌面（pywebview / WebView2） | `window.pywebview.api.open_pane_window(pane, url, title, w, h)` → `webview.create_window()` | WebView2 后端把 `window.open` 劫持为**同一窗口内导航**，前端无法自建独立窗口；js_api 工作线程（非 MainThread）调用 `create_window` 会立即创建，WinForms 后端自动 `Invoke` 到 UI 线程 |
| 浏览器 / CDP 验收 | `window.open("popout.html?pane=<id>&token=<token>")` | 产生独立 browser target；`--disable-popup-blocking` 用于无头验收 |

**不变量**：两条路径都失败时**回滚到已嵌入状态并明确提示**，绝不静默降级为页内浮层。`StudioApi.open_pane_window` 只接受 `http://127.0.0.1:` / `http://localhost:` 同源 URL。

#### 12.5.2 传输：同源 HTTP 消息总线

原生窗口**没有 `window.opener`**，`postMessage` / `localStorage` 事件不可作为唯一通道（private mode 下 profile 还可能隔离）。两个窗口都是同一个 `ThreadingHTTPServer` 的同源客户端，故以纯内存 `pane_bus` 为准；浏览器路径额外保留 `postMessage` 快速通道。

| 方法 | 端点 | 载荷 / 返回 |
|------|------|-------------|
| POST | `/api/pane/snapshot` | `{pane, token, data}` → `{ok, version}` |
| GET | `/api/pane/snapshot?pane=&token=` | `{ok, data, version}` / 404 未就绪 |
| POST | `/api/pane/event` | `{type, pane, token}` → `{ok, seq}` |
| GET | `/api/pane/events?since=&pane=&token=` | `{ok, events[], seq}` |

事件白名单：`svstudio:pane-ready`（子窗启动）、`svstudio:snapshot`（主窗推送/更新）、`svstudio:dock`（子窗请求嵌回）、`svstudio:close`（主窗要求子窗关闭）、`svstudio:closed`（子窗已消失）。`pane` / `token` 仅允许 `[A-Za-z0-9_-]{1,64}`；事件环形缓冲上限 256，快照 TTL 1800s。四条路由均无 project/root guard：未打开工程时也必须可用。

#### 12.5.3 快照 schema 与生命周期

`snapshot(rec)` → `{id, title, kind, html, src, path, text}`：`kind=waveform` 传同源 iframe `src`；`kind=log` 传纯文本；其余传 `innerHTML`。子窗 `popout.html` 按 `pane+token` 拉取并渲染。

1. `pop()`：生成 token → 同步提交 `mode="window"` + `.pane-offsite` + 占位卡 → POST 快照 → 异步开真窗口；
2. 子窗：POST `svstudio:pane-ready` → 轮询 `GET /api/pane/snapshot` 直到成功；
3. `dock()`：关原生窗口（`close_pane_window`）/ 关浏览器 child → POST `svstudio:close` → 移除 `.pane-offsite` 与占位卡（**原 DOM 节点从未移动**）→ 派发 `resize` 让 app.js 重排 Monaco / 重绘图；
4. 会话重启不自动恢复独立窗口（`clearPersistedOnBoot`），避免启动时弹窗 surprises。

#### 12.5.4 验收要求

- `Dock.mode(id) === "window"`；`Dock.lastWindow().url` 含 `popout.html?pane=<id>&token=`；
- `/json/list` 中存在独立 `popout.html` target（真实浏览器证据）；
- DOM / CSS 中 `.float-window`、`.float-head` 为零；
- 回嵌后节点仍在原父容器、`pane-offsite` 与占位卡均消失；
- `popout.html` 与波形页一样零外链（无 `http://`、`@import`、`url(http`；仅允许同源本地 `i18n.js`，外部 script src 禁止）。

## 13. 批量回归 / MCP / 覆盖率工具契约（2026-12-26 新增）

### 13.1 CLI 批量回归 `SystemVerilogStudio regress`

```
SystemVerilogStudio regress --root <project> [--list regress.list]
    [--jobs N] [--timeout SEC] [--gate 0..1] [--simulator ID]
    [--files FILE ...] [--report OUT.html] [--json]
```

- 默认值来自 `.svproject.json` 的 `regress` / `filelist` / `simulator` / `sim_params`；
  未指定时回退 `regress.list`、`jobs=1`。
- 用例格式：`<top_module>  <tb.sv>` 或仅 `<tb.sv>`；逐用例编译/仿真，并发由 `jobs` 控制。
- HTML 报告写入 `--report` 或 `<root>/regress_report.html`（自包含、离线，见 §12 / `regress_report.py`）。
- 退出码：`0` 全部通过且满足 gate；`1` 有失败用例或 gate 未通过；`2` 参数错误 / 根目录或列表缺失。
- `--json` 输出：`{total, passed, failed, gate, gate_pass, results[], list, report, simulator}`。

### 13.2 MCP stdio server（`scripts/svstudio_mcp_server.py`）

- 传输：MCP stdio（每行一个 JSON-RPC 2.0 消息）；支持 `initialize`、
  `notifications/initialized`、`ping`、`tools/list`、`tools/call`、`resources/list`、`prompts/list`。
- 返回：`tools/call` → `result.content[0].text` 为 JSON 字符串，`isError` 表示执行异常；
  未知 tool/method 返回 JSON-RPC error。
- 工具名（稳定契约）：`svstudio_capabilities`、`svstudio_project_analysis`、
  `svstudio_list_sources`、`svstudio_search`、`svstudio_discover_tests`、
  `svstudio_compile`、`svstudio_simulate`、`svstudio_run_regression`、
  `svstudio_coverage`、`svstudio_release_selftest`。
- 关键参数：`root`（必填，除 capabilities/coverage/释放自测）；`svstudio_run_regression`
  支持 `list` 或 `lists[]` 聚合、`jobs`、`timeout`、`gate`、`report`；`svstudio_simulate`
  支持 `uvm_test`、`trace`、`timeout`，并持久化仿真 log（`log_file`）。
- 仅标准库实现；项目 `.mcp.json` 以 `python scripts/svstudio_mcp_server.py` 注册。

### 13.3 覆盖率脚本（`scripts/coverage_report.py`）

```
python scripts/coverage_report.py [--pytest-args "tests/unit"]
    [--include-cloud] [--min PCT] [--html|--no-html] [--out DIR]
    [--json] [--run-timeout SEC]
```

- 依赖 `pytest-cov`（`pyproject.toml` `[project.optional-dependencies].test` 包含
  `pytest-cov>=4.0` / `coverage>=7.0`）；未安装时退出码 `2` 并提示安装命令。
- 默认选择与 CI 相同（忽略 `tests/unit/test_cloud_*.py`、`-k "not studio_main"`，
  `--timeout=120`，项目本地 `.pytest-tmp`）。
- 输出目录默认 `deliverables/coverage/latest/`：`summary.json`、`coverage.json`、
  `html/index.html`（`--no-html` 除外）、`pytest-coverage.log`。
- `summary.json` 字段：`ok, returncode, percent_covered, covered_lines, num_statements,
  missing_lines, num_branches, covered_branches, files_lowest[], files_total,
  html, out_dir, min_required, min_passed`。
- 退出码：pytest 失败返回其退出码；`--min` 未达标返回 `1`；全部通过且达标返回 `0`。

## 14. Verilator HDL 级暂停 / 反向调试 API 契约（fork v5.054 · patch 0002）

> 归属：Verilator fork `svstudio/thirdparty/verilator`（基线 `v5.054`，patch `0001` 版本品牌 +
> `0002-hdl-pause-and-reverse-debug-api.patch`：`include/verilated_pause.{h,cpp}`、
> `src/V3EmitCMain.cpp` / `V3EmitMk.cpp` / `V3Global.cpp` / `include/verilated.mk.in`）+
> SVStudio 侧 `svstudio/pause_api.py`、`svstudio/debug.py`、`svstudio/adapters/sim_verilator.py`、
> `svstudio/extensions/livepause/`、`svstudio/web/{app.js,index.html,theme.css}`、`svstudio/waveform.py`。
> 跨进程语义冻结：TCP 行协议 + 环境变量，版本号 **`protocol=2`**（greeting `SVSTUDIO_PAUSE 2`）。

### 14.1 HDL 语义（暂停点与反向快照）

- 生成主循环在每个 `topp->eval()` 之后调用 `VerilatedPause::checkpoint(contextp.get())`：
  即每个**已稳定（settled）的 HDL time-slot 边界**。暂停期间信号值一致，可经 VPI 读取。
- 反向执行（`SVSTUDIO_PAUSE_REVERSE=1`）采用 **fork() 快照树**而非序列化：
  每个前进命令（`RESUME/STEP/RUNTO/STEPTIME`）在冻结父进程 `fork()` 子进程继续跑模型，父进程停在
  `waitpid()`；`BACK/REWIND` 让当前进程写目标文件后以退出码 `99` 退出，祖先沿链级联退出，
  直到找到 `time <= target` 的最近冻结快照恢复为活动进程；若 `target > now`，再 `fork()` 子进程精确重放。
  这保留了完整 C++ 状态（`--timing` 协程、VPI、队列、堆），不依赖上游 `--savable`（v5.054 禁止与 `--timing` 同用）。
- 限制：`fork()` 仅 POSIX/Linux/macOS/Cygwin 可用；`INFO reverse=1` 为真实能力位，否则反向命令返回
  `ERR reverse_unavailable`，UI 自动降级为离线 VCD/UVM 调试。
- 信号读（`GET` / `VARS` / 信号断点）需要模型以 `--vpi --public-flat-rw` 编译（v5.054 的 `--vpi`
  需要 `vlog_startup_routines` 符号，patch 在 `verilated_pause.cpp` 为空 `--binary` 模型提供空表）。

### 14.2 启用与控制通道（环境变量）

| 变量 | 含义 |
|---|---|
| `SVSTUDIO_PAUSE_PORT` | 监听端口；`0` = 自动选空闲端口；**未设或为空 → 暂停服务不启用**（零开销） |
| `SVSTUDIO_PAUSE_PORTFILE` | 服务启用后把实际端口写入该文件（仅一行十进制端口号 + `\n`）；断点与 rewind 状态文件也落在其同目录 |
| `SVSTUDIO_PAUSE_START_PAUSED` | `1` = 进入首个 checkpoint 即暂停（time 0） |
| `SVSTUDIO_PAUSE_REVERSE` | `1` = 启用 fork 快照树反向执行（仅 POSIX/Cygwin） |

- 绑定 `127.0.0.1`；连接后先发一行 greeting：`SVSTUDIO_PAUSE 2`。
- 同一时刻只服务一个控制连接；新连接替换旧连接；旧连接断开时若处于暂停态则隐式恢复运行。
- 请求/应答均为单行 ASCII（`\n` 结尾）；`OK <key=value ...>` 或 `OK <JSON>`，错误 `ERR <code> <detail>`。
  `STEP/RUNTO/STEPTIME/BACK/REWIND` 立即回执，实际停靠需 `STATUS` 确认（客户端 `wait_paused`）；
  反向命令的回执由恢复后的祖先进程发出（`OK rewinding to=<t> ...`）。

| 命令 | 应答（成功 `OK ...`） | 说明 |
|---|---|---|
| `PING` | `OK pong` | 存活探测 |
| `INFO` | `OK state=... time=... step=... stop=... timeunit=<n> timeprecision=<n> vpi=<0|1> reverse=<0|1> bp=<n> snapshots=<n> port=<n> pid=<n> protocol=2` | 能力位与单位 |
| `STATUS` | `OK state=<paused|running> time=<n> step=<n> stop=<n|-1> [bp=<id>@<time>]` | `n` 为仿真 tick；命中断点时追加 `bp` |
| `PAUSE` | `OK state=paused ...` | 请求冻结 |
| `RESUME` / `CONTINUE` | `OK state=running ...` | 放开运行直到下次请求/断点/结束 |
| `STEP n` | `OK ... step=n` | 前进 `n` 个 checkpoint 后暂停 |
| `RUNTO t` / `STEPTIME t` | `OK ... stop=t` | 运行到绝对 tick `t` / 相对推进 `t` |
| `BACK n` / `PREV n` / `STEPBACK n` | `OK rewinding to=<t> state=paused time=<t> ...` | 倒退 `n` 个已记录快照边界（默认 1） |
| `REWIND t` / `RUNBACK t` / `GOTO t` | `OK rewinding to=<t> ...` | 回到绝对 tick `t`（`t < now`；超时/不可达报 ERR） |
| `TREE` | `OK {"scopes":[{"name","parent","defname","type","vars"}, ...]}` | SV 层次 / 作用域进程树（Verilator 编译为 C++，VPI 无独立 runtime process 对象；层次树即其进程视图） |
| `STACK [focus]` | `OK {"time","checkpoints","depth","bp","chain":[{"scope","defname","type","vars"}, ...]}` | 实例/调用链、快照深度与最近命中断点 |
| `VARS <scope>` | `OK {"scope","vars":[{"name","width","format","bits","value"}, ...]}` | 当前冻结时刻该作用域变量值（最多 160 项） |
| `BP SET time <t>` | `OK {"breakpoints":[...]}` | 时间断点（tick 绝对值） |
| `BP SET <sig> eq <bits>` / `ne <bits>` / `changed` | `OK {"breakpoints":[...]}` | 信号值/变化断点 |
| `BP LIST` / `BP DEL <id>` / `BP CLEAR` | `OK {"breakpoints":[...]}` | 断点管理；持久化在 portfile 同目录 `svstudio_pause_<port>.bps` |
| `GET <sig>` | `OK name=<resolved> width=<n> format=bin value=<0/1/x/z...>` 或 `format=str value=<url-encoded>` | VPI 读信号；顶层名或 `TOP.<sig>` 均可，`name=` 回填真实名 |
| `QUIT` / `CLOSE` / `EXIT` | `OK bye` | 断开控制连接；若暂停中则隐式恢复 |
| `STOP` / `SHUTDOWN` | `OK stopped=1` | 关闭服务并终止暂停；模型继续跑完 |

- `GET` 的 `bin` 值为 MSB-first 位串；`str` 值经 `%XX` 编码。

### 14.3 Python 客户端（`svstudio/pause_api.py`，仅标准库）

```python
pause_env(base=None, extra=None) -> Dict[str, str]
# Windows: prepend a runtime Cygwin shim root (svstudio/.runtime/cygroot/bin) when
# the host Cygwin DLL's global NT object collides across integrity levels.
class PauseClient(port, host="127.0.0.1", timeout=10.0):
    raw_command(line) -> str; command(line) -> dict; json_command(line) -> Any
    ping(); info(refresh=False); status(); pause(); resume()
    step(cycles=1); run_to(ticks); step_time(ticks)
    back(steps=1); rewind(ticks)
    tree(); vars(scope); stack(focus="")
    bp_list(); bp_set_time(ticks); bp_set_signal(name, value=None, op=None)
    bp_del(bp_id); bp_clear()
    ticks(value, unit="ns") -> int
    signal(name) -> dict; signal_value(name) -> Any
    wait_paused(timeout=30.0, poll=0.02) -> dict
    advance(timeout=30.0, cycles=|ticks=|step_ticks=) -> dict
class LiveSimulation(command, cwd=None, env=None, start_paused=True,
                     timeout=30.0, extra_env=None, stdout=None, reverse=False):
    start(); connect(timeout) -> PauseClient; poll(); log_tail(limit)
    terminate(wait=5.0); cleanup(); wait(timeout=None) -> int
launch(command, ..., reverse=False) -> LiveSimulation
```

- `LiveSimulation` 在 `cwd` 下建 `.svstudio_pause_XXXX/`（`port` + `sim.log`），以 `SVSTUDIO_PAUSE_PORT=0` +
  `PORTFILE` 启动子进程，轮询 portfile 后连接；`reverse=True` 设置 `SVSTUDIO_PAUSE_REVERSE=1`。
- 异常族：`PauseApiError`、`PauseSessionClosed`。

### 14.4 适配器扩展点（`SimulatorAdapter` 子集）

- `debug.debug_compile_opts()` 设 `pause_api=True`；`_pause_flags()` 追加 `--vpi --public-flat-rw`
  （与用户 extra args 去重）。
- `VerilatorSimulatorAdapter.launch_live(artifact, opts=None)`：复用 `_sim_command` / `pause_env(_verilator_env(...))`；
  `opts["reverse"]` 默认 True，`start_paused`、`pause_timeout` 同前。产物不存在 → `FileNotFoundError`。
- 不支持暂停服务的旧构建/其他仿真器：环境变量被忽略、模型不会停（`connect` 超时），由调用方降级。

### 14.5 扩展路由（`extensions/livepause`，id=`svstudio.livepause`）

均由 webapp `_dispatch` 经扩展路由表分发；请求/响应均为 JSON，失败返回 `{"ok": false, "error": ...}`。

| 方法 | 路径 | 请求 | 响应要点 |
|---|---|---|---|
| POST | `/api/pause/start` | `{"artifact"\|"command", "args", "cwd", "env", "start_paused", "reverse": true, "timeout": 30}` | `{ok, session, info, status}` |
| POST | `/api/pause/control` | `{"cmd": "status\|pause\|resume\|step\|run_to\|step_time\|back\|rewind", "cycles", "ticks", "time", "unit", "wait", "timeout"}` | `{ok, state, time, step, stop, bp?, rewinding?}` |
| POST | `/api/pause/signal` | `{"signal": "pause_tb.counter"}` | `{ok, name, width, format, bits, value}` |
| POST | `/api/pause/inspect` | `{"what": "tree\|stack\|vars", "scope", "focus"}` | `{ok, scopes\|chain\|vars, ...}` |
| POST | `/api/pause/breakpoints` | `{"op": "set_time\|set_signal\|list\|del\|clear", "ticks"\|"time"\|"unit"\|"signal"\|"value"\|"bp_op"\|"id"}` | `{ok, breakpoints}` |
| POST | `/api/pause/status` | `{}` | `{ok, session, status?}`；退出时 `ended: true, rc, log` |
| POST | `/api/pause/stop` | `{}` | `{ok, stopped, rc, log}` |
| 命令 | `svstudio.livepause.status` | — | 同 `/api/pause/status` |

- 单会话（扩展实例持有一个 `LiveSimulation`）；`start` 先停止旧会话；`deactivate` 终止清理。

### 14.6 前端与波形时刻同步契约

- **底部按钮按需出现**：`#statusbar .sb-quick`（`#sbCompile/#sbSimulate/#sbWaveform` 及 live 反向/单步/继续/断点按钮）
  默认带 `.hidden`，仅 `setDebugControls(true)`（进入 Verilog 调试后）显示；`.dbg-live-only` 仅实时会话活跃时显示。
- **实时波形竖线**：`syncWaveformCursor(time, {live:true})` 向 `#waveformFrame` 发送
  `{type:"svstudio:cursor", time, live:true, follow:true}`；`waveform.py` 渲染金色 `NOW <t>` 竖线（`.cur-live`）
  并自动跟随视窗；反向 `BACK/REWIND` 时该竖线按返回时刻回退。波形点选 A 光标发送
  `svstudio:cursor-moved` → `State.waveCursor`，供 `Rewind` 按钮回退到指定波形时刻。
- `startDebug()` 先跑 `/api/debug/start`（VCD/UVM 离线基线 + `artifact`），再以该产物 `/api/pause/start`
  附着实时会话；若实时不可用，保持离线 GUI 调试，界面不报错崩溃。

### 14.7 验收证据（真机）

- `python svstudio/selftest/run_pause_api.py`：真实 fork `verilator_bin` 编译 `pause_tb.sv`
  （`pause_api=True, trace=True, timing=True`），断言 protocol 2、VPI、反向、断点、波形；结果写 `pause_api_result.json`。
- 单测：`tests/unit/test_pause_api.py`（协议 2 假服务/假模型 + 真机端到端 `-k real_fork`）。
- fork 自身管理：`python scripts/verilator_fork.py status | sync --ref <tag> | continue | export-patches`（详见 `svstudio/thirdparty/verilator/README.svstudio.md`）。

---

## 附录 A. 依赖方向与并行工作包（§3.4）

```
ide (pywebview/前端)  ──▶  extensions  ──▶  core (Facade)  ──▶  engine/analysis/graph/recommend
        │                    │
        └── adapters ◀───────┘   (adapters 实现 core 定义的 port，不反向依赖 ide)
                 │
        SyncTransport (协同，另一维度 adapter)
```
- **单向依赖**：`ide → extensions → core → engines`；`adapters`/`sync` 实现 core 的 port，不反向依赖 ide。
- **消费方/提供方配对**（按契约并行）：
  - WP-A `core` 门面 + 数据结构（已就绪，v0.1.0）
  - WP-B `adapters` 骨架（Editor 已落，Sim/Wave/Lint/Format 接口已定义，L3 实现）
  - WP-C `extensions/refactor` 首部扩展（Stub 上下文已可测试）
  - WP-D `sync` 接缝（Local 已落，WebSocket 留云端重启）
- **契约测试**：每个接口族提供 schema/契约测试，双方实现通过契约测试方为集成成功（CI 闸门）。

## 附录 B. 现状映射（v0.1.0 已落地）
- Core：`SVEngine` + `RefactoringCore` Facade 已实现；`rename`/`extract_variable`/`list_definitions`/`analyze_project`/`build_graph`/`recommend` 可用。
- Adapters：`EditorAdapter(normal/vim)` 已落；Sim/Wave/Lint/Format **接口已定义，L3 实现**。
- Extensions：`extensions/refactor` 首部扩展 + `StubExtensionContext` 已落（验证插件化）。
- Sync：`DocumentOperation` + `LocalTransport` 已落；`WebSocketTransport` 留云端重启。
- **Orchestration**：`StudioApp` 组合根已落（§7）；CLI `web`/`gui` 已改经 `StudioApp` 编排，`desktop.launch` 收窄为纯窗口外壳。
- REST/LSP：端点与 method 已存在，按 §4 冻结。
