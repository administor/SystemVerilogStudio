# SVStudio — local development + CI parity (L4)
# One-click developer loops and release engineering. Recipes run with
# TMP/TEMP pointed at a project-local dir so the test suite never touches the
# (often restricted) system Temp.
#
# Quick start:
#   make bootstrap && make hooks
#   make lint && make contract && make test
#   make ci-local        # fast CI parity (lint + contract + test + selftest)
#   make ci-full         # ci-local + coverage gate + GUI E2E + benchmark
#   make release-smoke   # rebuild exe + publish + full smoke suite (atomic)
#   make release-smoke-watch  # watch sources and release+smoke on every change

PY ?= uv run python
UV ?= uv
COVERAGE_MIN ?= 20

export TMP := $(CURDIR)/.pytest-tmp
export TEMP := $(CURDIR)/.pytest-tmp

.PHONY: help bootstrap lint test contract gui-test coverage selftest regress \
	benchmark wheel exe vsix hooks e2e ci-local ci-full \
	release-smoke release-smoke-check release-smoke-watch clean

help:
	@echo "Targets:"
	@echo "  bootstrap   install dev/test/GUI deps via uv sync"
	@echo "  hooks       enable .githooks/pre-commit (contract + syntax)"
	@echo "  lint        node syntax checks + python compileall"
	@echo "  contract    public API contract tests (fast, contract-first gate)"
	@echo "  test        full pytest suite (same filters as CI)"
	@echo "  gui-test    Playwright GUI/human-flow tests (tests/gui)"
	@echo "  coverage    pytest coverage + HTML report (gate: COVERAGE_MIN=$(COVERAGE_MIN))"
	@echo "  e2e         real verification-project E2E (UART-UVM via HTTP IDE backend)"
	@echo "  selftest    source-mode end-to-end selftest (compile/simulate/refactor)"
	@echo "  regress     batch regression: ROOT=<project> LIST=regress.list JOBS=4"
	@echo "  benchmark   100k-line perf benchmark with SLA gate"
	@echo "  wheel/exe/vsix  build distributables"
	@echo "  ci-local    fast CI parity (lint + contract + test + selftest)"
	@echo "  ci-full     ci-local + coverage + gui-test + benchmark"
	@echo "  release-smoke  rebuild/publish exe + smoke suite (auto on commit via hooks)"
	@echo "  release-smoke-check   exit 10 if source changed since last good release"
	@echo "  release-smoke-watch   watch source tree and release+smoke on each change"
	@echo "  clean       remove local build/test scratch"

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
		--basetemp=.pytest-tmp -o tmp_path_retention_policy=all \
		--timeout=120 -k "not studio_main" -q \
		--junitxml=reports/pytest.xml

gui-test:
	$(PY) -m pytest tests/gui -q --basetemp=.pytest-tmp \
		-o tmp_path_retention_policy=all --timeout=120

coverage:
	$(PY) scripts/coverage_report.py --html --min $(COVERAGE_MIN)

# Real verification-project E2E: compile/simulate/VCD/coverage on bundled UART-UVM.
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

# Automated release + smoke suite. Every code change must produce a freshly
# built, verified dist/SystemVerilogStudio.exe (see scripts/release_smoke.py).
release-smoke:
	python scripts/release_smoke.py --force

release-smoke-check:
	python scripts/release_smoke.py --check

release-smoke-watch:
	python scripts/release_smoke.py --watch

# Fast local parity with the PR CI pipeline (see docs/DEVELOPMENT_WORKFLOW.md).
ci-local: lint contract test selftest
	@echo "Local CI (fast) complete: lint + contract + test + selftest PASS"

# Heavier gates matching coverage/GUI/benchmark jobs in CI + nightly.
ci-full: ci-local coverage gui-test benchmark
	@echo "Local CI (full) complete: fast gates + coverage + GUI + benchmark PASS"

clean:
	rm -rf .pytest-tmp reports benchmarks/gen packaging/pyinstaller/out dist build
