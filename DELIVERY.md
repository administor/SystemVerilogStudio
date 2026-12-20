# 交付清单（DELIVERY）

本仓库是 **svstudio** —— 面向百万行级 SystemVerilog 的可扩展重构工具包，
覆盖编辑器内重构、复杂度度量、重构前后类图、智能化重构推荐，并以
**独立 GUI IDE / VSCode 插件 / JetBrains 插件 / CLI·LSP** 四种形态交付。

---

## 1. 交付物总览

| # | 交付物 | 路径 / 文件 | 说明 |
|---|--------|-------------|------|
| 1 | **完整源码** | `svstudio/`、`packaging/pyinstaller/`、`tests/smoke/`、`tests/`、`packaging/vscode-extension/`、`packaging/jetbrains/` | 结构完整、注释清晰、含配置与构建脚本 |
| 2 | **Python 包（wheel）** | `dist/svstudio-0.1.0-py3-none-any.whl` | 全平台 `pip install`，含 CLI / LSP / Web 后端 |
| 3 | **Windows 独立 exe** | `dist/SVRefactorStudio.exe` | 单文件、内置运行时、完全离线、双击即用 |
| 3b | **免安装便携包** | `dist/SVStudio-portable/` | exe + 示例工程 + 可编辑 `tools.toml` + 启动/体检脚本 + 中文 README；内置 Accellera UVM 三版本 + 随附 z3 求解器（`tools/z3.exe`，启动自动注入 PATH/`VERILATOR_SOLVER`），`import uvm_pkg::*` 与 UVM 受约束随机化均开箱即用 |
| 4 | **Windows 安装器** | `packaging/pyinstaller/installer/install.ps1`（零依赖）<br>`packaging/pyinstaller/installer/SVRefactorStudio.iss`（Inno Setup） | 免手动配置安装到程序目录 + 开始菜单 |
| 5 | **VSCode 插件** | `packaging/vscode-extension/svstudio-0.1.0.vsix`（已装本机） | 重命名/引用/跳转/Studio/历史/撤销 |
| 6 | **JetBrains 插件** | `packaging/jetbrains/`（LSP4IJ 模板 + setup 脚本 + 可选插件骨架） | 同一 `svls` 引擎，零编译接入全家桶 |
| 7 | **安装与使用文档** | `INSTALL.md`、`USAGE.md`、`DEPENDENCIES.md`、本文件 | 全中文，覆盖四种形态 |
| 8 | **依赖与环境说明** | `requirements.txt`、`.gitignore`、`DEPENDENCIES.md` | 版本锁定 + 隔离环境搭建 |

---

## 2. 源码结构（带注释）

```
SystemVerilogStudio/
├── svstudio/                 # 核心 Python 包（全部带模块/函数 docstring）
│   ├── __init__.py            # 公开 API（SVEngine / Target / Symbol 等）
│   ├── engine.py              # 解析后端抽象 + tree-sitter / slang 双后端
│   ├── analysis.py            # 复杂度度量（McCabe 圈复杂度 / NLOC / 嵌套 / 端口）
│   ├── graph.py               # 设计类图构建 + 重构前后 diff
│   ├── recommend.py           # 智能重构推荐（R1–R8 规则 + 可选 LLM）
│   ├── refactor.py            # 项目模型 + 节点级重命名 / 提取（正确性优先）
│   ├── history.py             # SQLite 重构历史 + 回滚
│   ├── symbols.py             # 符号种类 / 位置定义
│   ├── server.py              # LSP 服务器（svls，基于 pygls）
│   ├── cli.py                 # 命令行（rename/extract/history/undo/symbols/gui/web/serve）
│   ├── webapp.py              # 零依赖 HTTP 后端（REST + 静态前端，支持冻结模式）
│   ├── desktop.py             # pywebview 原生窗口启动器
│   └── web/                   # VSCode 风格 Studio 前端（离线 vendored）
│       ├── index.html         # Workbench 布局（活动栏/侧栏/编辑器/面板/状态栏）
│       ├── styles.css         # VSCode Dark+ 主题 + 可拖动分隔条
│       ├── app.js             # 视图切换 / 资源管理器 / 编辑器 / 类图 / 推荐
│       └── vendor/            # monaco / vis-network / codicons（已提交，离线）
├── packaging/             # 交付物归并（不再堆在根目录）
│   ├── packaging/             # 构建与安装
│   │   ├── studio.spec         # PyInstaller（跨 Windows/macOS/Linux，自动选后端）
│   │   ├── studio_main.py      # 冻结入口（走 StudioApp 组合根 → 原生窗口 / 浏览器回退）
│   │   │                       #   --doctor 环境体检 / --write-config 导出可编辑配置
│   │   ├── inspect_bundle.py   # 校验冻结产物自包含（web/配置/扩展/UVM/tree-sitter）
│   │   ├── build_studio.ps1/.sh # 各 OS 构建封装
│   │   └── installer/          # Windows 安装器（PS1 零依赖 + Inno .iss）
│   ├── vscode-extension/       # VSCode 插件（已打包 vsix）
│   │   ├── extension.js        # LSP 客户端 + 历史/撤销/Studio 命令
│   │   ├── package.json        # 命令 / 配置 / 语言注册
│   │   └── svstudio-0.1.0.vsix # 可安装产物
│   ├── jetbrains/             # JetBrains 集成
│   │   ├── lsp4ij-template/    # LSP4IJ 用户模板（零编译，推荐）
│   │   ├── setup.ps1 / setup.sh # 项目级 .idea/lsp4ij.json 自动写入
│   │   ├── lsp4ij.json         # 配置示例
│   │   └── plugin/             # 可选独立 IntelliJ 插件骨架（Gradle）
│   └── demo/                  # 示例工程（top.sv / sub.sv）
├── tests/                     # pytest 套件
│   ├── unit/                  # 引擎/历史/提取/复杂度/类图/推荐/Web/云 单元测试
│   ├── gui/                   # 拟人 GUI/E2E（Playwright，无浏览器时优雅跳过）
│   └── smoke/                 # 开发辅助（smoke 测试、LSP 探查等）
├── packaging/             # 交付物源码（与开发根目录解耦）
│   ├── packaging/             # PyInstaller spec + build 脚本（输出到 out/）
│   ├── jetbrains/ vscode-extension/ demo/
├── docs/                      # 文档体系（含 ENHANCED_IDE_PROMPT.md 参考稿、OVERVIEW.md）
├── pyproject.toml             # 构建 / 依赖 / 入口 / 包数据
├── requirements.txt           # 锁定依赖清单
├── MANIFEST.in                # sdist 包含 web 资源
├── README.md                  # 项目总览
└── INSTALL.md / USAGE.md / DEPENDENCIES.md / DELIVERY.md   # 本文档体系
```

