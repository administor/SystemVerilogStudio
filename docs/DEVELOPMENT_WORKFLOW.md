# SVStudio 大型工程开发流程与持续集成（CI）

> 状态：2026-12-27 建立。目标是让每次提交都能在本地与 GitHub Actions 上得到
> **快速、一致、可复现**的反馈，并把 DDD/契约/测试/覆盖率/GUI/UVM/发布证据串成一条流水线。
>
> 配套文档：[ARCHITECTURE_GUIDELINES.md](ARCHITECTURE_GUIDELINES.md)（DDD + 设计模式默认准则）、
> [INTERFACES.md](INTERFACES.md)（契约真相源）、[ROADMAP.md](ROADMAP.md)、
> [CONTRIBUTING.md](../CONTRIBUTING.md)。

---

## 1. 流程总览

```
开发者本地                          GitHub PR / push                     GitHub Actions CI
──────────────                     ─────────────────                   ───────────────────
make bootstrap / hooks  ──►  分支 feat|fix|refactor|...  ──►  lint ─ contract ─ test (py3.11/3.13)
DDD 设计说明 + 契约先行          pre-commit 快检 (<15s)         windows-smoke ─ coverage(≥20%)
make lint/contract/test         PR 模板 + 评审                   gui-e2e (Chromium) ─ uvm-selftest
make ci-local / ci-full         ──► 合入 master（保护分支）       real-project-e2e ─ build-wheel ─► all-checks ✅
                                                                        │
                                                                        ▼ (tag v*)
                                                          build-exe(3 OS) + build-vsix + release
                                                                        │
                                                                        ▼
                                                        GitHub Release 资产（wheel/exe/vsix）
```

核心原则：

1. **Trunk-based + 小步 PR**：`master` 保持随时可发布；功能/修复走短生命周期分支 + PR；
   不直接 push `master`（通过分支保护强制）。
2. **Fast feedback first**：PR 上运行快速/中等闸门（lint、contract、test、coverage、GUI、UVM）；
   重性能/慢测/最低 Python 版本放到 nightly。
3. **本地与 CI 同构**：Makefile 目标与 `ci.yml` 的步骤一一对应；本地 `make ci-local` 通过后
   才推送，减少“CI 才红”。
4. **契约优先 + DDD 默认**：每次改动先想清边界/模型/模式（ARCHITECTURE_GUIDELINES §6），
   公共契约先改 `docs/INTERFACES.md` + 契约测试。
5. **证据化交付**：发布与重要变更必须有测试日志、覆盖率报告、自测结果、四证（standalone /
   tests / selftest / waveform / log）与 CHANGELOG 记录。

---

## 2. 分支、提交与 PR 规范

### 2.1 分支命名

| 类型 | 命名 | 示例 |
|---|---|---|
| 功能 | `feat/<area>-<summary>` | `feat/gui-regression-view` |
| 修复 | `fix/<area>-<summary>` | `fix/regress-stop-cancel` |
| 重构 | `refactor/<area>-<summary>` | `refactor/suite-use-case-extract` |
| 文档/流程 | `docs/<summary>` / `ci/<summary>` | `ci/add-nightly-workflow` |
| 发布 | 不建分支，打 tag `vX.Y.Z` | `v0.2.0` |

- 一个 PR 只做一件事；改动控制在可评审范围；避免“顺手重写整个模块”。
- 合并方式推荐 **Squash and merge**（保持 master 线性历史），PR 标题符合 Conventional Commits：
  `feat(ui): ...` / `fix(regress): ...` / `refactor(core): ...` / `test(...)` / `docs(...)` / `ci(...)`。

### 2.2 PR 必须包含

使用 `.github/PULL_REQUEST_TEMPLATE.md`，最少包含：

- **变更摘要**（用户可见行为）
- **DDD/设计说明**（用例、限界上下文、模型/端口/模式、分层依赖检查）
- **测试证据**（本地实际执行过的命令与结果，不只打勾）
- **契约/UI/文档**检查（`INTERFACES.md`、i18n en/de/zh、CHANGELOG、README）
- **风险与回滚**

### 2.3 分支保护（仓库设置，需管理员一次性配置）

仓库文件无法直接设置 GitHub 分支保护，请在 GitHub:
`Settings → Branches / Rulesets → New branch ruleset` 对 `master`（和 `main`）配置：

- Require a pull request before merging（至少 1 个 approving review，可单人项目先只要求 PR）
- Require status checks to pass：选择 **`all-checks`**（聚合 check，覆盖 lint/contract/test/
  windows-smoke/coverage/gui-e2e/uvm-selftest/real-project-e2e/build-wheel）
