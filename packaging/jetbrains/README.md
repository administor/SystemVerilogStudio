# SystemVerilog Refactor — JetBrains IDE 集成

本插件内核是一个 **LSP 服务器**（`svls`）。JetBrains 全家桶（IntelliJ IDEA、
CLion、PyCharm 等）通过官方 **LSP4IJ** 插件接入，无需为每种 IDE 单独开发。
这样 VSCode 与 JetBrains 共用同一套重构引擎，行为完全一致。

目录内容：
- `lsp4ij-template/svstudio/` — **LSP4IJ 用户自定义服务器模板**（推荐方式，零编译）。
- `lsp4ij.json` — 项目级 `.idea/lsp4ij.json` 示例（可由 `setup.ps1` / `setup.sh` 自动写入）。
- `setup.ps1` / `setup.sh` — 在本机探测 `svls` 并把配置写入目标工程的 `.idea/`。
- `plugin/` — 可选的独立 IntelliJ 插件骨架（声明对 `lsp4ij` 的依赖并注册服务器）。

---

## 方式一：模板导入（推荐，零编译）

1. 在 JetBrains IDE 中安装 **LSP4IJ** 插件（Marketplace 搜索）。
2. 打开 `Settings / Preferences` → `Language Server` (LSP4IJ)。
3. 点击 **+** 新建语言服务器，在 `Template` 下拉中选择
   **Import from custom template…**，选中本目录的 `lsp4ij-template/svstudio/`。
4. 若本机尚未安装后端，LSP4IJ 会按 `installer.json` 自动执行 `pip install svstudio`；
   否则直接可用。
5. 确认 `Mappings` 中 `*.sv` / `*.svh` 已关联到 `systemverilog`。
6. 打开 `.sv` 文件：`Shift+F6` 重命名（跨文件/作用域）、`Ctrl+Click` 跳转、
   `Alt+F7` 查引用、`Ctrl+Q` 悬浮。

> 模板内部文件：`template.json`（服务器定义 + 文件映射）、`installer.json`
> （后端自动安装）、`settings.json`（LSP 行为）、`README.md`（导入说明）。

---

## 方式二：项目级自动配置（setup 脚本）

适合把配置固化进工程、随仓库分发：

```bash
# Windows (PowerShell)
.\setup.ps1                 # 当前目录
.\setup.ps1 -ProjectDir D:\work\my_design

# Linux / macOS
./setup.sh                  # 当前目录
./setup.sh /path/to/project
```

脚本会：① 探测 `svls`（本机优先用 WorkBuddy 管理 Python 的 venv，否则 PATH）；
② 在 `<ProjectDir>/.idea/` 写入 `lsp4ij.json`（自动转义 Windows 路径）；
③ 打印后续步骤。打开该工程后 LSP4IJ 自动加载配置（必要时重启 IDE）。

---

## 方式三：打包为独立 IntelliJ 插件（可选）

`plugin/` 是一个最小可编译插件骨架，直接把 LSP 服务器注册进 IDE：

```bash
cd plugin
./gradlew build   # 产物在 build/packaging/*.zip，IDE 中 Install from disk
```

它仅声明对 `lsp4ij` 的依赖并注册 `svls` 服务器，所有重构逻辑仍在 Python 端。

---

## 智能重构 Studio（复杂度 / 类图 / 推荐）

LSP 只负责编辑器内的重命名/引用。更复杂的 **复杂度度量、重构前后类图、
智能重构推荐** 通过本地 Web IDE（Studio）提供：

- 在 IDE 内置 Terminal 运行 `svstudio gui`（原生窗口）或 `svstudio web`（浏览器）。
- 或把 `svstudio web --root $PROJECT_DIR$` 配置为一个 **External Tool**，从工具栏一键打开。

Studio 包含：复杂度（圈复杂度/NLOC/嵌套/端口数，按严重度着色）、类图
（实例化/extends/import，支持"重构前快照 → 重构后对比"的 diff）、智能推荐
（R1–R8 规则 + 设计模式，含 before/after 示例）、历史。

---

## 重构历史 / 回滚

重构记录写在工程根的 `.svstudio_history.db`（SQLite）。在 IDE 内置终端执行：

```bash
svstudio history --db .svstudio_history.db     # 查看
svstudio undo   --db .svstudio_history.db --run <id>   # 回滚
```

---

## 已知范围

- 跨文件 **类型重命名**（module / interface / package / class）已覆盖实例化。
- 文件内 **作用域重命名**（信号 / 端口 / 变量 / 参数 / 函数 / 任务）锁定声明作用域。
- package 成员的 `pkg::name` 跨文件引用为 best-effort，建议使用类型级重命名处理 package 本身。
- 复杂度/推荐为启发式，建议作为人工评审输入而非自动改写。
