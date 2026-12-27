# SystemVerilogStudio — 可扩展的 SystemVerilog 重构 IDE

一个面向**百万行级** SystemVerilog 项目的重构工具包，覆盖**编辑器内重构**、**复杂度度量**、
**重构前后类图**与**智能化重构推荐**，并可在 VSCode / JetBrains（LSP4IJ）/ 独立运行三种形态下使用。

> 产品名与可执行文件均为 **SystemVerilogStudio**；Python 包名/import 名仍为 `svstudio`（内部身份，保持不变）。

> ⚖️ **许可**：免费非商业用途，严禁商用营利，除非获得许可（Email: 1470240938@qq.com）。详见 [LICENSE](LICENSE)。
> 🤖 **AI 开发 · 开发未完成**：本项目由 AI 辅助开发，目前仍在开发中（未完成），版权归 Simon 所有。详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 能力一览

**核心重构（解析树节点级 token 替换，正确性优先）**
- **跨文件类型重命名**（module / interface / package / class）——自动更新所有实例化与类型引用
- **文件内作用域重命名**（信号 / 端口 / 变量 / 参数 / 函数 / 任务）——锁定声明作用域，绝不误伤其它模块
- **表达式提取**（将选中子表达式抽取为新 `logic` 信号 + `assign`）
- **模块级 / 端口级提取**（把选中逻辑提成独立 module 并自动推断端口；把内部信号提升为模块端口）
- **重构历史记录（SQLite）** 与 **一键回滚（undo）**

**工程度量与智能（本次新增）**
- **代码复杂度度量**：圈复杂度（McCabe Cyclomatic Complexity）、NLOC、嵌套深度、端口/参数数量，并按阈值分级（critical / high / medium / low）
- **重构前后类图（class graph）**：自动构建 module/interface/package/class 的设计图（实例化 / extends / import 关系），并支持"重构前快照 → 重构后对比"的 diff 视图
- **智能化重构推荐**：基于规则引擎 + GoF 设计模式 + 软件工程原则，针对高复杂度、超大模块、深层嵌套、阻塞/非阻塞混用、魔法数字、重复代码、巨型端口表、重复实例化等问题，给出**推荐优化写法（含左右分屏 before/after + 点击批注理由）**；可选接入 LLM 做语义增强
- **Verdi 式交互波形**：纯标准库 VCD 渲染器，支持滚轮缩放、拖拽平移、框选放大、Fit/100%、A/B 游标与 Δt、信号过滤/折叠、悬停读值；完全离线、零外链
- **商用化四证闸门**：`scripts/verify_delivery.py` 一键校验独立软件 / 全量测试 / 波形 VCD / 仿真 log，EXIT 0/1 可验收

**三种使用形态**
- **VSCode 扩展**（已打包安装）：编辑器内重命名 / 引用 / 跳转，以及 `SV Refactor: Open Studio` 命令打开复杂度 / 类图 / 推荐面板
- **JetBrains（LSP4IJ）**：同一 `svls` 引擎，零编译接入 IntelliJ / CLion / PyCharm 等
- **独立 GUI IDE**：`SystemVerilogStudio gui` 启动原生窗口（内置 Monaco 编辑器 + 可视化类图 + 交互波形），或 `SystemVerilogStudio web` 仅启动 Web 后端
- **独立 CLI / LSP**：`SystemVerilogStudio` / `SystemVerilogStudio-lsp`，可在 CI、批处理、脚本中运行

> 设计目标：正确性优先。重命名采用 **解析树节点级 token 替换**——只改写解析树中
> 精确匹配的标识符叶子节点，**绝不**触碰注释、字符串，也不会把 `clk_int` 错改成
> `clk_new_int`（子串误伤）。复杂度与推荐基于纯 Python 的 tree-sitter 解析，无需编译。

---

## 架构

