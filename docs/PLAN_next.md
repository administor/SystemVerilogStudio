# SV Studio — 实施计划（Plan 模式 · 下一批次）

> 🗄 **ARCHIVED（2026-11-08）**：本计划的 Batch 1（Vim 真可用）与 Batch 2（SimulatorAdapter + Run 菜单）
> 均已执行完毕，文末「待你确认」不再有效。保留作历史记录，不要按本文件重新开工。
> 当前目标见 `docs/GOALS-REVIEW-2026-11-08.md`、`docs/PRD-standalone-delivery.md` 与 `CHANGELOG.md`。

> 范围 = ROADMAP.md 建议的「第一刀」：
> - **Batch 1**：收尾 L1 缺陷 — Vim 模式真可用（修空头支票）
> - **Batch 2**：Phase B 起步 — SimulatorAdapter + Run 菜单（编译/仿真 + Debug Console）
>
> 后续 Batch（按计划文档分阶段，不在本批次）：Lint / Git-diff / 设置持久化 / 语义精度 / AI Chat / Regress / CI。
> 本计划未经你确认前**不执行任何代码改动**。

---

## Batch 1 — Vim 模式真可用（缺陷修复）

### 契约（INTERFACES.md §2.2 / §6，补一条）
- `EditorAdapter.is_available()` **必须真实探测** vendor 资源/二进制是否存在，禁止恒真。
- `EditorAdapter.activate(editor, status_node)` / `deactivate()` 已定义；vim 实现用 `initVimMode` / `dispose`。

### 改动文件
| 文件 | 改动 |
|---|---|
| `svstudio/adapters/editor.py` | `VimEditorAdapter.is_available()` 改为探测 `web/vendor/monaco-vim/monaco-vim.js` 是否随包发布（文件存在性），不再 `return True` |
| `svstudio/web/vendor/monaco-vim/`（新增） | 从 npm `monaco-vim`(MIT) 取 `monaco-vim.js`（含 keypress 处理），离线 vendored；`pyproject.toml` package-data 纳入 |
| `svstudio/web/app.js` | 实现 `toggleVim()`：动态加载 monaco-vim → `initVimMode(_ed, statusNode)` / `dispose()`；状态存 `State.vim`；关闭时回 normal |
| `svstudio/web/index.html` | View（或 Edit）菜单加「Vim 模式」开关项；状态栏显示 `-- INSERT` / `-- NORMAL` |
| `svstudio/web/styles.css` | Vim 状态条样式 |

### 步骤
1. 确定 monaco-vim 获取方式（npm 下载 / 离线拷贝），vendor 到 `web/vendor/monaco-vim/`。
2. 修 `is_available()` 真实探测。
3. 实现 `toggleVim()` + 菜单接线 + 状态栏。
4. 更新 `pyproject.toml` package-data；wheel/exe 打包验证资源 200。

### 验收
- `is_available()` 与前端加载一致（vendor 缺失时两端都 false，不空头）。
- 开/关 Vim 模式冒烟通过；编辑仍可用；打包后 monaco-vim 资源可访问。
- adapter `is_available` 探测逻辑有 pytest；前端冒烟覆盖开/关。

---

## Batch 2 — SimulatorAdapter + Run 菜单（Phase B 起步）

### 契约（先冻结到 INTERFACES.md §2.2 / §6.1 / §4.1）
```
SimulatorAdapter.compile(files: List[str], opts: Dict) -> ToolResult   # 产物路径/诊断
SimulatorAdapter.simulate(artifact: str, opts: Dict) -> ToolResult     # 可能产 VCD/FST，data["waveform"]
WaveformAdapter.open(path: str) -> str                                 # 返回可预览 URL / 启动查看器
POST /api/compile   {files, simulator, opts} -> {ok, artifacts, diagnostics:[{file,line,msg}]}
POST /api/simulate  {artifact, simulator, opts} -> {ok, waveform, log}
```
- 铁律：GPL/LGPL 工具（iverilog GPL-2.0 / Verilator LGPL-3.0）**仅独立子进程调用**，IDE 不分发二进制。