---

## 3. 操作系统覆盖

| 形态 | Windows | macOS | Linux |
|------|:------:|:-----:|:-----:|
| Python 包（wheel） | ✅ | ✅ | ✅ |
| 独立 exe（预构建） | ✅ `SVRefactorStudio.exe` | 需在本机构建 `.app`（spec 已支持） | 需在本机构建二进制（spec 已支持） |
| `svstudio web`（浏览器） | ✅ | ✅ | ✅ |
| `svstudio gui`（原生窗口） | ✅ | ✅（需 WebKit/pyobjc） | ✅（需 WebKit2GTK） |
| VSCode 插件 | ✅ | ✅ | ✅ |
| JetBrains 插件 | ✅ | ✅ | ✅ |

> macOS / Linux 的 **原生二进制** 因 PyInstaller 不支持交叉编译，需在该 OS 上用
> `packaging/pyinstaller/build_studio.sh` 构建；其余形态均跨平台可用。Windows exe 已预构建。

---

## 4. 如何复现各交付物

```bash
# (a) wheel
python -m build            # 或 pip wheel . -w dist/
# 产物: dist/svstudio-0.1.0-py3-none-any.whl

# (b) Windows exe（Windows 构建机）
python -m PyInstaller packaging/pyinstaller/studio.spec --noconfirm
# 产物: dist/SVRefactorStudio.exe

# (c) Windows 安装包
powershell -ExecutionPolicy Bypass -File packaging\packaging\installer\install.ps1 -Desktop
#   或 Inno Setup 编译 packaging\packaging\installer\SVRefactorStudio.iss -> dist\SVRefactorStudio-Setup.exe

# (d) VSCode vsix
cd packaging/vscode-extension && npx @vscode/vsce package
# 产物: packaging/vscode-extension/svstudio-0.1.0.vsix

# (e) JetBrains：模板/脚本已就绪，无需编译；可选插件骨架用 ./gradlew build
```

---

## 5. IDE 插件辅助功能对照

| 功能 | VSCode | JetBrains (LSP4IJ) | 说明 |
|------|:------:|:------------------:|------|
| 跨文件类型重命名 | ✅ F2 | ✅ Shift+F6 | module/interface/package/class |
| 作用域级重命名 | ✅ F2 | ✅ Shift+F6 | 信号/端口/变量/参数/函数/任务 |
| 跳转定义 | ✅ Ctrl+Click | ✅ Ctrl+Click | |
| 查引用 | ✅ Alt+F7 | ✅ Alt+F7 | |
| 悬浮信息 | ✅ Ctrl+Q | ✅ Ctrl+Q | |
| 重构历史 / 撤销 | ✅ 命令面板 | ✅ 终端 `svstudio undo` | |
| Studio（复杂度/类图/推荐） | ✅ 命令面板 | ✅ 终端 `svstudio gui/web` | 共用同一 Web IDE |

两者共用同一 `svls` 引擎与 `svstudio` Python 后端，行为一致。

---

## 6. 已知范围与后续

- 跨文件 **类型**重命名覆盖实例化；文件内 **作用域**重命名锁定声明作用域。
- package 成员 `pkg::name` 跨文件引用为 best-effort。
- 复杂度/推荐为启发式（规则 + 可选 LLM），建议作为人工评审输入。
- 后续：基于 slang 语义符号表的精确引用、提取模块/端口、批量重命名、
  类图布局增强、LSP 实时预览。

---

## 7. 30 秒上手

```bash
# 装包（全平台）
pip install dist/svstudio-0.1.0-py3-none-any.whl
# 或 Windows 直接双击 dist/SVRefactorStudio.exe

# 打开 Studio 看复杂度 / 类图 / 推荐
svstudio gui --root ./packaging/demo
```
