---
name: svstudio-release
description: Build the frozen SystemVerilogStudio release binary, run verify_delivery and release_selftest (AXI4 project), clean temp artifacts and prepare a clean commit/push.
---

# SVStudio release engineering

Use for release builds, four-evidence delivery checks, final QA, or sending changes to GitHub.

## Build the frozen exe (Windows)

```bash
export TMP="$(pwd)/.pyinstaller-tmp" TEMP="$(pwd)/.pyinstaller-tmp"
mkdir -p "$TMP"
python -m PyInstaller packaging/pyinstaller/studio.spec --noconfirm \
  --distpath packaging/pyinstaller/out
cp packaging/pyinstaller/out/SystemVerilogStudio.exe dist/SystemVerilogStudio.exe
./dist/SystemVerilogStudio.exe --version
```

Notes:
- `studio.spec` filters root-level `cygwin1.dll`/`cygiconv-2.dll`/`cygintl-8.dll` that
  PyInstaller hoists to `_MEIPASS` (keep only `svstudio/tools/win/cygwin/` copies on PATH).
- Windows exe is console subsystem (`console=True`) so Cygwin Verilator/simulator can
  spawn children; the frozen built-in `--selftest` must be ALL GREEN.
- `svstudio/vendor/z3/z3` wrapper is bundled and mirrored to
  `%LOCALAPPDATA%/svstudio/z3-runtime`; `VERILATOR_SOLVER` is exported only for simulation.

## Four-evidence delivery gate

```bash
python scripts/verify_delivery.py --out deliverables/software-company/<YYYY-MM-DD>
# expected: PASS on standalone / tests / selftest / waveform / log
```
Artifacts: `delivery-report.json`, `pytest.log`, `selftest.json`, `free_run_countr.vcd`,
`free_run_countr.log`, `free_run_countr_wave.html/.svg`, `standalone-smoke.txt`.

## Release-binary self-test on AXI4 project

```bash
python scripts/release_selftest.py \
  --project <path-to-your-axi4-verification-project> \
  --timeout 600
```
Verifies 19 checks: exe start, folder/file view, edit+restore, config, two-phase compile
(`Vaxi4.exe`), simulation (`UVM_ERROR=0`, `UVM_FATAL=0`, VCD+log), IDE waveform/log
viewer APIs, and Playwright UI (English default, German switch, tree, Monaco, log pane).

## Other gates

```bash
python -m svstudio.selftest
./dist/SystemVerilogStudio.exe --selftest
node --check svstudio/web/app.js && node --check svstudio/web/i18n.js
python scripts/coverage_report.py --html
```

## Cleanup before committing

```bash
python scripts/clean_temp.py                 # dry run
python scripts/clean_temp.py --execute       # removes temp/cache/build artifacts
rm -rf deliverables/software-company/<date>/work
git status --short
```
Never delete `deliverables/`, `.git/`, `svstudio/thirdparty/`; `dist/` is gitignored but
keep `dist/SystemVerilogStudio.exe` for delivery evidence.

## Commit / push (only when user asks)

- Stage intended files (`git add -A`), verify `git diff --cached --stat`.
- Commit message: concise summary + attribution line required by session instructions.
- `git push origin master`; GitHub connectivity can be flaky on this host — retry a few
  times (connection reset) and verify with `git ls-remote origin master`.
