# SystemVerilogStudio — Claude Code project guide

SystemVerilogStudio is a large Python + vanilla-JS SystemVerilog IDE/refactoring suite
(package name `svstudio`). It has multiple delivery surfaces: CLI, LSP (`svls`), Web IDE
(`svstudio web`), native desktop (`svstudio gui` / frozen `dist/SystemVerilogStudio.exe`),
and a frozen cloud gateway. The repo is developed with AI assistance — see `LICENSE` and
`THIRD_PARTY_NOTICES.md`.

## Quick orientation

- **Entry points**: `svstudio/cli.py` (`SystemVerilogStudio`), `svstudio/webapp.py` (HTTP
  API + static web UI), `svstudio/server.py` (LSP), `packaging/pyinstaller/studio_main.py`
  (frozen exe), `svstudio/app.py` (`StudioApp` composition root).
- **Architecture layers** (keep them clean):
  - `svstudio/ports/` — frozen interfaces (language, project, refactoring, collaboration, eventbus).
  - `svstudio/core/`, `svstudio/engine.py`, `symbols.py`, `analysis.py`, `graph.py`,
    `recommend.py`, `refactor.py`, `index.py`, `diagnostics.py`, `regress.py` — pure logic.
  - `svstudio/adapters/` — tool adapters (simulator/lint/format/waveform) via Registry;
    external binaries are spawned as independent subprocesses only.
  - `svstudio/extensions/` — first-party plugin extensions (AI chat, refactor).
  - `svstudio/web/` — offline frontend: `index.html`, `app.js`, `styles.css`, `theme.css`,
    `app-dock.js`, `dock.css`, `i18n.js`, vendored Monaco/vis-network/codicons.
- **Single source of truth docs**: `docs/INTERFACES.md` (contracts), `docs/ARCHITECTURE.md`,
  `docs/ROADMAP.md`, `docs/INDEX.md`, `CHANGELOG.md`, `README.md`.
- **Self-test projects**: `packaging/demo/` (tiny smoke project);
  external AXI4 UVM project (pass your local path to `scripts/real_project_e2e.py`
  or `scripts/release_selftest.py`); bundled UART-UVM fixture at
  `svstudio/selftest/fixtures/uart_uvm` (used by CI `real-project-e2e`).

## Common commands

```bash
# tests (project-local temp; mirrors CI)
export TMP="$(pwd)/.pytest-tmp" TEMP="$(pwd)/.pytest-tmp"
python -m pytest --ignore-glob="tests/unit/test_cloud_*.py" \
  --basetemp=.pytest-tmp -o tmp_path_retention_policy=all \
  --timeout=120 -k "not studio_main" -q

# frontend lint
node --check svstudio/web/app.js && node --check svstudio/web/i18n.js

# selftest (source) / delivery gate
python -m svstudio.selftest
python scripts/verify_delivery.py --out deliverables/software-company/2026-12-26

# coverage (gate 20%, matches CI; requires pytest-cov)
python scripts/coverage_report.py --html --min 20

# batch test-case regression (CLI)
SystemVerilogStudio regress --root <project> --list regress.list --jobs 4 --timeout 600 --gate 1.0 --report regress_report.html

# frozen exe build + release checks
TMP="$(pwd)/.pyinstaller-tmp" TEMP="$(pwd)/.pyinstaller-tmp" \
  python -m PyInstaller packaging/pyinstaller/studio.spec --noconfirm --distpath packaging/pyinstaller/out
cp packaging/pyinstaller/out/SystemVerilogStudio.exe dist/SystemVerilogStudio.exe
python scripts/release_selftest.py --project <path-to-your-axi4-verification-project>
make e2e   # bundled UART-UVM real-project E2E (compile/simulate/VCD/coverage)
```

## Project skills & slash commands

Project skills live in `.claude/skills/` and are auto-discovered:

| Skill | Use for |
|---|---|
| `svstudio-ddd-patterns` | **Default**: DDD modeling, bounded contexts, design-pattern selection and review |
| `svstudio-feature-dev` | Adding/fixing features with DDD + contract-first discipline, tests, docs |
| `svstudio-ui-ux` | UI/UX redesign, visual polish, accessibility, i18n (en default, de/zh) |
| `svstudio-test-coverage` | Measuring and raising pytest coverage, writing gap tests |
| `svstudio-regression` | Batch test-case regression, regress.list, reports, AXI4 UVM self-test |
| `svstudio-release` | Building/verifying the frozen release exe and delivery evidence |

Explicit prompt templates are in `.claude/commands/`:
`/ui-review`, `/feature`, `/design-review`, `/coverage`, `/regression`, `/release`.

## MCP servers (`.mcp.json`)

- **`svstudio`** (custom stdio server, `scripts/svstudio_mcp_server.py`): exposes project
  analysis, source listing/search, compile/simulate, batch regression and coverage tools
  directly to Claude. Run `python scripts/svstudio_mcp_server.py --help` for a tool list.
- **`playwright`** (`npx -y @playwright/mcp@latest --headless --isolated`): real-browser
  automation for UI screenshots/accessibility checks and end-to-end flows. Requires
  network on first use (npx download) and Chromium (`playwright install chromium`).

Restart the Claude Code session (or approve the project MCP servers) after changing
`.mcp.json`.

## DDD & design patterns (mandatory default for every code change)

