---
name: svstudio-feature-dev
description: Develop or fix a SystemVerilogStudio feature end-to-end using DDD principles, design patterns, the repo's port/adapter architecture, contract-first docs, tests and i18n rules.
---

# SVStudio feature development

Use this when adding/fixing a functional capability in SystemVerilogStudio (CLI, web API,
frontend, adapters, extensions, cloud seams, packaging). **DDD + design patterns are the
default way of working — see `docs/ARCHITECTURE_GUIDELINES.md` and `svstudio-ddd-patterns`.**

## 1. Orient (always)

1. Run `git status --short` and `git log --oneline -3`; do not overwrite unrelated work.
2. Read `docs/ARCHITECTURE_GUIDELINES.md`, the relevant section of `docs/INTERFACES.md`
   (contract source of truth) and `docs/ARCHITECTURE.md` / `docs/ROADMAP.md` §0.
3. Find the right bounded context / layer:
   - pure domain logic → `svstudio/{engine,symbols,analysis,graph,recommend,refactor,index,diagnostics,regress,waveform}.py`, `svstudio/core/`
   - frozen ports → `svstudio/ports/`
   - tool integration (ACL adapters) → `svstudio/adapters/` (+ `adapters/tools.toml` config)
   - application services / composition root → `svstudio/suite.py` (`SVStudio`), `svstudio/app.py` (`StudioApp`)
   - delivery surfaces → `webapp.py` (HTTP), `server.py` (LSP), `cli.py`, `desktop.py`
   - frontend → `svstudio/web/` (`app.js`, `index.html`, `theme.css`, `i18n.js`)
   - frozen entry → `packaging/pyinstaller/studio_main.py` + `studio.spec`
4. Identify regex vs parser-tree editing: refactors MUST use tree-sitter node spans, never
   string replace (wrong-token/substring safety is a core promise).

## 2. Domain model + patterns first (mandatory, DDD default)

Before coding, write a short design note (3–8 lines in your working notes / final report):

1. **Use case & bounded context**: which context owns it (refactoring/language, analysis,
   project/config, verification/toolchain, application orchestration, extension platform,
   collaboration/cloud, delivery)? What is the ubiquitous-language name?
2. **Model**: which value objects (immutable dataclasses), entities/aggregates (invariants),
   domain services (pure computations), and DTOs at boundaries are involved? New terms go
   into `docs/ARCHITECTURE_GUIDELINES.md` §2.1 / `docs/INTERFACES.md` first.
3. **Ports & adapters**: what external I/O/tool/storage exists? Define/reuse a port and put
   translation in an adapter (ACL); never put `subprocess`/HTTP/SQLite in domain code.
4. **Layer placement**: domain rules stay pure; use case orchestration belongs in
   `SVStudio`/`StudioApp` (or a new application service), not in `webapp.py` routes,
   CLI `cmd_*`, adapters, or `app.js`.
5. **Pattern selection** (choose the minimum that earns its keep):
   - variation across tools/modes → Strategy + Adapter + Registry/Factory
   - stable use-case entry → Facade (`SVStudio`) with Composition Root injection (`StudioApp`)
   - persistence → Repository over a port; boundary data → Value Object/DTO
   - undo/snapshot → Command + Memento / existing `HistoryStore`
   - cross-module notifications → existing `EventBus` port only if truly decoupled
   - long tasks → application `Job` with state machine + real cancellation + progress API
   - rules/thresholds → pure Policy/Rule functions/registry
   Avoid: God class, anemic domain with rules in handlers/frontend, new global mutable state,
   service locator, single-implementation over-abstraction, leaking tool output/internal
   objects across boundaries.
6. **Adapters must be truthful**: `is_available()` really probes; external binaries are
   independent subprocesses; return `ToolResult` with honest `runnable`/stages/diagnostics
   (no silent substitution).

## 3. Contract first

- If a public API, route, config key, event, or adapter contract changes, update
  `docs/INTERFACES.md` first; add/extend a contract test in `tests/contract/`.
- Keep `StudioApp` as the composition root; web/CLI/desktop/LSP must share `SVStudio`
  and the same adapter instances from tools.toml.
- Prefer small cohesive classes and explicit typed dataclasses/ports over ad-hoc dicts;
  keep DTO conversion at boundaries (HTTP/CLI/LSP/frontend payloads).

## 4. Test-driven loop

1. Write focused domain unit tests first (no I/O, fast), then contract/adapter/integration
   tests as appropriate (see guideline §6 step 6).
2. Implement in the smallest correct change following the layer/pattern plan.
3. Run focused tests with project-local temp:
   ```bash
   export TMP="$(pwd)/.pytest-tmp" TEMP="$(pwd)/.pytest-tmp"
   python -m pytest <focused paths> -q --basetemp=.pytest-tmp -o tmp_path_retention_policy=all --timeout=120
   ```
4. Run `node --check svstudio/web/app.js svstudio/web/i18n.js` if frontend touched.
5. Before finishing run the full suite (see `CLAUDE.md` common commands) and
   `python -m svstudio.selftest`. For release-visible features run
   `python scripts/verify_delivery.py` (and rebuild exe + `release_selftest.py` if frozen
   behavior changed).

## 5. Windows / subprocess / frozen pitfalls

- Normalize paths with `norm_path`/`os.path.normcase`; never compare raw drive-letter case.
- `subprocess.run` with text output must pass `encoding="utf-8", errors="replace"`.
- Tool subprocess env goes through `VerilatorRuntimeMixin._verilator_env` / `sanitized_env`.
- Do not leak module-level state across tests (e.g. `StudioApp.shutdown()` must release
  `_webapp._SUITE_FACTORY`).
- For large UVM builds use two-phase incremental compile (`gen_dir`, `makefile`,
  `make_skip_deps`, `verilator_root`) and the content-signature build cache.
- If changing frozen behavior, rebuild the exe and run `scripts/release_selftest.py`.

## 6. Docs & hygiene

- Update `CHANGELOG.md` (under `[Unreleased]`) and `README.md` when usage changes.
- Keep every new UI string translated in `en` (default), `de`, `zh` (see `svstudio-ui-ux`);
  frontend is presentation only — call backend use cases, don't duplicate business rules.
- Run `python scripts/clean_temp.py` (dry-run) before large commits; never delete
  `deliverables/`, `.git/`, `svstudio/thirdparty/`.
- Do not commit/push unless the user asks.

## Definition of done

- [ ] DDD design note: context/terms, model, ports/adapters, patterns, layer placement
- [ ] Review checklist `docs/ARCHITECTURE_GUIDELINES.md §7` passes (pure domain, thin
      presentation, DTO boundaries, no new global state, no over-abstraction)
- [ ] Contract/interface docs updated if public behavior changed; contract tests pass
- [ ] Focused + full pytest pass; `node --check` passes; i18n en/de/zh complete
- [ ] Selftest / delivery gate pass for release-affecting changes
- [ ] No placeholders/alerts/stubs/fake buttons; errors actionable; long tasks cancellable
- [ ] CHANGELOG/README updated; no stray temp files; clean `git diff`