- Require branches to be up to date before merging
- Require linear history（配合 squash）
- Block force pushes / deletions
- 可选：Dismiss stale approvals；Require conversation resolution

> 注：`all-checks` 是单入口必需检查；新增/调整 CI job 时只需把新 job 加入 `all-checks.needs`，
> 分支保护无需反复改。

---

## 3. 本地开发环境与日常循环

### 3.1 一次性准备

前置：Python 3.10+、[uv](https://docs.astral.sh/uv/)、Node.js 20+（前端语法检查）、GNU make
（Windows 若 Git Bash 找不到 `make`，可将本机 Cygwin 的 `bin` 目录或 `make.exe` 所在目录加入 PATH，
或直接执行 Makefile 中对应命令）。

```bash
make bootstrap                              # uv sync --extra test --extra gui-test
uv run playwright install chromium          # GUI E2E 浏览器（首次）
make hooks                                  # git config core.hooksPath .githooks
```

`make hooks` 启用 `.githooks/`：
- `pre-commit`：提交前自动执行 `git diff --cached --check` + JS 语法检查 +
  `tests/contract` 契约测试（通常 < 15s）。
- `post-commit`：**每次提交后自动发布 + 冒烟**（`scripts/release_smoke.py --on-change`），
  重建独立 exe、原子替换 `dist/SystemVerilogStudio.exe` 并跑完整冒烟用例集。

紧急情况可 `git commit --no-verify` 跳过 pre-commit，或用
`SVSTUDIO_SKIP_RELEASE=1 git commit ...` 跳过 post-commit 发布，但 CI 仍会拦截。

### 3.1.1 每次改代码自动发布 + 冒烟（强制工作流）

`scripts/release_smoke.py` 是本地发布与冒烟的唯一入口，保证「改代码 → 发布 → 冒烟」不漏：

```bash
python scripts/release_smoke.py --check    # 0=已发布最新, 10=源码有变更
python scripts/release_smoke.py --on-change  # 有变更才重建+冒烟（hook / automation 使用）
python scripts/release_smoke.py --force    # 强制重建+冒烟（make release-smoke）
python scripts/release_smoke.py --no-build --quick  # 仅快速冒烟现有 dist exe
python scripts/release_smoke.py --watch    # 常驻监听源码，每次改动即发布+冒烟
```

脚本强制把 `TMP`/`TEMP`/`APPDATA` 指向项目内可写目录（Windows PyInstaller 单文件
启动时依赖 `%TEMP%` 解压，用系统受限 Temp 会直接报 `Could not create temporary
directory!` 且窗口版 exe 静默退出）。冒烟用例覆盖：bundle 内容、`--version`、
`--doctor`、**无参数双击启动**（HTTP 200 + 窗口分层降级）、`--no-window` 核心 API
与前端 JS 资源、前端 JS 语法、`tests/contract`。新 exe 全部 PASS 后才原子替换
`dist/SystemVerilogStudio.exe` 并复验发布副本；失败则保留旧 exe 与失败报告。

**发布前置 clean（自动）**：每次构建前先清掉旧临时文件——项目内 `.pytest-tmp*`、
`.pyinstaller-tmp`、根目录 `tmp*/sv*_*` 草稿、旧 `build/` 与
`packaging/pyinstaller/out/`，以及 `deliverables/` 下的可再生成 scratch
（`_pyi_tmp` / `_pw_tmp` / `_appdata` / 日期目录 `work/` / `_MEI*` 解包目录，每个约
100 MB）。`dist/` 发布 exe 与所有证据文件（json/log/vcd/svg/html/png/md）永不删除；
仍被进程占用的目录跳过并记入报告 `clean.failed`。PyInstaller 同时带 `--clean`。
需要跳过时加 `--no-clean`；清理结果写在报告的 `clean` 字段中。

报告：`deliverables/release-smoke/latest.json` + 时间戳副本。
除 git `post-commit` hook 外，WorkBuddy 定时任务每小时巡检一次未提交改动并触发
`--on-change`，确保「改了代码但还没提交」也会被发布与冒烟。

### 3.2 日常命令对照

| 目的 | 本地命令 | 对应 CI job / 说明 |
|---|---|---|
| 语法/静态快检 | `make lint` | `lint`：`node --check`（app.js / i18n.js / app-dock.js / extension.js）+ `compileall` |
| 公共契约 | `make contract` | `contract`：`pytest tests/contract`（契约真相源守门） |
| 全量测试 | `make test` | `test (py3.11/3.13)`：同 CI 过滤规则，输出 `reports/pytest.xml` |
| GUI 人机流 | `make gui-test` | `gui-e2e`：真实服务 + Chromium（`tests/gui`） |
| UI 截图检视 | `make ui-review`（`scripts/ui_review.py`） | 每次运行前自动清空 `deliverables/ui-review/`，抓取各界面截图 + 扁平 VSCode 主题审计（`report.json`），`tests/gui/test_vscode_theme.py` 同源 |
| 覆盖率 | `make coverage`（默认 `COVERAGE_MIN=20`） | `coverage`：`scripts/coverage_report.py --html --min 20` |
| 真实工程 E2E | `make e2e` | `real-project-e2e`：UART-UVM 编译/仿真/VCD/覆盖率 |
| 源码自测 | `make selftest` | `uvm-selftest` 的基础；本地快速确认编译/仿真/重构链路 |
| 批量回归 | `make regress ROOT=<proj> LIST=regress.list JOBS=4` | 手工/发布前；GUI 与 MCP 同源 |
| 性能基准 | `make benchmark` | 100k 行 SLA 门禁（nightly） |
| 快速 CI 对齐 | `make ci-local` | `lint + contract + test + selftest` |
| 完整 CI 对齐 | `make ci-full` | `ci-local + coverage + gui-test + benchmark` |
| 清理临时文件 | `python scripts/clean_temp.py --execute` | 保护证据文件与 `dist/`；`deliverables/` 下仅清 scratch（`_pyi_tmp`/`_pw_tmp`/`_appdata`/日期目录 `work/`/`_MEI*`） |

> `COVERAGE_MIN=0 make coverage` 可在需要基线报告时跳过门禁；默认 20 与 CI 一致。

### 3.3 开发循环（与 DDD 准则对齐）

1. 分支 → 读 `docs/ARCHITECTURE_GUIDELINES.md` + `docs/INTERFACES.md`。
2. 写 3–8 行设计说明（用例/上下文/模型/端口/最小模式集合）。
3. 契约变化先改文档 + `tests/contract/`。
4. 先写领域单元测试/契约测试 → 实现领域 → 应用服务 → 适配器 → 表现层。
5. 跑 `make lint && make contract && make test`；涉及 UI/仿真/AXI4 时跑
   `make gui-test` / `make selftest` / `make regress` / `scripts/release_selftest.py`。
6. 更新 `CHANGELOG.md`（用法变化同步 `README.md`），提交并推送分支，开 PR 等 CI。

---

## 4. GitHub Actions CI 流水线

工作流：[`.github/workflows/ci.yml`](../.github/workflows/ci.yml)；夜间：
[`.github/workflows/nightly.yml`](../.github/workflows/nightly.yml)。

### 4.1 触发与并发

- `push`：`master` / `main` / `v*` tag；`pull_request`：`master` / `main`；
  支持 `workflow_dispatch` 手动触发。
- `concurrency`：同一 ref 的 PR 新推送自动取消旧运行（节省 runner）；master/tag 不取消。
- 权限最小化：工作流默认 `contents: read`；只有 `release` job 在 tag 上申请 `contents: write`。
- `uv` 启用缓存（`uv.lock` 作为 cache key）；所有测试使用项目本地 `.pytest-tmp`。

### 4.2 Job 矩阵

| Job | 触发 | 内容 / 门禁 | 产物 |
|---|---|---|---|
| `lint` | 全部 | JS 语法（app/i18n/app-dock/extension）+ `python -m compileall` | — |
| `contract` | 全部 | `uv sync --extra test` + `pytest tests/contract` | — |
| `test (py3.11, py3.13)` | 全部 | 全量 pytest（排除 cloud/studio_main，过滤同 Makefile）+ `gui_shell` 桌面壳回归 | JUnit XML artifact |
| `windows-smoke` | 全部 | Windows 路径/编码/Cygwin 探测与工具链敏感测试子集（contract、settings、verilator_runtime、cli_regress、mcp_server、release_selftest_tool） | — |
| `coverage` | 全部 | `scripts/coverage_report.py --html --min 20` | `coverage-report` artifact（HTML/JSON） |
| `gui-e2e` | 全部 | Playwright Chromium + 真实 `svstudio web` 子进程跑 `tests/gui` | — |
| `uvm-selftest` | 全部 | 安装 Verilator/gcc/g++/make/z3，`SVSTUDIO_SELFTEST_UVM=1 python -m svstudio.selftest`（真实 UVM 编译仿真，timeout 60m） | — |
| `real-project-e2e` | 全部 | `scripts/real_project_e2e.py` 驱动真实 HTTP IDE 对内置 UART-UVM 工程做浏览/编译/仿真/VCD 波形渲染/覆盖率证据（≥2 独立来源）检查 | `real-project-e2e` artifact（JSON/日志/VCD） |
| `build-wheel` | 全部 | `uv build` | `svstudio-wheel` artifact |
| `build-exe` | tag `v*` | Ubuntu/Windows/macOS PyInstaller（`--extra gui --extra studio`） | 3 平台 artifact |
| `build-vsix` | tag `v*` | VS Code 扩展打包 | `.vsix` artifact |
| `all-checks` | 全部 | 聚合必需 job，任一非 success 即失败；用作分支保护唯一必需检查 | — |
| `release` | tag `v*` | 下载全部 artifact，`gh release create/upload` 发布 GitHub Release | GitHub Release 资产 |

`all-checks` 依赖：`lint, contract, test, windows-smoke, coverage, gui-e2e, uvm-selftest, real-project-e2e, build-wheel`。
（`build-exe`/`build-vsix` 仅 tag 运行，由 `release` 直接依赖并汇总其结果。）

### 4.3 夜间任务（nightly.yml）

- `schedule: 0 18 * * *`（UTC 18:00 = 北京时间 02:00）+ `workflow_dispatch`。
- `benchmark`：100k 行基准 + `--enforce-sla`，上传 `benchmark_report.{json,md}`。
- `slow-tests`：`tests/unit/test_perf.py` 慢测（`SVREFACTOR_PERF_LINES=40000`）。
- `python-floor`：Python 3.10 全量测试（pyproject 声明的最低版本兼容性）。

---

## 5. 质量闸门与覆盖率

| 闸门 | 阈值/要求 | 说明 |
|---|---|---|
| 语法 | 0 error | `make lint` / CI `lint` |
| 公共契约 | 全绿 | `docs/INTERFACES.md` ↔ `tests/contract/` 双向一致 |
| 全量测试 | 0 failed | py3.11 + py3.13；skips 需合理（环境缺失等） |
| Windows 敏感测试 | 0 failed | Windows runner 子集，防路径/编码回归 |
| 覆盖率 | ≥ **20%**（当前基线 21.6% 综合 / 26.1% 行覆盖，含 2226 分支） | `scripts/coverage_report.py --min 20`；输出 `deliverables/coverage/latest/` |
| GUI E2E | 全绿 | Playwright 真实浏览器 + 真实服务，`tests/gui` |
| UVM 自测 | ALL GREEN | 真实 Verilator + Accellera UVM 编译/仿真 |
| 性能基准（nightly） | SLA 全 PASS | ms/kLOC 预算见 `benchmarks/benchmark_sv.py` |
| 发布证据 | 四证 PASS | `scripts/verify_delivery.py`（standalone/tests/selftest/waveform/log） |

**覆盖率演进路线**：

1. 当前：硬门槛 **20%**，实测基线 21.61%（85 个文件，7657 statements，1997 行命中；
   分支 2226，139 命中）。门槛按真实基线设定，避免虚假门禁导致 CI 长期红。
2. 补充低覆盖核心模块测试（`webapp` 路由、`regress`、`cli`、`adapters`、`resources`）→
   将 `COVERAGE_MIN` 提到 **35%**。
3. 再补齐核心域（`engine/refactor/analysis/graph/recommend`）→ **55% / 70%**。
4. 不追求数字游戏：禁止用 `# pragma: no cover` 刷分；优先覆盖失败/取消/边界/Windows 路径分支。
   （前端 JS/CSS 不计入 Python 覆盖率，由 GUI E2E + 脚本检查覆盖。）

覆盖率报告查看：

```bash
make coverage
# 打开 deliverables/coverage/latest/html/index.html
# summary.json 供工具/CI 读取（percent_covered、files_lowest 等）
```

---

## 6. 发布流程（持续交付）

### 6.1 版本与标签

1. 更新版本（`scripts/bump_version.py`，同步 `pyproject.toml` / `svstudio/__init__.py` /
   README 等），更新 `CHANGELOG.md`，提交并合入 `master`。
2. 打 tag 并推送：
   ```bash
   git tag -a v0.2.0 -m "v0.2.0"
   git push origin v0.2.0
   ```
3. CI 在 tag 上自动执行：`all-checks` → `build-exe`（3 OS）+ `build-vsix` + `build-wheel`
   → `release` job 创建 GitHub Release 并上传全部资产。

### 6.2 发布前本地验证（必须）

```bash
# 1) 源码自测（可选 UVM：SVSTUDIO_SELFTEST_UVM=1）
python -m svstudio.selftest

# 2) 重建冻结 exe + 原子发布 + 冒烟用例集（推荐，自动隔离 TMP/TEMP）
python scripts/release_smoke.py --force

# 3) 四证交付闸门（standalone / tests / selftest / waveform / log）
python scripts/verify_delivery.py --out deliverables/software-company/<YYYY-MM-DD>

# 4) 冻结 exe 内置自检 + AXI4 发布版端到端（查看/编辑/编译/仿真/波形+日志/UI）
./dist/SystemVerilogStudio.exe --selftest
python scripts/release_selftest.py \
  --project <path-to-your-axi4-verification-project>
```

发布前清理：`python scripts/clean_temp.py --execute`（`release_smoke.py` 构建前已自动
执行同类 clean；保留证据文件、`dist/`、`.git/`、`svstudio/thirdparty/`）。

---

## 7. 如何扩展 CI / 新增检查

1. 本地先在 `Makefile` 加同名 target（保证可本地复现）。
2. 在 `.github/workflows/ci.yml` 增加 job（设置 `timeout-minutes`、最小权限、缓存）。
3. 若该检查必须阻断合并：加入 `all-checks.needs`，并更新本文档 §4.2 表格。
4. 更新 `.github/PULL_REQUEST_TEMPLATE.md` 的测试证据清单。
5. 本地验证 workflow YAML 语法（PyYAML）与 `make <target>` 可跑通；
   涉及复杂 workflow 时可用 `act` 或先建 PR 观察实际运行。

---

## 8. 常见 CI 失败排查

| 现象 | 常见原因 | 处理 |
|---|---|---|
| `lint` 失败 | 前端语法错误/缺分号；Python 语法错误 | 本地 `make lint`；检查 `node --check` 输出 |
| `contract` 失败 | 改了公共 API/文档未同步 | 更新 `docs/INTERFACES.md` 或 `tests/contract/test_interfaces.py`（先契约后实现） |
| `test` 失败（本地通过） | Python 3.13 差异、Temp 路径限制、跨平台路径大小写 | 用本地 `.pytest-tmp` 复现；看 JUnit artifact；检查 `normcase` |
| `windows-smoke` 失败 | Windows 路径/Cygwin/编码差异 | 本地 Windows 跑同一子集；检查 `encoding="utf-8", errors="replace"` |
| `coverage` 失败（<20%） | 新代码未覆盖/大量分支遗漏 | 本地 `make coverage` 看 `summary.json` 低覆盖文件；补行为测试 |
| `gui-e2e` 失败 | Chromium 未装、前端 JS 报错、选择器变更 | 本地 `make gui-test`；检查 console/pageerror 与 `i18n.js` 翻译 |
| `uvm-selftest` 失败/超时 | apt Verilator/z3 安装、UVM 编译超时 | 看 job 日志；本地 `SVSTUDIO_SELFTEST_UVM=1 python -m svstudio.selftest` |
| `release` 失败 | tag 格式/权限/artifact 缺失 | 确认 `v*` tag、`contents: write` 权限、上游 build job 全绿 |
| 流程卡住/队列旧运行 | 并发取消/runner 排队 | PR 重新 push 会自动取消旧运行；检查 concurrency 配置 |

---

## 9. 安全与合规约束

- GitHub Actions 权限默认只读；仅在 tag release job 授予 `contents: write`。
- 不外传仓库/用户数据；不在 workflow 中打印 secrets；第三方 EDA 工具只作为独立子进程调用
  （iverilog GPL / Verilator LGPL / GTKWave GPL），许可证合规见 `THIRD_PARTY_NOTICES.md`。
- 依赖变更通过 `uv.lock` 固化；`uv sync` 使用 lockfile（CI 若加 `--locked` 可进一步防漂移）。
- 生产/发布证据存于 `deliverables/`（本地/工作区，不入库）。

---

## 10. 流程自检清单（PR 作者 / 评审者）

- [ ] DDD 设计说明已写：用例、上下文、领域模型、端口/适配器、最小模式集合
- [ ] 依赖方向正确：领域纯逻辑；业务规则不在路由/前端；无新增全局可变状态
- [ ] 公共契约先改 `docs/INTERFACES.md` 且契约测试通过
- [ ] 本地 `make ci-local` 通过；涉及覆盖率/UI/性能按需跑 `make ci-full`
- [ ] PR CI 的 `all-checks` 全绿（含 windows-smoke、coverage≥20%、gui-e2e、uvm-selftest、real-project-e2e）
- [ ] 已更新 CHANGELOG/README；无占位/假实现/假取消；错误信息可行动
- [ ] 发布改动已按 §6 执行四证与 release_selftest
