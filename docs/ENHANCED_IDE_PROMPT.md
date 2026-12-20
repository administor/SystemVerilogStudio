# SystemVerilog 跨平台 IDE 开发需求（增强版）

> 面向技术负责人的开发提示词（基于原始 9 项需求增强：补充技术选型、验收标准、非功能要求与待确认决策，并打通与现有 svstudio 分析引擎的复用关系）。

## 一、总体目标
构建一款**基于 Java 的跨平台集成开发环境（IDE）**，专注 **SystemVerilog** 数字电路开发，支持 Windows / macOS / Linux，达到**商用标准**：稳定、可离线、百万行级工程性能。

## 二、关键技术决策（建议，供团队确认）
- **UI 技术栈**：推荐 **JavaFX** 作为宿主窗口框架，并内置 **JCEF（Java Chromium Embedded）** 承载 Web 前端，直接复用现有 **svstudio Studio** 的 Monaco 编辑器 + vis-network 图形能力，以最小成本获得 VS Code 级编辑/图形体验，同时保留原生窗口控件与菜单。
- **分析引擎复用**：复杂度度量、智能重构推荐、设计类图/调用图等能力，复用已有 **svstudio** 引擎（tree-sitter-systemverilog 解析），Java 端通过 **LSP 或本地子进程**调用，避免重复造轮子。
- **打包分发**：用 **jpackage** 生成各平台原生安装包（`.exe` / `.dmg` / `.deb`），所有资源内置，**完全离线**。

## 三、功能需求（9 项，含验收标准）

### 1. 智能推荐代码对比
- 在「智能重构推荐」视图点击某条建议时，**主界面以左右分屏**展示。
- **左侧**：优化前原始代码（高亮涉及的作用域/行）；**右侧**：优化后代码（基于推荐引擎的 before/after）。
- **同步滚动**：两侧滚动条联动（按行号映射或按比例）。
- **差异高亮**：采用 diff 算法（Myers / `java-diff-utils`）标注增/删/改，颜色区分（红=删除、绿=新增、黄=修改）。
- **验收**：点击推荐→分屏出现；滚动一侧另一侧同步；差异行高亮准确。

### 2. 项目打开（系统原生对话框）
- 通过菜单 `File > Open Project` 或工具栏按钮触发。
- 调用**系统原生**目录选择框：Windows 资源管理器风格、macOS Finder 风格、Linux 原生文件管理器风格（Java 中用 `java.awt.FileDialog` 或 JCEF/JavaFX 原生对话框）。**禁止以"手动输入绝对路径"为唯一方式**（路径输入框仅作高级选项保留）。
- **验收**：三平台均弹出对应系统的原生目录框；选择后加载工程树。

### 3. 菜单栏（VS Code 风格多级菜单）
- 顶部菜单栏，至少含 **File / Edit / View / Run / Help**，支持多级子菜单。
- 建议子项：
  - **File**：Open Project、Open File、Save、Save All、Close、Exit
  - **Edit**：Undo、Redo、Cut、Copy、Paste、Find、Replace、Rename（F2）
  - **View**：Explorer、Problems、Recommendations、History、UML Diagram、Terminal、Toggle Sidebar、Toggle Panel
  - **Run**：Compile / Simulate、Open Waveform、Stop
  - **Help**：About、Keyboard Shortcuts、Documentation、Check for Updates
- **验收**：菜单可点击展开多级子项；功能可用；快捷键标注显示在右侧。

### 4. 窗口控件（红/黄/蓝三按钮）
- 自定义标题栏左上角红/黄/蓝三按钮（macOS traffic-light 风格）：**红=关闭、黄=最小化、蓝=最大化/还原**。
- 跨平台：macOS 置于左上；Windows/Linux 若采用统一自定义标题栏则同样置于左上（或遵循各自习惯放右上）。三按钮均可点击并触发对应窗口操作（JavaFX `Stage.close()/setIconified()/setMaximized()` 或 JCEF 宿主调用）。
- **验收**：三按钮点击行为正确；最大化可切换为还原。

### 5. 插件扩展系统
- 基于 **PF4J**（或 OSGi/Equinox）的插件框架，从插件目录动态加载/卸载 `.jar` 插件。
- **扩展点**：菜单项、视图、语言支持、重构规则、仿真后端等。
- **插件管理 UI**：Plugins 面板（启用 / 禁用 / 卸载 / 查看信息）。
- **验收**：放置示例插件到插件目录，重启后功能出现；可禁用/卸载。

### 6. UML 类图 / 调用关系
- 视图展示项目中 `class / interface / package / method` 的调用关系 UML 图：节点=类/接口/包，边=调用/继承/实例化（复用 tree-sitter 解析出的关系）。
- 交互：**节点可展开/折叠**；点击具体类/方法弹出详情（成员、调用方/被调用方、所属文件与行号）；支持缩放、拖拽、搜索。
- **验收**：图正确反映调用关系；展开折叠、点击详情可用。

### 7. 终端功能
- 底部可停靠终端面板，集成**真实 PTY**（`PTY4J + JediTerm`，JetBrains 同款），运行系统 shell（cmd / PowerShell / bash / zsh）。
- 支持命令执行、彩色输出，可选多标签。
- **验收**：可输入并执行系统命令，输出实时显示。

### 8. 运行与仿真
- `Run` 菜单/按钮：对当前 SV 工程执行编译与仿真。
- 集成开源工具链：**Icarus Verilog（iverilog + vvp）** 编译运行、**Verilator** 可选做 lint/仿真、**GTKWave（或 Surfer）** 查看波形（`.vcd` / `.fst`）。
- 流程：检测工具安装 → 编译 → 仿真生成波形 → 一键在波形查看器中打开。
- **验收**：示例 SV 能跑出仿真并打开波形；工具缺失时给出清晰提示/引导安装。

### 9. Help 菜单
- `Help` 含：**About**（版本/许可）、**Keyboard Shortcuts**（快捷键清单）、**Documentation**（在线/离线文档链接）、可选 **Check for Updates**。
- **验收**：各项可打开对应内容。

## 四、非功能性要求
- **商用级**：稳定无崩溃、错误处理完善、日志与崩溃报告。
- **性能**：百万行级 SV 工程秒级打开、分析/重构流畅（沿用 svstudio 惰性解析策略）。
- **离线**：所有资源（编辑器、图形、字体、工具链可选内置）自包含，不依赖外网。
- **跨平台一致性**：同一套交互在三个系统上行为一致，并符合各自 OS 习惯。

## 五、待团队确认的关键决策
1. **产品定位**：通用 Java IDE 还是专注 SystemVerilog 的 EDA IDE？（当前 9 项均围绕 SV，建议定位为 **SV EDA IDE**）
2. **技术路线**：纯 Java 原生 UI vs **Java 宿主 + 内嵌 Web（JCEF）**？（推荐后者，直接复用现有 Monaco/vis-network 前端与 svstudio 引擎，交付最快、体验最接近 VS Code）
3. **JDK 版本与最低系统版本**（建议 JDK 21+，Windows 10+/macOS 11+/主流 Linux 发行版）。
4. **仿真工具链**：要求内置打包 iverilog / GTKWave，还是仅调用系统已安装？（影响离线包体积）
5. **语言解析**：在 Java 端直接移植 tree-sitter 绑定，还是通过 LSP 复用现有 Python 引擎？（建议后者优先，后续可移植）
