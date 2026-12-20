# 依赖说明（DEPENDENCIES）

本文列出 `svstudio` 运行所需与构建所需的所有依赖，并给出推荐的环境搭建方式。

---

## 1. 运行时依赖（必需）

| 包 | 版本 | 用途 |
|----|------|------|
| `tree-sitter` | `>=0.22, <0.23` | 增量/流式解析（默认解析后端） |
| `tree-sitter-systemverilog` | `>=0.2` | SystemVerilog 语法（`_binding` 编译扩展） |
| `pygls` | `==1.3.1` | LSP 服务器框架（`svls`） |

以上已打包进 `dist/svstudio-0.1.0-py3-none-any.whl`，`pip install` 后自动就绪。

### 可选运行时

| 包 | 版本 | 用途 |
|----|------|------|
| `pyslang` | 最新 | 更高精度语义后端（`backend=slang`），需对应平台 wheel |
| `pywebview` | `>=5.0` | `svstudio gui` 原生窗口模式；不装则自动回退浏览器 |

安装可选组合：

```bash
pip install svstudio[gui]        # 含 pywebview
pip install svstudio[slang]      # 含 pyslang（若平台有 wheel）
pip install svstudio[gui,slang]
```

---

## 2. 构建时依赖（仅打包独立 exe / 原生二进制时需要）

| 包 / 工具 | 版本 | 用途 |
|-----------|------|------|
| `PyInstaller` | `>=6.0` | 将 Python 项目冻结为单文件可执行（本机用 6.21.0） |
| `pywebview` | `>=5.0` | 同上，原生窗口运行时 |
| `Inno Setup`（可选） | 6.x | 生成 Windows 专业安装包（`.iss` 脚本已提供） |

---

## 3. 前端静态资源（已随源码提交，无需联网构建）

位于 `svstudio/web/vendor/`，全部 vendored（离线可用）：

| 资源 | 版本 | 用途 |
|------|------|------|
| `monaco-vs/` | 0.45.0 | 代码编辑器（SystemVerilog 高亮） |
| `vis-network.min.js` | 9.1.9 | 设计类图可视化 |
| `codicons/` | 官方 `@vscode/codicons` | VSCode 图标字体 |

---

## 4. 推荐环境搭建（隔离，不污染本机）

构建机使用 WorkBuddy 管理的 Python（3.13.x），并在隔离 venv 中安装：

```bash
# 1) 创建 venv（隔离目录，避免污染用户环境）
"$MANAGED_PY" -m venv "$HOME/.workbuddy/binaries/python/envs/default"

# 2) 安装依赖
"$VENV/Scripts/pip" install -r requirements.txt
"$VENV/Scripts/pip" install pywebview PyInstaller

# 3) 以可编辑方式接入本项目源码
"$VENV/Scripts/pip" install -e .

# 4) 构建独立 exe（Windows）
"$VENV/Scripts/python" -m PyInstaller packaging/pyinstaller/studio.spec --noconfirm
```

> 本仓库已在此环境下构建出 `dist/SVRefactorStudio.exe` 与 `dist/svstudio-0.1.0-py3-none-any.whl`。

---

## 5. 操作系统的原生依赖（仅 `gui` 原生窗口模式）

- **Windows**：Edge/WebView2 运行时（Win10/11 通常自带；缺失时 `gui` 回退浏览器）。
- **macOS**：系统 WebKit（构建 `.app` 还需 `pip install pyobjc-framework-WebKit`）。
- **Linux**：系统 `WebKit2GTK`（如 `libgtk-3-0`、`gir1.2-webkit2-4.1` / `webkit2gtk-4.1`）。

---

## 6. 版本锁定（ reproducibility ）

如需完全可复现的构建，固定以下版本：

```text
tree-sitter==0.22.1
tree-sitter-systemverilog==0.2.x
pygls==1.3.1
pywebview==5.x
PyInstaller==6.21.0
```