```
                        ┌─────────────────────────────┐
   用户输入 (cursor) ──► │          SVEngine           │
                        │  classify() → Target        │
                        │  rename() / extract()       │
                        └──────────────┬──────────────┘
                                       │ 节点级 token 定位
                  ┌────────────────────┴────────────────────┐
                  │            Backend (可插拔)             │
                  │  TreeSitterBackend (默认/兜底, 纯Python) │
                  │  SlangBackend (pyslang, 语义更精确)      │
                  └────────────────────┬────────────────────┘
                                       │ 精确标识符节点 spans
                  ┌────────────────────┴────────────────────┐
                  │   HistoryStore (SQLite) + 文件系统写入   │
                  └────────────────────┬────────────────────┘
                                       │
        ┌──────────────┬───────────────┴───────────────┬──────────────┬──────────────┐
     VSCode 扩展     JetBrains(LSP4IJ)              独立 CLI         LSP (svls)      Studio Web IDE
                                                                                  (复杂度/类图/推荐)
```

### 为什么能撑住百万行
- 解析用 tree-sitter（增量、流式、内存友好），或 slang（工业级前端，专为生产规模设计）。
- 重命名只在**受影响的文件**上改写（通常个位数文件），而不是整库重写。
- 项目以"路径 → 文本"字典驻留内存，跨文件类型重命名一次性扫描全部 `type_identifier` 节点。

---

## 安装

```bash
pip install svstudio
# 可选：更高精度的语义后端
pip install svstudio[slang]   # 需要 pyslang 提供 wheel
```

验证：

```bash
svls --help                 # LSP 服务器
svstudio symbols --file top.sv
```

### 依赖一览

**运行时（必需，随 pip 自动安装）**

| 包 | 版本 | 用途 |
|----|------|------|
| `tree-sitter` | `>=0.22,<0.23` | 增量/流式解析（默认后端） |
| `tree-sitter-systemverilog` | `>=0.2` | SystemVerilog 语法树 |
| `pygls` | `==1.3.1` | LSP 服务器（`svls`） |

**可选**：`pyslang`（高精度语义后端）、`pywebview`（原生窗口 GUI，缺失时回退浏览器）。
按需安装：`pip install svstudio[gui]` / `svstudio[slang]`。

**构建独立 exe 时**：`PyInstaller>=6.0`、`pywebview>=5.0`（可选 `Inno Setup` 打包安装包）。

**前端资产**：Monaco Editor 0.45、vis-network 9.1.9、Codicons 均已 vendored 在 `svstudio/web/vendor/`，离线可用，无需联网构建。

**验证工具链**：核心仿真器为 **Verilator 5.030**（内置于 `svstudio/tools/win/`，LGPL-3.0，独立子进程调用），
另需 z3 4.13.0（约束随机化 SMT 求解器，内置）。版本、补丁与许可详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

---

## 用法

### 命令行（CLI）

```bash
# 跨文件重命名模块类型
svstudio rename --root ./design --file top.sv --line 3 --col 8 --to top_new

# 重命名模块内信号（作用域级）
svstudio rename --root ./design --file uart.sv --line 12 --col 10 --to tx_busy

# 只预览，不做改动
svstudio rename --root ./design --file uart.sv --line 12 --col 10 --to tx_busy --dry-run

# 提取子表达式为新信号
svstudio extract --root ./design --file uart.sv --start 120 --end 160 --to calc

# 查看 / 回滚历史
svstudio history --db .svstudio_history.db
svstudio undo   --db .svstudio_history.db --run 1
```

行/列均为 **1-based**（与编辑器一致）。

### LSP 服务器

```bash
svls            # stdio 模式，供编辑器接入
svstudio serve --port 2087   # TCP 调试模式
```

### 智能重构 Studio（GUI / Web IDE，VSCode 风格工作区）

Studio 采用 **VSCode Workbench** 布局（活动栏 + 资源管理器 + 多标签编辑器 + 底部问题面板 + 设计类图侧栏 + 状态栏），使用 VSCode 深色主题与官方 codicon 图标，复杂度度量、重构前后类图、智能推荐全部集成其中：

```bash
SystemVerilogStudio gui    # 原生窗口（VSCode 风格工作区）；依赖 pywebview，缺失时回退浏览器
SystemVerilogStudio web    # 仅启动 Web 后端（默认 http://127.0.0.1:8765/），用浏览器打开
```

