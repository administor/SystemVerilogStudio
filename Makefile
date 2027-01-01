# SVStudio — local development + CI parity (L4)
# One-click developer loops and release engineering. Recipes run with
# TMP/TEMP pointed at a project-local dir so the test suite never touches the
# (often restricted) system Temp.
#
# Directory contract (keep these three SEPARATE — do not merge):
#   dist/         published executables only        (make release / make exe)
#   build/        transient compile intermediates   (auto-wiped by clean)
#   deliverables/ acceptance evidence: smoke reports,
#                 ui-review screenshots, e2e json   (protected by clean_temp)
# Temp dirs (.pytest-tmp*, .ui-tmp*, .pyinstaller-tmp, tmp_*, __pycache__,
# playwright-artifacts-*, _MEI*, .release-smoke-backup, reports/) are all
# wiped by `make clean` (scripts/clean_temp.py knows the full list).
#
# Default SystemVerilog simulator: VERILATOR (svstudio/adapters/tools.toml
# [simulator] active = "verilator"; wave viewer gtkwave adapter remains the
# in-app VCD renderer). To switch: edit tools.toml or --tools-toml.
#
# Quick start:
#   make bootstrap && make hooks
#   make lint && make contract && make test
#   make ci-local        # fast CI parity (lint + contract + test + selftest)
#   make ci-full         # ci-local + coverage gate + GUI E2E + benchmark
#   make release         # rebuild exe + publish dist/ + full smoke suite
#   make source-dist     # zip the tracked source tree into dist/
#   make clean           # wipe temp/build/reports, KEEP dist/
#   make clean-all       # clean + also remove dist/

PY ?= uv run python
UV ?= uv
COVERAGE_MIN ?= 20

export TMP := $(CURDIR)/.pytest-tmp
export TEMP := $(CURDIR)/.pytest-tmp

.PHONY: help bootstrap lint test contract gui-test coverage selftest regress \
	benchmark wheel exe vsix hooks e2e ci-local ci-full ui-review \
	release release-smoke release-smoke-check release-smoke-watch \
	source-dist clean clean-all

help:
	@echo "SVStudio make targets (default simulator: VERILATOR)"
	@echo "Targets:"
	@echo "  bootstrap   install dev/test/GUI deps via uv sync"
	@echo "  hooks       enable .githooks/pre-commit (contract + syntax)"
	@echo "  lint        node syntax checks + python compileall"
	@echo "  contract    public API contract tests (fast, contract-first gate)"
	@echo "  test        full pytest suite (same filters as CI)"
	@echo "  gui-test    Playwright GUI/human-flow tests (tests/gui)"
	@echo "  ui-review   wipe + capture UI review screenshots (deliverables/ui-review)"
	@echo "  coverage    pytest coverage + HTML report (gate: COVERAGE_MIN=$(COVERAGE_MIN))"
	@echo "  e2e         real verification-project E2E (UART-UVM via HTTP IDE backend)"
	@echo "  selftest    source-mode end-to-end selftest (compile/simulate/refactor)"
	@echo "  regress     batch regression: ROOT=<project> LIST=regress.list JOBS=4"
	@echo "  benchmark   100k-line perf benchmark with SLA gate"
	@echo "  wheel       build python wheel (uv build)"
	@echo "  exe         build exe into packaging/pyinstaller/out (not published)"
	@echo "  release     clean temp + rebuild + publish dist/ + smoke suite (7 checks)"
	@echo "  source-dist zip tracked sources into dist/SVStudio-src-<sha>.zip"
	@echo "  clean       wipe temp dirs + build/ + reports/ (keeps dist/ + evidence)"
	@echo "  clean-all   clean AND remove dist/ (published exe)"
	@echo "  ci-local    fast CI parity (lint + contract + test + selftest)"
	@echo "  ci-full     ci-local + coverage + gui-test + benchmark"

bootstrap:
	$(UV) sync --extra test --extra gui-test
	@echo "Next: $(UV) run playwright install chromium  # GUI e2e browser"
	@echo "      make hooks                             # enable pre-commit hook"

