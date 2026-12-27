---
name: svstudio-test-coverage
description: Measure and raise Python test coverage for SystemVerilogStudio (pytest-cov/coverage), produce HTML/JSON reports and add non-gaming tests for uncovered branches.
---

# SVStudio test coverage

Use this when the user asks for test coverage, coverage gates, or quality dashboards.

## Tooling

- `pytest-cov` (declared in `pyproject.toml` optional dependency `test`) + `coverage` config
  in `pyproject.toml` (`[tool.coverage.run]`, `[tool.coverage.report]`).
- Report runner: `scripts/coverage_report.py`.
  ```bash
  # install once in the project venv
  uv pip install pytest-cov
  # full suite coverage (default mirrors CI excludes: no cloud tests, no studio_main)
  python scripts/coverage_report.py --html
  # focused subset during development
  python scripts/coverage_report.py --pytest-args "tests/unit tests/contract" --html
  # enforce a threshold (fails non-zero if below)
  python scripts/coverage_report.py --min 60
  ```
- Outputs go under `deliverables/coverage/latest/` (gitignored): `coverage.json`,
  `summary.json`, `html/index.html`, terminal `term-missing`.
- Encoding/temp: the runner sets `TMP`/`TEMP` to `.pytest-tmp` and uses
  `--basetemp=.pytest-tmp`, matching CI.

## What is covered / excluded

- Source = `svstudio`; omit vendored/generated trees
  (`svstudio/thirdparty`, `svstudio/selftest/uvm`, `svstudio/selftest/fixtures`,
  `svstudio/tools`, `svstudio/web/vendor`).
- Default pytest filter matches `Makefile`/CI: ignore `tests/unit/test_cloud_*.py`,
  `-k "not studio_main"`, `--timeout=120`. Use `--include-cloud` only if cloud deps are
  installed.
- Do not count frontend JS/CSS in Python coverage; UI behavior is covered by
  `tests/gui/` + Playwright acceptance.

## Workflow to raise coverage

1. Run `python scripts/coverage_report.py --html` and inspect `summary.json`
   (`totals.percent_covered`, `files` sorted by `missing_lines`).
2. Pick the lowest-coverage **meaningful** modules (webapp routes, adapters, refactor,
   bundle, resources, recommend, wave/regress) — skip dead legacy branches.
3. For each module write tests that assert **behavior**, not implementation details:
   success path, error path, boundary/Windows-path case, and one regression test for the
   fix. Use existing fixtures (`tests/conftest.py`, `tmp_path`, monkeypatch).
4. Re-run focused subset, then full suite + `scripts/verify_delivery.py` before claiming
   done. Never add `# pragma: no cover` just to raise the number.
5. Report baseline → after numbers and list files improved.

## Suggested milestones (progressive, no sudden gate)

- Baseline recorded and visible in CI artifact (threshold 0 initially).
- ≥ 60% line coverage on core (`engine/refactor/symbols/analysis/graph/recommend/regress`).
- ≥ 70% overall; wire `--min` into CI once stable.
- Add coverage panel/dashboard to Studio UI (Regression/Coverage view) if requested.

## MCP shortcut

The `svstudio` MCP server exposes `svstudio_coverage` → runs
`scripts/coverage_report.py --json` (or uses direct args) and returns the parsed
`summary.json`, so the agent can inspect coverage without scraping terminal output.