交互（与 VSCode 一致）：
- **活动栏**（最左）：资源管理器 / 搜索 / 复杂度 / 智能推荐 / 历史 / 设计类图。
- **资源管理器**：树形文件列表，点击打开为编辑器标签页（支持多标签、关闭、脏标记）。
- **编辑器**：Monaco（SystemVerilog 高亮），`F2` 重命名光标标识符、`Ctrl+Shift+P` 命令面板、`Ctrl+P` 快速打开文件、右键菜单、行内问题高亮。
- **底部面板（问题/推荐/历史）**：复杂度问题按严重度（critical/high/medium/low）着色，**点击任一行直接跳转到对应文件与行**；智能推荐展示设计模式与 before/after 示例；历史可一键撤销。
- **设计类图**：右侧栏可视化（节点=module/interface/package/class，边=实例化/extends/import）。"快照(前)"记录当前图，执行重命名后"对比(后)"查看差异。
- **复杂度**：每个 scope（module/function/task/always 等）的圈复杂度、NLOC、嵌套深度、端口/参数数，按严重度着色 + 项目级汇总。
- **波形与日志**：波形/log 左右分屏；波形支持 Verdi 式缩放/游标/读值，log 自动加载最近仿真结果。
- **独立窗格**：任意窗格（资源管理器、编辑器、度量、推荐、类图、搜索、波形、日志、面板）可拖出为**真正独立的 OS 窗口**，也可点「嵌回主窗口」回到原位；跨窗口经同源 HTTP 消息总线同步（`INTERFACES.md §12.5`）。
- **界面语言**：默认英文（English），支持 English / Deutsch / 中文。可在 `View → Language` 菜单、状态栏语言下拉或 `Preferences…` 中切换，选择持久化到全局设置（`/api/settings` 的 `language` 字段，默认 `"en"`）。

> VSCode 中可直接执行命令面板 `SV Refactor: Open Studio`，会在侧边 Webview 内打开同一 Studio。

### 发布版自测试（冻结 exe → 真实工程闭环）

```bash
# 用 dist/SystemVerilogStudio.exe 打开指定工程，验证：查看/编辑/编译/仿真/波形+日志/UI
python scripts/release_selftest.py \
  --project <path-to-your-axi4-verification-project>
```

脚本通过冻结发布程序的 HTTP API 与真实浏览器（Playwright）完成端到端验收，
报告写入 `deliverables/software-company/<date>/release-selftest.json`，EXIT 0 表示全部通过。
大型 UVM 工程可在 `.svproject.json` 的 `sim_params` 中配置两阶段增量构建：
`gen_dir`（暂存生成目录）、`makefile`（项目 makefile，如单次响应文件归档规则）、`make_skip_deps`，
以及 `verilator_root`（固定 VERILATOR_ROOT，避免 frozen `_MEI*` 路径变化触发重新编译）。

> Windows 发布版采用 console 子系统：Cygwin/Verilator 工具链（编译、仿真、z3 求解器）需要控制台宿主才能正常派生子进程；
> 双击启动时仍会打开原生窗口（同时保留一个控制台窗口）。

### 批量回归、覆盖率与 AI 开发工具

```bash
# 批量回归（CLI；并发、超时、门禁、离线 HTML 报告）
SystemVerilogStudio regress --root <project> --list regress.list \
  --jobs 4 --timeout 600 --gate 1.0 --report regress_report.html

# 覆盖率（需 pytest-cov：uv pip install pytest-cov 或 pip install -e ".[test]"）
python scripts/coverage_report.py --html
python scripts/coverage_report.py --json --min 60

# Makefile 快捷方式
make regress ROOT=<project> LIST=regress.list JOBS=4
make coverage
```

- **回归引擎**：`svstudio/regress.py` + `regress.list`（每行 `top_module tb.sv`），也经 Web IDE
  `Verify → Run Regression`（`POST /api/regress`）、MCP `svstudio_run_regression` 暴露。
  UVM 单顶层工程可用项目回归脚本或 `scripts/release_selftest.py` 驱动 `+UVM_TESTNAME`。
