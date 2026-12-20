# SystemVerilog Refactor — LSP4IJ 模板

这是一个 **LSP4IJ 用户自定义语言服务器模板**。把它导入任意 JetBrains IDE
（IntelliJ IDEA / CLion / PyCharm 等，需先安装 LSP4IJ 插件），即可获得
跨文件重命名、查找引用、跳转定义、悬停等 SystemVerilog 重构能力。

## 导入步骤

1. 在 JetBrains IDE 中安装 **LSP4IJ** 插件（Marketplace 搜索）。
2. 打开 `Settings / Preferences` → `Language Server` (LSP4IJ)。
3. 点击 **+** 新建语言服务器，在 `Template` 下拉中选择
   **Import from custom template…**，选中本目录（`svstudio/`）。
4. 若本机尚未安装后端，LSP4IJ 会按 `installer.json` 自动执行
   `pip install svstudio`；否则直接可用。
5. 确认 `Mappings` 中 `*.sv` / `*.svh` 已关联到 `systemverilog`。
6. 打开一个 `.sv` 文件，使用 `Shift+F6` 重命名、`Ctrl+Click` 跳转、
   `Alt+F7` 查引用。

## 后端说明

- 服务器可执行文件是 `svls`（由 `pip install svstudio` 提供）。
- 若后端装在虚拟环境且不在 PATH 中，导入后请把服务器命令改为绝对路径，
  例如 `C:/Users/AI/.workbuddy/binaries/python/envs/default/Scripts/svls.exe`。
- 重构记录写入工程根的 `.svstudio_history.db`（SQLite）。

## 智能重构 Studio（复杂度 / 类图 / 推荐）

LSP 只负责编辑器内的重命名/引用。更复杂的 **复杂度度量、重构前后类图、
智能重构推荐** 通过本地 Web IDE（Studio）提供：

- 在本机终端运行 `svstudio gui`（原生窗口）或 `svstudio web`（浏览器），
  打开工程后即可使用复杂度、类图、智能推荐、历史等全部功能。
- 也可在 IDE 的 Terminal 中运行上述命令，或把 `svstudio web --root $PROJECT_DIR$`
  配置为一个 External Tool，从工具栏一键打开。