### 改动文件
| 文件 | 改动 |
|---|---|
| `svstudio/adapters/sim_iverilog.py`（新增） | `iverilog` 编译（`iverilog -o out.vvp ...`）+ `vvp out.vvp` 仿真；解析 stderr 为 `ToolResult.diagnostics` |
| `svstudio/adapters/sim_verilator.py`（新增） | `verilator --binary` 编译 + 运行；同上解析诊断 |
| `svstudio/adapters/wave_gtkwave.py`（新增，可选） | `WaveformAdapter.open` 启动 GTKWave/Surfer 或返回预览 URL |
| `svstudio/adapters/__init__.py` + `tools.toml` | 注册 `simulator.active = iverilog\|verilator` + 工具路径配置读取 |
| `svstudio/webapp.py` | 新增 `POST /api/compile`、`POST /api/simulate`（经 `AdapterRegistry` 取 active；`is_available` 探测二进制） |
| `svstudio/web/{app.js,index.html}` | Run 菜单「编译」「仿真」接端点；Debug Console 渲染结构化日志（编译错误可点击跳转 文件:行）；波形产物按钮接 `WaveformAdapter` |

### 步骤
1. 冻结契约到 INTERFACES.md。
2. 实现 iverilog + verilator adapter（子进程 + 诊断解析）。
3. webapp 加 `/api/compile`、`/api/simulate`。
4. 前端 Run 菜单 + Debug Console 接线。
5. 测试 + 全量回归 + 打包验证。

### 验收
- iverilog / Verilator 任一可跑通 编译 + 仿真；Debug Console 显示日志；编译错误可跳转 文件:行。
- 工具缺失时菜单/端点**优雅降级**（提示安装），不崩溃。
- `pytest` + `node --check` 全绿；新增 adapter 测试（用 mock/fake，CI 不依赖外部工具）。

---

## 风险 / 依赖
- **monaco-vim** 需获取（网络下载或 MIT 离线拷贝）。
- **iverilog / Verilator** 可能未安装 → 实现必须 `is_available` 探测 + 优雅降级；测试用 fake/mock 保证 CI 不依赖外部工具。
- 子进程调用严格走独立进程（许可证合规铁律）。

## 架构护栏（用户总纲 · 贯穿每一批）

用户明确：组件须 **高内聚低耦合 / 架构持续演进 / 功能可插拔 / 可被别的工具复用 / 云端协同就绪**。本批次（及后续所有批次）显式对齐：

- **高内聚低耦合**：Vim 修复只改 `editor.py` 探测 + `app.js` 接线，不污染 `core`/`webapp` 主干；Simulator 全部经 `AdapterRegistry` 取 active adapter，webapp **不硬写子进程调用**。
- **持续演进**：iverilog / verilator / wave 各自独立 adapter 文件 + `tools.toml` 一行，不改 IDE 主干（Strategy+Factory 自注册）。
- **可插拔**：active 由 `tools.toml` 切换（iverilog ↔ verilator）；未来 AI Chat / Lint 同样走 adapter/extension，**不得硬编码进主干**。
- **可被别的工具复用**：adapter 为独立 Python 类；extension 仅依赖 `ExtensionContext` 契约（可用 `StubExtensionContext` 脱离 IDE 单测），不绑定本 IDE 私有 API。
- **云端协同就绪**：协同走 `sync.SyncTransport` 抽象层；本批次不涉及网络传输，但新增能力 **不得假设单机/单进程**，预留传输替换点。

## 待你确认
1. 本批次范围 = **Batch 1 + Batch 2**？还是先只做 **Batch 1（Vim）**？
2. Simulator 优先 **iverilog** 还是 **verilator**（两者都实现，active 可切换，仅确认起步顺序）？
3. 是否现在就把上述契约写进 `docs/INTERFACES.md`（计划阶段先冻结，执行阶段再实现）？