- **覆盖率输出**：`deliverables/coverage/latest/`（`summary.json` 供 CI/MCP 读取、`html/index.html`
  可浏览、`coverage.json` 原始数据）；CI 的 `coverage` job 自动上传 artifact。
- **Claude Code 项目资产**：
  - `CLAUDE.md` — 项目分层/命令/工程铁律与工具索引（含 **DDD + 设计模式默认开发准则**）；
  - `docs/ARCHITECTURE_GUIDELINES.md` — DDD（限界上下文、通用语言、战术建模、分层依赖）
    与 GoF/架构模式选型准则、默认开发流程与评审清单；
  - `.claude/skills/` — 6 个自动发现技能：`svstudio-ddd-patterns`（默认设计准则）、
    `svstudio-feature-dev`、`svstudio-ui-ux`、`svstudio-test-coverage`、`svstudio-regression`、
    `svstudio-release`；
  - `.claude/commands/` — 提示词模板：`/ui-review`、`/feature`、`/design-review`、`/coverage`、
    `/regression`、`/release`；
  - `.mcp.json` — `svstudio`（自研 stdio MCP：项目分析/编译/仿真/批量回归/覆盖率/发布自测）与
    `playwright`（真实浏览器 UI 验收）。首次使用请在 Claude Code 中批准项目 MCP，或重启会话。
  - **WorkBuddy 资产**：`.workbuddy/skills/systemverilog-studio/SKILL.md`（工程总纲 Skill）、
    `.workbuddy/prompts/`（6 个可复用提示词模板，与 `.claude/commands/` 对齐）；
    在 WorkBuddy 中把 `scripts/svstudio_mcp_server.py` 注册为 stdio MCP 即可使用同样的 10 个工具。

### 开发流程与持续 CI

- **规范文档**：[docs/DEVELOPMENT_WORKFLOW.md](docs/DEVELOPMENT_WORKFLOW.md)（分支/PR/评审、
  本地命令、CI job 矩阵、覆盖率门禁、发布流程与故障排查）与
  [CONTRIBUTING.md](CONTRIBUTING.md)；DDD + 设计模式默认准则见
  [docs/ARCHITECTURE_GUIDELINES.md](docs/ARCHITECTURE_GUIDELINES.md)。
- **本地与 CI 同构**（Makefile）：
  ```bash
  make bootstrap      # uv sync --extra test --extra gui-test
  make hooks          # 启用 .githooks/pre-commit（语法 + 契约快检）
  make ci-local       # lint + contract + test + selftest（快速对齐 PR CI）
  make ci-full        # + coverage(≥20%) + gui-test + benchmark
  make e2e            # 真实 UVM 工程端到端（编译/仿真/VCD/覆盖率）
  ```
- **GitHub Actions**（`.github/workflows/ci.yml` + `nightly.yml`）：
  - PR/push：`lint` → `contract` → `test`（Python 3.11/3.13）→ `windows-smoke` →
    `coverage`（≥20%，上传 HTML/JSON）→ `gui-e2e`（Playwright Chromium）→
    `uvm-selftest`（真实 Verilator+UVM）→ `real-project-e2e`（真实工程编译/仿真/波形/覆盖率）→
    `build-wheel` → 聚合必需检查 `all-checks`；
  - 标签 `v*`：额外 3 平台 `build-exe` + `build-vsix`，并自动发布 GitHub Release 资产；
  - 夜间（18:00 UTC）：100k 行性能基准（SLA 门禁）、slow/perf 正确性测试、Python 3.10 兼容性全量测试。

### Windows 独立 exe（双击即开，免装 Python）

已打包为单文件可执行程序 `dist/SystemVerilogStudio.exe`（约 40 MB，内置 Python 运行时、tree-sitter 语法、Monaco 编辑器与 vis-network，**完全离线**）：