**Every feature, bug fix, refactor and review must apply the project's DDD + design-pattern
guidelines by default**: full guide in `docs/ARCHITECTURE_GUIDELINES.md`, supporting skill
`svstudio-ddd-patterns`. Do not wait to be asked — treat this as the baseline workflow.

1. **Ubiquitous language**: use the shared terms in the guideline glossary (Project,
   ProjectConfig, Target, ToolResult, Job, TestCase/TestResult/Gate, Pane, ...) in code,
   tests, docs and UI; register new domain terms before introducing near-synonyms.
2. **Bounded contexts & dependency direction**: keep pure domain logic (refactoring,
   analysis/graph/recommend, diagnostics, regression policy, waveform) free of HTTP,
   subprocess, SQLite, filesystem/UI concerns; orchestrate via application services
   (`SVStudio` / `StudioApp`); integrate tools/storage through ports + adapters;
   presentation (`webapp.py`, `cli.py`, `server.py`, `desktop.py`, `svstudio/web/*`) stays thin.
3. **Tactical DDD**: immutable value objects for options/spans/diagnostics; aggregates own
   invariants; stateless domain services for computations; repositories/ports for persistence;
   ACL adapters translate external tool output into `ToolResult`/domain DTOs; no new global
   mutable state or implicit singletons.
4. **Patterns when they earn their place**: reuse existing Ports & Adapters, Strategy,
   Adapter, Registry+Factory, Facade, Composition Root/DI, Repository, Value Object/DTO,
   Command+Memento, Observer/EventBus, State/Job and Policy patterns; apply Rule of Three,
   composition over inheritance, no pattern for pattern's sake, no God class / anemic domain
   / leaky abstraction.
5. **Workflow**: clarify use case + bounded context → model values/entities/services/ports →
   update `docs/INTERFACES.md` if public contract changes → choose the minimal pattern set →
   implement domain tests → application/adapters → presentation → full verification.
6. **Jobs**: compile/simulate/regression/coverage long-running work must be an application
   `Job` with explicit state (`queued/running/done/cancelled/error`), progress and **real
   cancellation** — never a fake “stop” that only flags after completion. Business rules
   never live in HTTP routes or frontend JS.
7. **Definition of done**: pass the review checklist in
   `docs/ARCHITECTURE_GUIDELINES.md §7` (layer purity, DTO boundaries, no new global state,
   contract tests, honest errors, no placeholders) in addition to tests and delivery gates.

## Engineering rules (do not violate)

0. **DDD + design patterns by default**: see the section above and
   `docs/ARCHITECTURE_GUIDELINES.md`; every new feature/refactor starts with context/model
   and ends with the §7 review checklist.
1. **Contract-first**: update `docs/INTERFACES.md` before changing a frozen public API.
2. **Truthful probes**: every adapter's `is_available()` must really probe; no hardcoded
   True / silently substituted tool.
3. **External tools only as subprocesses** (iverilog GPL, Verilator LGPL, GTKWave GPL).
4. **Stdlib-first** for web backend / waveform renderer / frozen entrypoint where possible.
5. **Windows paths**: normalize with `normcase`/`norm_path`; subprocess decoding must use
   `encoding="utf-8", errors="replace"` (UVM logs contain non-GBK bytes).
6. **Frozen exe packaging** (`packaging/pyinstaller/studio.spec`):
   - do **not** let PyInstaller hoist `cygwin1.dll`/`cygiconv-2.dll`/`cygintl-8.dll` to the
     `_MEIPASS` root (the adapter must load the host Cygwin runtime, else root is wrong
     and `system(make)`/popen fails with 127);
   - Windows release exe uses the console subsystem so Cygwin toolchains can spawn;
   - bundled `z3` wrapper (`svstudio/vendor/z3/z3`) is mirrored to
     `%LOCALAPPDATA%/svstudio/z3-runtime` and only exported as `VERILATOR_SOLVER` for
     simulation runs (never baked into generated makefiles);
   - `sim_params.verilator_root` pins `VERILATOR_ROOT` for stable two-phase builds.
7. **UI**: default language **English**; support **English / Deutsch / 中文** via
   `svstudio/web/i18n.js` + `UserSettings.language` (default `"en"`). Every new visible
   string must be translated in all three languages (except user code/logs, which use
   `data-no-i18n`). Use design tokens in `theme.css`; keep offline (no CDN/external URLs).
8. **Large builds**: for UVM projects configure `sim_params`: `gen_dir`, `makefile`,
   `make_skip_deps`, `verilator_root`, `uvm_home`, `top`, `filelist`. Never re-run a full
   Verilator C++ compile unnecessarily; use the two-phase cache (`_build_signature` /
   `.svstudio_build_stamp.json`).
9. **Cleanup**: never delete `deliverables/` evidence files, `.git/`,
   `svstudio/thirdparty/`, or `dist/`; use `python scripts/clean_temp.py --execute`
   for temp artifacts. `scripts/release_smoke.py` automatically runs the same
   pre-release clean (`--no-clean` to skip) and passes `--clean` to PyInstaller;
   regenerable scratch inside `deliverables/` (`_pyi_tmp`, `_pw_tmp`, `_appdata`,
   dated `work/`, `_MEI*` unpack dirs) is removed while evidence files stay.
10. **Git**: commit/push only when the user asks. Keep `CHANGELOG.md` updated for
    user-visible changes; update `README.md` when usage changes.
