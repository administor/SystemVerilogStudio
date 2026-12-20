# SVStudio — one-click release engineering (L4)
# Emulates the GitHub Actions CI locally and builds distributables.
#
# Recipe commands run with TMP/TEMP pointed at a project-local dir so the test
# suite never touches the (often restricted) system Temp.

PY ?= uv run python
export TMP := $(CURDIR)/.pytest-tmp
export TEMP := $(CURDIR)/.pytest-tmp

.PHONY: help lint test contract benchmark wheel exe vsix ci-local clean

help:
	@echo "Targets: lint test contract benchmark wheel exe vsix ci-local clean"

lint:
	node --check svstudio/web/app.js
	node --check packaging/vscode-extension/extension.js

test:
	$(PY) -m pytest --ignore-glob="tests/unit/test_cloud_*.py" \
		--basetemp=.pytest-tmp -o tmp_path_retention_policy=all \
		--timeout=120 -k "not studio_main" -q

contract:
	$(PY) -m pytest tests/contract -q

benchmark:
	$(PY) benchmarks/benchmark_sv.py

wheel:
	uv build

exe:
	python -m PyInstaller packaging/pyinstaller/studio.spec \
		--noconfirm --distpath packaging/pyinstaller/out

vsix:
	cd packaging/vscode-extension && npm install && npx --yes @vscode/vsce package

# CI emulation: the checks that run on every push/PR (wheel/exe/vsix are
# build-host steps, run by the tagged-release jobs in ci.yml).
ci-local: lint contract test benchmark
	@echo "CI emulation complete (wheel/exe/vsix are build-host steps)"

clean:
	rm -rf .pytest-tmp benchmarks/gen packaging/pyinstaller/out dist build