```
双击 dist\SystemVerilogStudio.exe          # 打开窗口，在界面里选择工程目录
SystemVerilogStudio.exe --root D:\my_soc   # 启动即打开指定工程
SystemVerilogStudio.exe --port 8888        # 指定端口
SystemVerilogStudio.exe --no-window        # 只起服务、不开窗口（CI / 远程）
SystemVerilogStudio.exe --no-dialog        # 不弹消息框（自动化）
```

**窗口三级降级**（保证任何机器上双击都有反应）：

| 顺序 | 窗口形式 | 依赖 |
|------|----------|------|
| 1 | **原生窗口**（pywebview / WinForms） | 机器上有 .NET 运行时（pythonnet 需要） |
| 2 | **无边框应用窗口**（Edge/Chrome `--app` 模式） | 只要有 Edge/Chrome，不需要 .NET |
| 3 | **系统默认浏览器** | 浏览器 |

原生窗口失败时不会静默退出：原因写入 exe 同目录的 `SystemVerilogStudio-error.log`，
并弹出消息框告知已改用哪种窗口。界面里的「退出」在浏览器/应用窗口下会调用
`POST /api/shutdown` 结束本地服务与进程（原生壳里则是关闭窗口）。

重新构建 exe：

```bash
python -m PyInstaller packaging/pyinstaller/studio.spec --noconfirm
```

打包入口为 `packaging/pyinstaller/studio_main.py`，规则见 `packaging/pyinstaller/studio.spec`（已声明 web 资源、`tree_sitter_systemverilog._binding.pyd`、pywebview 后端）。

### VSCode

扩展已打包为 `packaging/vscode-extension/svstudio-0.1.0.vsix` 并已安装到本机 VSCode。若需重新安装：

```bash
code --install-extension packaging/vscode-extension/svstudio-0.1.0.vsix --force
```

配置（Settings → `svstudio.*`）：
- `svstudio.serverPath`：LSP 服务器路径，默认 `svls`（需在 PATH）；本机已指向 venv 中的 `svls.exe`。
- `svstudio.python`：未直接使用 `svls` 时回退的 Python 解释器（用于 history/undo/Studio 命令）。
- `svstudio.backend`：`auto` / `treesitter` / `slang`。

功能：`F2` 重命名、`Alt+F7` 查引用、`Ctrl+Click` 跳转、`Ctrl+Q` 悬浮；命令面板搜 `SV Refactor` 可调出 History / Undo / Open Studio。

### JetBrains（IntelliJ / CLion / PyCharm …）

通过官方 **LSP4IJ** 插件接入同一个 `svls`，零编译。提供两种就绪配置：

1. **模板导入（推荐）**：将 `packaging/jetbrains/lsp4ij-template/svstudio/` 作为自定义模板导入 LSP4IJ，
   详见 `packaging/jetbrains/lsp4ij-template/svstudio/README.md`。导入时若未安装后端，LSP4IJ 会按
   `installer.json` 自动 `pip install svstudio`。
2. **项目级配置**：在本机对该项目运行 `packaging/jetbrains/setup.ps1`（Windows）或 `packaging/jetbrains/setup.sh`
   （Linux/macOS），它会探测 `svls` 路径并把 `.idea/lsp4ij.json` 写入目标工程，IDE 打开即自动加载。

JetBrains 内的 Studio：在 IDE 终端运行 `svstudio gui` / `svstudio web`，或把
`svstudio web --root $PROJECT_DIR$` 配置为 External Tool 一键打开。

完整步骤见 `packaging/jetbrains/README.md`。

---

## 复杂度与推荐：阈值与规则

**圈复杂度（McCabe）** = 1 + 决策点（if/else、case 及其非 default 分支、循环、三元、`&&`/`||`、
generate if/for/case）。严重度：
- `> 20` critical　`> 10` high　`> 6` medium　否则 low

**智能推荐规则（R1–R8）**
- R1 高圈复杂度 → 提取方法 / 策略模式
- R2 超大模块 → 外观 / 组合模式
- R3 深层嵌套 → 卫语句（Guard Clauses）
- R4 阻塞/非阻塞混用 → 统一赋值风格
- R5 魔法数字 → 参数化（Parameter）
- R6 重复代码 → 模板方法模式
- R7 巨型端口/参数表 → 接口（Interface）
- R8 重复实例化 → generate 循环

