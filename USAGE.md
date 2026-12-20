# 使用指南（USAGE）

本文给出 `svstudio` 各形态的基本用法，从“打开第一个工程”到“执行一次重构”。

---

## 一、独立 GUI / Web IDE（Studio，VSCode 风格工作区）

### 启动

```bash
# 方式 1：原生窗口（依赖 pywebview，缺失时自动回退浏览器）
svstudio gui

# 方式 2：仅起 Web 后端，用浏览器打开
svstudio web
# 默认 http://127.0.0.1:8765/

# 指定工程目录与端口
svstudio gui  --root ./design --port 8765
svstudio web  --root ./design --port 8765
```

Windows 独立 exe 等价：`SVRefactorStudio.exe --root ./design`。

### 界面与交互

Studio 采用 **VSCode Workbench** 布局（活动栏 + 资源管理器 + 多标签编辑器 + 底部问题面板 + 状态栏）：

- **活动栏（最左）**：资源管理器 / 复杂度 / 智能推荐 / 历史 / 设计类图 / 搜索。
- **资源管理器（左侧栏）**：顶部「打开项目」按钮选工程；下方树形文件列表，点击在编辑器开多标签（支持关闭、脏标记）。
- **编辑器**：Monaco（SystemVerilog 高亮）。
  - `F2` 重命名光标标识符
  - `Ctrl+P` 快速打开文件　`Ctrl+Shift+P` 命令面板
  - 右键菜单、行内问题高亮
- **底部面板（问题/推荐/历史）**：复杂度问题按严重度着色（critical/high/medium/low），**点击任一行跳转到对应文件与行**；推荐给出 before/after 示例；历史可一键撤销。
- **设计类图**：右侧动态图（节点=module/interface/package/class，边=实例化/extends/import）。
  「快照(前)」记录当前图，执行重命名后「对比(后)」查看差异。
- **复杂度**：每个 scope 的圈复杂度、NLOC、嵌套深度、端口/参数数，按严重度着色 + 项目级汇总（活动栏与状态栏显示问题数徽标）。

> 面板 / 侧栏可拖动分隔条自由调整大小。

---

## 二、命令行（CLI，适合批量 / CI / 脚本）

```bash
# 跨文件重命名模块类型
svstudio rename --root ./design --file top.sv --line 3 --col 8 --to top_new

# 模块内信号（作用域级）重命名
svstudio rename --root ./design --file uart.sv --line 12 --col 10 --to tx_busy

# 只预览，不改动
svstudio rename --root ./design --file uart.sv --line 12 --col 10 --to tx_busy --dry-run

# 提取子表达式为新信号
svstudio extract --root ./design --file uart.sv --start 120 --end 160 --to calc

# 查看 / 回滚历史
svstudio history --db .svstudio_history.db
svstudio undo   --db .svstudio_history.db --run 1

# 列出顶层定义
svstudio symbols --file top.sv
```

> 行/列均为 **1-based**（与编辑器一致）。重命名采用解析树节点级 token 替换，
> 不触碰注释/字符串，也不会把 `clk_int` 错改成 `clk_new_int`。

---

## 三、LSP 服务器（供编辑器接入）

```bash
svls                 # stdio 模式（VSCode / JetBrains 自动调用）
svstudio serve --port 2087   # TCP 调试模式
```

---

## 四、VSCode 中工作流

1. 打开 SystemVerilog 工程文件夹。
2. 光标置于标识符，`F2` 重命名（跨文件类型 / 作用域级自动判定）。
3. `Ctrl+Shift+P` → `SV Refactor: Open Studio` 打开复杂度 / 类图 / 推荐面板。
4. `SV Refactor: Show History` 查看历史；`SV Refactor: Undo Last Refactoring` 一键回滚。

---

## 五、JetBrains 中工作流

1. 按 `INSTALL.md` 方式一/二接入 LSP4IJ。
2. 打开 `.sv`：`Shift+F6` 重命名、`Ctrl+Click` 跳转、`Alt+F7` 查引用、`Ctrl+Q` 悬浮。
3. 复杂度/类图/推荐：在 IDE 内置 Terminal 运行 `svstudio gui`（原生窗口）或
   `svstudio web`（浏览器）；或把 `svstudio web --root $PROJECT_DIR$` 配置为 External Tool 一键打开。

---

## 六、智能推荐（R1–R8）说明

推荐结果基于规则引擎 + GoF 设计模式 + 软件工程原则，给出 **before/after 示例**，
作为人工评审的输入（非自动改写）。可选接入 LLM 做语义增强：

```bash
export SVREFACTOR_LLM_URL="https://api.openai.com/v1/chat/completions"
export SVREFACTOR_LLM_KEY="sk-..."
export SVREFACTOR_LLM_MODEL="gpt-4o-mini"
```

离线时自动跳过 LLM，结果完全确定。
