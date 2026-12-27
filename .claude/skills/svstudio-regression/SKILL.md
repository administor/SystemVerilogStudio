---
name: svstudio-regression
description: Run and improve batch SystemVerilog test-case regression (regress.list, parallel jobs, timeouts, pass gate, HTML report) via CLI, MCP tool, web API or frozen release software.
---

# SVStudio batch regression

Use this to run/verify/extend batch test-case regression for a SystemVerilog project.

## What exists

- `svstudio/regress.py::RegressionRunner` — reads a `regress.list` file (one test per
  line: `top_module  tb.sv`, or just `tb.sv` for auto top), compiles project sources +
  that testbench via the active simulator adapter (full-chip per test), supports
  `jobs` (ThreadPoolExecutor), `timeout`, `gate` (min pass ratio), per-test scratch under
  `<root>/.svregress/<name>/` for waveforms.
- Report: `svstudio/regress_report.py::write_report` → standalone offline
  `regress_report.html` (pass/fail/gate, waveform links, errors).
- Surfaces:
  - **CLI**: `SystemVerilogStudio regress --root <project> --list regress.list --jobs 4 --timeout 600 --gate 1.0 --report <out.html> [--json] [--simulator verilator]`.
  - **Web IDE API**: `POST /api/regress {"list": "regress.list", "async": true}` +
    `/api/regress_status?job=`, `/api/regress_stop`, `/api/regress_report`; UI menu
    `Verify → Run Regression / Stop Regression / Report` and bottom Debug console.
  - **MCP (`svstudio`)**: `svstudio_run_regression` tool — supports one `list` or several
    `lists` (batch of batches, aggregated totals + report path), `jobs`, `timeout`,
    `gate`, optional `files`, `simulator`, `discover` helper; returns JSON summary.
  - **Project config** `.svproject.json`:
    ```json
    "regress": {"list": "regress.list", "timeout": 600, "jobs": 4, "gate": 1.0, "mode": "local"}
    ```
    plus `filelist` / `sim_params` for compile options (e.g. AXI4 UVM project).

## Batch regression workflow

1. Inspect project layout: RTL, testbenches, existing `regress.list` / scripts.
   If no list exists, discover TBs (look for `tb`, `*_tb.sv`, `*_test.sv`) and write one:
   ```
   # top_module   tb.sv
   tb_uart        tb/tb_uart.sv
   tb_spi         tb/tb_spi.sv
   ```
2. Configure `.svproject.json` (simulator, filelist, sim_params) — for UVM set
   `uvm_home`, `top`, `timing`, `trace`, `incdirs`, `waivers`, `verilator_extra_args`,
   two-phase `gen_dir`/`makefile`/`make_skip_deps`/`verilator_root`.
3. Run via CLI or MCP:
   ```bash
   SystemVerilogStudio regress --root <project> --list regress.list --jobs 4 --timeout 600 --gate 1.0 --json
   ```
   or MCP `svstudio_run_regression {"root": "...", "list": "regress.list", "jobs": 4, "timeout": 600, "gate": 1.0}`.
4. Read the result: total/passed/failed/gate_pass + per-test `ok`, `waveform`, `error`.
   Check the HTML report and inspect failing logs/waveforms in the IDE waveform view.
5. Rerun only failures by creating a reduced `regress.list`; fix root causes in RTL/TB
   config, never by weakening assertions.
6. If the project is UVM (single `top` compiled once, `+UVM_TESTNAME=<test>` switches
   cases, e.g. `<path-to-your-axi4-verification-project>`):
   - use the project's `scripts/run_verilator_tests.sh` / regression script for UVM test
     names, or
   - drive the compiled artifact with `simulation_adapter.simulate(artifact, {"cwd": root, "uvm_test": "base_test"})`
     for each test and check `UVM_ERROR : 0` / `UVM_FATAL : 0` in the log,
   - or run `python scripts/release_selftest.py --project <uvm-project>` for the
     release-binary end-to-end check (base_test, VCD + log + UI).
7. Improve the runner only with tests in `tests/unit/test_regress.py` /
   `tests/unit/test_regress_report.py`; keep contract behavior in `docs/INTERFACES.md`.

## Definition of done

- [ ] `regress.list` covers all required cases; each produces a pass/fail status
- [ ] All cases pass (or failures reported with actionable error + waveform when produced)
- [ ] Gate/summary/report verified (`regress_report.html` openable offline)
- [ ] For release software: `scripts/release_selftest.py` PASS (19/19) and
      `scripts/verify_delivery.py` PASS