hooks:
	git config core.hooksPath .githooks
	-chmod +x .githooks/pre-commit 2>/dev/null || true
	@echo "Git hooks enabled from .githooks/"

lint:
	node --check svstudio/web/app.js
	node --check svstudio/web/i18n.js
	node --check svstudio/web/app-dock.js
	node --check packaging/vscode-extension/extension.js
	$(PY) -m compileall -q svstudio scripts tests

contract:
	$(PY) -m pytest tests/contract -q --timeout=120

test:
	mkdir -p reports
	$(PY) -m pytest --ignore-glob="tests/unit/test_cloud_*.py" \
		--basetemp=.pytest-tmp/bt -o tmp_path_retention_policy=all \
		--timeout=120 -k "not studio_main" -q \
		--junitxml=reports/pytest.xml

gui-test:
	$(PY) -m pytest tests/gui -q --basetemp=.pytest-tmp/bt \
		-o tmp_path_retention_policy=all --timeout=120

# UI screenshot review: wipes deliverables/ui-review/, captures every
# workbench state + flat VS Code theme audit (report.json). Needs Chromium.
ui-review:
	$(PY) scripts/ui_review.py

coverage:
	$(PY) scripts/coverage_report.py --html --min $(COVERAGE_MIN)

# Real verification-project E2E: compile/simulate/VCD/coverage on bundled UART-UVM.
# Runs on the DEFAULT simulator (verilator, see tools.toml [simulator]).
e2e:
	$(PY) scripts/real_project_e2e.py \
		--project svstudio/selftest/fixtures/uart_uvm \
		--descriptor .svproject.verilator.json \
		--in-place --tests uart_directed_test \
		--compile-opts '{"trace": true, "coverage": true, "timing": true, "verilator_defines": ["SVSTUDIO_WAVEFORM"]}' \
		--report deliverables/real-project-e2e.json

selftest:
	$(PY) -m svstudio.selftest

# Batch test-case regression: make regress ROOT=<project> LIST=regress.list JOBS=4
ROOT ?= packaging/demo
LIST ?= regress.list
JOBS ?= 4
regress:
	$(PY) -m svstudio.cli regress --root "$(ROOT)" --list "$(LIST)" --jobs $(JOBS)

benchmark:
	$(PY) benchmarks/benchmark_sv.py --lines 100000 --files 20 --enforce-sla

wheel:
	$(UV) build

exe:
	python -m PyInstaller packaging/pyinstaller/studio.spec \
		--noconfirm --distpath packaging/pyinstaller/out

vsix:
	cd packaging/vscode-extension && npm install && npx --yes @vscode/vsce package

# Automated release + smoke suite (the one true "ship it" target). Every code
# change must produce a freshly built, verified dist/SystemVerilogStudio.exe.
release: release-smoke

release-smoke:
	python scripts/release_smoke.py --force

release-smoke-check:
	python scripts/release_smoke.py --check

release-smoke-watch:
	python scripts/release_smoke.py --watch

# Publish the SOURCE tree: a zip of exactly what git tracks (no temps, no
# build output, no .venv). Lands in dist/ beside the exe.
source-dist:
	mkdir -p dist
	git archive --worktree-attributes --format=zip --prefix=SVStudio-src/ \
		-o "dist/SVStudio-src-$$(git rev-parse --short HEAD).zip" HEAD
	@echo "source zip written to dist/"

# Fast local parity with the PR CI pipeline (see docs/DEVELOPMENT_WORKFLOW.md).
ci-local: lint contract test selftest
	@echo "Local CI (fast) complete: lint + contract + test + selftest PASS"

# Heavier gates matching coverage/GUI/benchmark jobs in CI + nightly.
ci-full: ci-local coverage gui-test benchmark
	@echo "Local CI (full) complete: fast gates + coverage + GUI + benchmark PASS"

# Wipe every regenerable artifact: temp dirs, __pycache__, build/, reports/,
# stale release backups. dist/ (published exe) and deliverables/ (evidence)
# are KEPT — use clean-all for a full scrub.
clean:
	$(PY) scripts/clean_temp.py --execute
	rm -rf reports

clean-all: clean
	rm -rf dist
	@echo "dist/ removed (rebuild with: make release)"
