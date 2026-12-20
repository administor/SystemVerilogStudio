# 安装指南（INSTALL）

`svstudio` 提供 **四种** 使用方式，覆盖不同场景。请按自己的环境选择其一：

| 方式 | 适用人群 | 操作系统 | 是否需要 Python |
|------|----------|----------|------------------|
| ① Python 包（`pip install`） | 开发者 / CI / 脚本 | Windows / macOS / Linux | 需要（pip 即可） |
| ② Windows 独立 exe | 只想双击用、不想装环境 | Windows | **不需要** |
| ③ VSCode 插件 | VSCode 用户 | 全平台 | 需要（svls 引擎） |
| ④ JetBrains 插件（LSP4IJ） | IntelliJ / CLion / PyCharm 等 | 全平台 | 需要（svls 引擎） |

---

## ① Python 包安装（全平台通用）

已提供预编译 wheel：`dist/svstudio-0.1.0-py3-none-any.whl`（纯 Python + 已编译的 tree-sitter 语法，跨平台）。

```bash
# 推荐：从本地 wheel 安装（离线）
pip install dist/svstudio-0.1.0-py3-none-any.whl

# 或从 PyPI 安装
pip install svstudio

# 可选：原生窗口 GUI 模式（不装则 `svstudio gui` 自动回退浏览器）
pip install svstudio[gui]
```

验证：

```bash
svstudio --help        # CLI
svls --help              # LSP 服务器
svstudio web           # 启动 Web IDE（浏览器打开 http://127.0.0.1:8765/）
```

> 解析后端：默认 `auto`（优先 slang，回退 tree-sitter）。如需更高精度语义后端：
> `pip install svstudio[slang]`（需 pyslang 提供对应平台 wheel）。

---

## ② Windows 独立 exe（免装 Python，双击即用）

预构建产物：`dist/SVRefactorStudio.exe`（约 21 MB，单文件，**内置 Python 运行时 + tree-sitter 语法 + Monaco + vis-network，完全离线**）。

**最简单**：直接双击 `dist/SVRefactorStudio.exe`，在界面里选择 SystemVerilog 工程目录即可。

**安装为正式程序（可选，免手动配置）**：

```powershell
# 方式 A：零依赖 PowerShell 安装器（无需管理员，无需第三方工具）
#   把 install.ps1 与 SVRefactorStudio.exe 放同一目录，右键“用 PowerShell 运行”
powershell -ExecutionPolicy Bypass -File packaging\installer\install.ps1 -Desktop

# 方式 B：Inno Setup 专业安装包（需本机装有 Inno Setup）
#   用 Inno Setup 打开 packaging\installer\SVRefactorStudio.iss 点“编译”
#   产物：dist\SVRefactorStudio-Setup.exe（标准安装/卸载、开始菜单、可选 PATH）
```

命令行参数：

```bat
SVRefactorStudio.exe                       :: 打开界面，在 App 内选工程
SVRefactorStudio.exe --root D:\my_soc      :: 启动即打开指定工程
SVRefactorStudio.exe --port 8888           :: 指定端口
SVRefactorStudio.exe --no-window           :: 只起 Web 服务，用浏览器打开
```

---

## ③ VSCode 插件

预构建：`packaging/vscode-extension/svstudio-0.1.0.vsix`

```bash
code --install-extension packaging/vscode-extension/svstudio-0.1.0.vsix --force
```

安装后（首次需确保 `svls` 在 PATH，或装好 `svstudio` Python 包）：

- `F2`：重命名光标标识符（跨文件类型 / 作用域级）
- `Ctrl+Click`：跳转定义；`Alt+F7`：查引用；`Ctrl+Q`：悬浮信息
- 命令面板（`Ctrl+Shift+P`）搜索 `SV Refactor`：可打开 **Studio**（复杂度/类图/推荐）、查看历史、一键撤销

> VSCode 端需 `svls` 引擎：本机已装 `svstudio` 包即可；未装则执行命令面板里的
> `SV Refactor: Install Backend (pip)` 自动 `pip install`。

---

## ④ JetBrains（IntelliJ / CLion / PyCharm …）插件

内核是同一个 LSP 服务器 `svls`，经官方 **LSP4IJ** 插件接入，零编译。

**方式一：模板导入（推荐）**

1. IDE 内安装 **LSP4IJ** 插件（Marketplace）。
2. `Settings / Preferences → Language Server (LSP4IJ) → + → Import from custom template…`，
   选中 `packaging/jetbrains/lsp4ij-template/svstudio/`。
3. 若本机未装后端，LSP4IJ 会按 `installer.json` 自动 `pip install svstudio`；否则直接可用。
4. 确认 `*.sv` / `*.svh` 已映射到 `systemverilog`。

**方式二：项目级自动配置（随仓库分发）**

```powershell
# Windows
.\packaging\jetbrains\setup.ps1                 # 当前目录
.\packaging\jetbrains\setup.ps1 -ProjectDir D:\work\my_design

# Linux / macOS
./packaging/jetbrains/setup.sh                  # 当前目录
./packaging/jetbrains/setup.sh /path/to/project
```

脚本会探测 `svls` 并把 `.idea/lsp4ij.json` 写入目标工程，打开即自动加载。

**方式三（可选）：打包为独立 IntelliJ 插件**

```bash
cd packaging/jetbrains/plugin && ./gradlew build   # 产物 build/packaging/*.zip，IDE 内 Install from disk
```

---

## 验证清单

- [ ] `svls --help` 正常输出
- [ ] `svstudio web` 启动后浏览器能打开 Studio
- [ ] VSCode / JetBrains 内打开 `.sv` 可重命名 / 跳转
- [ ] 复杂度、类图、智能推荐在 Studio 中可见
