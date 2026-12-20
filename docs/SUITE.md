# SV 开发套件（SV Dev Suite）总纲

> 定位变更（本次）：**重构（refactor）不再是产品本体，只是套件里注册进能力表的
> 第 1 个能力。** SV Studio 从"一个 IDE"升格为"一套 SV 开发套件"——多个交付面
> 共享同一个内核，能力可插拔。

## 1. 一句话架构

```
                 ┌──────────────── 套件交付面（薄，只调 SVStudio）────────────────┐
                 │  CLI (svstudio)   │ 桌面 IDE (exe) │ Web IDE │ LSP server │ 云端网关 │
                 └───────────────────────────┬──────────────────────────────────┘
                                                │ 唯一入口
                                        ┌───────▼────────┐
                                        │   SVStudio   │  ← 套件统一门面 (svstudio/suite.py)
                                        │  capability 表 │     重构=能力#1，余者同契接入
                                        └───────┬────────┘
                                  ports（冻结接口面）│  REGISTRY（工具适配器工厂）
                                        ┌───────▼────────┐
                                        │  StudioKernel  │  ← 组合根（svstudio/kernel.py）
                                        │  CapabilityReg.│     组装 ports + adapters + sync + bus
                                        └────────────────┘
```

## 2. 交付面 × 能力 矩阵

| 能力 (Capability) | 端口 / 实现 | 状态 | 由谁交付 |
|---|---|---|---|
| `refactor` 重构（rename/extract/symbols） | `RefactoringPort` → `EngineRefactoringAdapter` | **ready**（纯 Python） | CLI / IDE / LSP / 云端 全部一致 |
| `language` 语言服务（定义/分类） | `LanguageServicePort` → `TreeSitterLanguageService` | **ready** | IDE / LSP |
| `collaborate` 多人协同开发 | `CollaborationSessionPort` → `Local`/`WebSocket` | **ready**（本地）/ 云就绪 | IDE / 云端 |
| `simulator` 仿真（编译+运行） | `SimulatorAdapter`（REGISTRY 策略） | 待接入后端 | CLI / IDE Run 菜单 |
| `waveform` 波形查看 | `WaveformAdapter` | 待接入后端 | IDE |
| `linter` 静态检查 | `LinterAdapter` | 待接入后端 | IDE 诊断 / CLI |
| `formatter` 格式化 | `FormatterAdapter` | 待接入后端 | IDE / CLI |

缺失后端时不崩：套件回报 `ToolResult.failure`，能力表标记 `no-adapter` /
`backend-missing`，其余能力照常工作。

## 3. 为什么这样分

- **重构降级为"能力之一"**：`SVStudio.capabilities()` 把重构、语言服务、协同、
  以及未来的仿真/波形/检查/格式化并列展示。任何交付面调用同一个 `rename()`，
  保证"同一能力、多交付面、同一结果"。
- **ports 是纯接口叶子（无环）**：`svstudio.ports` 只定义/重导出端口，绝不
  import `kernel` / `ide` / `cloud` / `cli`。组合根 `StudioKernel` / `CapabilityRegistry`
  住在 `svstudio.kernel`，由上层导入。这样 ports 可被任意工具安全 import，
  且不会出现 kernel↔ports 的循环依赖。
- **可演进 / 可复用 / 云就绪**：新能力 = 新 Port + 新 Adapter + 在 `SVStudio`
  登记一行；其它交付面零改动即可获得该能力。云端只注入 `SyncTransport` /
  `EventBus`，本地/云端切换零改动。

## 4. 本次落地

- `svstudio/suite.py`：`SVStudio` 统一门面（capability 表 + 重构/协同/工具
  能力分发）。
- `svstudio/kernel.py`：`StudioKernel` 组合根（已存在，本次修正了与 ports
  的循环依赖）。
- 修复：`ports/__init__.py` 不再 re-export `kernel`，消除循环导入；
  `tests/unit/test_ports.py` 改为从 `svstudio.kernel` 导入 `StudioKernel` /
  `CapabilityRegistry`。
- 测试：`tests/unit/test_suite.py`（套件门面 + 重构走端口 + 工具缺失安全降级）。

## 5. 本次落地（Option A：CLI 改走脊柱 + 品牌 SVStudio）

用户拍板：选 A——把 CLI 收编为套件第一个"站在脊柱上的薄交付面"，并把项目品牌为
**SVStudio**。重构只是套件能力之一，套件整体品牌升格。

- **CLI 改走 SVStudio 脊柱**（`svstudio/cli.py`）：
  - `cmd_rename` / `cmd_extract` / `cmd_symbols` 现在统一调用 `SVStudio`
    （`rename` / `extract_variable` / `list_definitions`），不再各自 `new SVEngine()`。
  - 套件只产出**纯** `RenameResult`（不落盘）；CLI 仍负责 `apply` 落盘 + `HistoryStore`
    撤销记录——把"能力"与"交付面副作用"解耦。为此把落盘+记录逻辑抽成
    `svstudio/refactor.py:apply_rename_result()`，被 `rename_at` 与 CLI 共用。
  - `--backend` 透传：CLI 传 `backend=` 给 `SVStudio`，非空 `"auto"` 时由
    `StudioKernel(refactoring=EngineRefactoringAdapter(backend=...))` 装配。
  - 新增 `svstudio capabilities` 子命令：直接打印 `SVStudio.capabilities()`
    能力表，是"套件脊柱"最直观的对外展示。
- **品牌 SVStudio**（`pyproject.toml` / `requirements.txt`）：
  - 发行名 `name = "svstudio"`，描述/keywords 升格为"端到端 SV 开发套件"；
    import 包名仍保持 `svstudio`（保护 162 项测试不受影响）。
  - `[project.scripts]` 新增 `svstudio = "svstudio.cli:main"`，并保留
    旧 `svstudio` / `svls` / `svstudio-cloud-serve` 入口向后兼容。
  - `prog` 改为 `os.path.basename(sys.argv[0])`，`svstudio` 与 `svstudio`
    两个入口各自显示自己的名字。
- **出包**：`python -m build --no-isolation` 产出 `svstudio-0.1.0` 的 sdist/wheel，
  内含 `svstudio` 包（含 `web/`、`adapters/`、`extensions/` 等资源）。
- 验证：`tests/unit` 157 passed；`svstudio symbols` / `rename --dry-run` 实测
  正确改名并输出 diff；`svstudio capabilities` 正确列出能力表。