可选 LLM 增强：设置环境变量 `SVREFACTOR_LLM_URL` / `SVREFACTOR_LLM_KEY` / `SVREFACTOR_LLM_MODEL`
（OpenAI 兼容接口），推荐结果会附带语义化解释（离线时自动跳过，结果完全确定）。

---

## 测试

```bash
pip install svstudio[test]
pytest                          # 全部：引擎/历史/提取/复杂度/类图/推荐/Web IDE
SVREFACTOR_PERF_LINES=40000 pytest tests/test_perf.py -s   # 大规模 smoke
python scripts/coverage_report.py --html                  # 全量覆盖率（需要 pytest-cov）
SystemVerilogStudio regress --root <project> --list regress.list --jobs 4 --gate 1.0
```

自测覆盖：跨文件类型重命名、作用域重命名、子串安全、注释/字符串不误伤、
跨模块同名不串改、参数重命名、提取变量、历史回滚、复杂度度量（含圈复杂度校准）、
类图构建与前后 diff、智能推荐（R1–R8 与 JSON 结构）、Studio Web IDE 端到端，
以及数万行级性能 smoke。

---

## 借鉴的开源项目

- **[slang](https://github.com/MikePopoloski/slang)**（MIT）：工业级 SystemVerilog 前端，
  官方明确支持"代码生成与重构""编辑器语言服务""Python 绑定"，解析树可无损回写——
  是语义后端的最佳基础。
- **[Vide](https://github.com/pascal-lab/vide)**（南京大学 PASCAL 组，Rust+slang）：已实做
  自动重构/重命名并提供 VSCode 扩展，架构参考。
- **[verible](https://github.com/chipsalliance/verible)**（Google，Apache-2.0）：提供
  `verible-verilog-transform` 的 AST 级变换（端口重命名/混淆）与 LSP，作为参考。

---

## 已知范围与路线

- 跨文件 *类型* 重命名覆盖实例化；文件内 *作用域* 重命名锁定声明作用域。
- package 成员的 `pkg::name` 跨文件引用为 best-effort。
- 复杂度/推荐为启发式（规则 + 可选 LLM），建议作为人工评审的输入而非自动改写。
- 已完成：批量重命名预览、类图分层/折叠、提取模块/端口、商用化四证闸门。
- 后续（见 `docs/GOALS-REVIEW-2026-11-08.md` §4）：双后端 CI 矩阵、发行版内置 Verilator wrapper、
  pyslang 语义引用精度、LSP 实时诊断覆盖；云端 P1+ 保持冻结。

## 文档

架构、契约、规划与历史交付文档的分类索引见 [docs/INDEX.md](docs/INDEX.md)。
日常开发以 `docs/INTERFACES.md`（接口契约）、`docs/ROADMAP.md`（路线图）、`docs/ARCHITECTURE.md`（架构总纲）三份真相源为准。

## 版权与许可

**Copyright (c) 2026 Simon. All Rights Reserved By Simon.**

本项目为**免费非商业用途**许可：允许个人学习、研究、教学及非商业目的使用、修改与
非商业分发；**严禁任何商业使用或营利活动**（出售、订阅、SaaS、对外收费服务、
企业内部营利性使用等），除非事先获得版权所有者书面许可。

**授权联系方式：1470240938@qq.com。** 完整条款见 [LICENSE](LICENSE)。

> **AI 开发声明**：本软件由人工智能（AI）辅助开发完成，且**目前仍处于开发中（开发未完成）**，
> 功能与接口可能发生变化。Simon 负责需求定义、架构决策、功能验收、测试与发布，
> 并为本项目的唯一权利主体。

本项目引用了多个第三方开源仓库/组件（UVM、slang、verible、Monaco Editor、z3、tree-sitter、pygls 等），
各自遵守其原始许可，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 及对应目录的 LICENSE / NOTICE 文件。
上述商业限制仅适用于本项目自有代码，不延伸适用于第三方组件本身。
