---
name: systemverilog-studio
description: Work on the SystemVerilogStudio large verification IDE codebase (Python + vanilla JS, Verilator/UVM, PyInstaller exe, GitHub Actions CI). Use whenever the user asks to develop, debug, test, release, or extend SystemVerilogStudio / svstudio, or to run real SystemVerilog/UVM verification through it.
---

# SystemVerilogStudio — 大型工程开发 Skill

仓库：`C:\Users\AI\WorkBuddy\Claw\SystemVerilogStudio`（GitHub `administor/SystemVerilogStudio`，master）
Python 包名：`svstudio`；独立 exe：`dist/SystemVerilogStudio.exe`（约 40 MB，Python 3.10+，离线可用）。

## 1. 开工前必读（真相源）
| 文件 | 作用 |
|---|---|
| `CLAUDE.md` | 分层、命令、工程铁律、Claude Code skills/prompts/MCP 索引 |
| `docs/INTERFACES.md` | **冻结接口契约**（§12 多平台自足，§13 regress/MCP/coverage） |
| `docs/ARCHITECTURE_GUIDELINES.md` | 务实 DDD + 设计模式默认准则与 §7 评审清单 |
| `docs/DEVELOPMENT_WORKFLOW.md` | 分支/PR、本地循环、CI 矩阵、覆盖率阈值、发布流程 |
| `docs/INDEX.md` | 全部文档索引 |
| `README.md` / `CHANGELOG.md` / `THIRD_PARTY_NOTICES.md` | 用法、变更、第三方许可边界 |

## 2. 架构铁律（不可违反）
1. **组件仅经契约通信**：`svstudio/ports/` 冻结接口，变更先改 `docs/INTERFACES.md` + `tests/contract/`。
2. **可插拔/可扩展**：新工具经 `svstudio/adapters/` + `AdapterRegistry`（kind+name）自注册，由 `tools.toml` 的 `active` 切换；新命令/视图经 `ExtensionContext` / `extensions/`。**禁止在 webapp.py 硬写子进程**。
3. **真实探测**：adapter `is_available()` 必须真实探测，禁止恒真或静默替换后端。
4. **许可证边界**：iverilog(GPL-2.0)/Verilator(LGPL-3.0)/GTKWave(GPL) 仅独立子进程调用，绝不静态链接或随发行版分发二进制。
5. **依赖自包含**：源码/自测依赖归位 `svstudio/tools/<platform>/`（冻结后 `sys._MEIPASS/svstudio/`）；验收禁靠开发机全局 PATH 或硬编码绝对路径。
6. **DDD 分层**：domain 纯逻辑（engine/refactor/analysis/graph/recommend/waveform/coverage/regress），application 编排（`svstudio/suite.py`、`app.py`），ports+adapters 集成外部工具，presentation 保持薄（webapp/cli/server/web）。
7. **UI**：默认英文，支持 en/de/zh（`svstudio/web/i18n.js` + `UserSettings.language`），离线零外链，使用 `theme.css` design tokens。

## 3. 常用命令（项目根目录执行）
```bash
# 依赖（test + GUI + PyInstaller 一次装齐，否则 uv sync 会移除其他 extra）
uv sync --extra test --extra gui-test --extra studio

# 项目内 Temp（沙箱/Cygwin 环境必须；并行任务用不同 basetemp 目录）
export TMP="$PWD/.pytest-tmp" TEMP="$PWD/.pytest-tmp" APPDATA="$PWD/.pytest-tmp/appdata"

# 日常闸门
node --check svstudio/web/app.js && node --check svstudio/web/i18n.js
python -m pytest tests/contract -q --timeout=120
python -m pytest --ignore-glob="tests/unit/test_cloud_*.py" \
  --basetemp=.pytest-tmp -o tmp_path_retention_policy=all \
  --timeout=120 -k "not studio_main" -q
python scripts/coverage_report.py --html --min 20      # 当前基线 21.6%，CI 门禁 20%
make ci-local                                           # lint + contract + test + selftest
make e2e                                                # 真实 UART-UVM 工程：编译/仿真/VCD/覆盖率
python -m svstudio.selftest                             # 源码端到端自测
python scripts/verify_delivery.py --out deliverables/software-company/<YYYY-MM-DD>  # 五证闸门

# 重建独立 exe（每次改代码后必须重生成）
TMP="$PWD/.pyinstaller-tmp" TEMP="$PWD/.pyinstaller-tmp" \
  python -m PyInstaller packaging/pyinstaller/studio.spec --noconfirm --distpath packaging/pyinstaller/out
cp packaging/pyinstaller/out/SystemVerilogStudio.exe dist/SystemVerilogStudio.exe
./dist/SystemVerilogStudio.exe --version && ./dist/SystemVerilogStudio.exe --doctor

# 对外部真实验证工程做 E2E（避开沙箱写限制时先复制到工作区内）
python scripts/real_project_e2e.py --project <project-root> --in-place \
  --tests base_test,burst_write_test --report deliverables/real-project-e2e.json
```

## 4. MCP 工具（stdio server `scripts/svstudio_mcp_server.py`）
WorkBuddy 侧配置在 `~/.workbuddy/mcp.json`，Claude Code 侧在项目 `.mcp.json`。
10 个稳定工具：`svstudio_capabilities`、`svstudio_project_analysis`、`svstudio_list_sources`、
`svstudio_search`、`svstudio_discover_tests`、`svstudio_compile`、`svstudio_simulate`、
`svstudio_run_regression`、`svstudio_coverage`、`svstudio_release_selftest`。

## 5. CI 与交付
- `.github/workflows/ci.yml`：`lint`、`contract`、`test(py3.11/3.13)`、`windows-smoke`、
  `coverage(≥20%)`、`gui-e2e`、`uvm-selftest`、`real-project-e2e`、`build-wheel` → 聚合 `all-checks`。
- `nightly.yml`：100k 行性能基准、慢测、Python 3.10 兼容。
- 标签 `v*`：三平台 `build-exe` + `build-vsix` + `release`。
- 五证交付：`standalone / tests / selftest / VCD waveform / simulation log`，全部 PASS 才算完成。
- 提交信息用英文，身份 `Simon <1470240938@qq.com>`；只提交必要源码，禁止临时产物/大 blob/gitlink。

## 6. UVM on Verilator 关键坑
- DPI-C 必带 `<uvm_home>/src/dpi/uvm_dpi.cc` + `--vpi` + `-CFLAGS "-DVERILATOR -DDPI_DLLISPEC= -DPLI_DLLISPEC= -I..."`。
- 受约束随机化必须有外部 `z3`（Windows 需 `stdbuf -o0 ... | sed -u 's/\r$//'` wrapper），否则静默卡死。
- `+UVM_TESTNAME=<name>` 由 `uvm_test`/`test` 注入；判定只看 `--- UVM Report Summary ---` 且 `UVM_ERROR/UVM_FATAL` 均为 0，禁止 `"UVM" in log`。
- Verilator 5.x `--main --trace` **不会自动打开 VCD**，测试平台需要 `$dumpfile`/`$dumpvars`（内置 `uart_uvm` 用 `` `ifdef SVSTUDIO_WAVEFORM `` 宏保护）。
- Windows/Cygwin 大工程用两阶段构建（`gen_dir` + `makefile` + `make_skip_deps`），冷编 UVM 约 1–1.5h。

## 7. 提示词模板
`.workbuddy/prompts/`（WorkBuddy）与 `.claude/commands/`（Claude Code）：
`/feature`、`/design-review`、`/coverage`、`/regression`、`/release`、`/ui-review`。
