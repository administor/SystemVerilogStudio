#!/usr/bin/env python3
# ============================================================================
# SystemVerilogStudio
# Copyright (c) 2026 Simon. All Rights Reserved By Simon.
# Author: Simon
# Version: 0.1.0
# Developed: 2026-12
# Contact: 1470240938@qq.com
# License: Non-commercial use only. Commercial use requires permission.
# Notice: Developed with the assistance of AI. Development is in progress.
# ============================================================================
"""SVStudio performance benchmark (L4 — 性能基准).

Generates a synthetic, *parse-valid* SystemVerilog project of a target size
(the default is ~1,000,000 lines, the L4 "百万行级" target) and measures the
hot paths that the IDE depends on:

  * parse          — ``SVEngine(backend="treesitter").parse`` per file
  * metrics        — ``list_definitions`` (symbol/metric extraction) per file
  * index          — full ``SymbolIndex`` build across the whole project
  * search         — cross-file substring search for a known identifier

Each measurement is reported both in absolute wall-time and normalised to
**ms / kLOC** so results are comparable across machines. Target SLAs are
defined in ``SLA`` and can be enforced with ``--enforce-sla`` (non-zero exit
on breach) so CI can use this as a gate.

Outputs (always written, even on SLA breach):
  * ``benchmarks/benchmark_report.json``
  * ``benchmarks/benchmark_report.md``

Run locally::

    python benchmarks/benchmark_sv.py                 # 1,000,000 lines, report only
    python benchmarks/benchmark_sv.py --lines 100000  # faster smoke
    python benchmarks/benchmark_sv.py --enforce-sla   # fail CI if SLA breached
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from dataclasses import dataclass, asdict
from typing import Dict, List

# Import the real engine so the benchmark exercises the production parser.
from svstudio.engine import SVEngine
from svstudio.index import SymbolIndex


# --------------------------------------------------------------------------
# Synthetic project generator (deterministic, parse-valid SystemVerilog)
# --------------------------------------------------------------------------
def _gen_module(idx: int, n_signals: int, inst_of: str | None) -> str:
    """Return a self-contained, tree-sitter-parseable module ``m{idx}``."""
    name = f"m{idx:06d}"
    lines: List[str] = []
    lines.append(f"module {name} (")
    lines.append("  input  wire        clk,")
    lines.append("  input  wire        rst_n,")
    lines.append(f"  output logic [7:0] dout_{idx}")
    lines.append(");")
    lines.append("  logic [7:0] cnt;")
    for s in range(n_signals):
        lines.append(f"  logic [7:0] sig_{idx}_{s};")
    lines.append("  always_comb begin")
    lines.append(f"    dout_{idx} = cnt;")
    for s in range(n_signals):
        lines.append(f"    sig_{idx}_{s} = cnt + 8'h{s % 256};")
    lines.append("  end")
    lines.append("  always_ff @(posedge clk or negedge rst_n) begin")
    lines.append("    if (!rst_n) cnt <= 8'h00;")
    lines.append("    else        cnt <= cnt + 8'h01;")
    lines.append("  end")
    if inst_of:
        # Instantiate the previous module to build a real hierarchy.
        lines.append(f"  {inst_of} u_prev (")
        lines.append("    .clk(clk),")
        lines.append("    .rst_n(rst_n),")
        lines.append(f"    .dout_{inst_of.split('m')[-1]}(cnt)")
        lines.append("  );")
    lines.append("endmodule")
    return "\n".join(lines) + "\n"


def generate_project(out_dir: str, total_lines: int, n_files: int, seed: int) -> Dict[str, str]:
    """Write ``n_files`` .sv files whose combined size is ~``total_lines``.

    Returns ``{rel_path: text}`` so callers can feed the same data to the
    engine without re-reading from disk.
    """
    rng = random.Random(seed)
    os.makedirs(out_dir, exist_ok=True)
    per_file = max(1, total_lines // n_files)
    # Vary module count per file a little so line counts are not suspiciously uniform.
    files: Dict[str, str] = {}
    written = 0
    mod_counter = 0
    prev_name = None
    for f in range(n_files):
        target = per_file + rng.randint(-per_file // 10, per_file // 10)
        chunks: List[str] = []
        cur = 0
        while cur < target:
            n_sig = rng.randint(2, 6)
            text = _gen_module(mod_counter, n_sig, prev_name)
            chunks.append(text)
            cur += text.count("\n")
            prev_name = f"m{mod_counter:06d}"
            mod_counter += 1
        blob = "\n".join(chunks)
        rel = f"proj_{f:03d}.sv"
        with open(os.path.join(out_dir, rel), "w", encoding="utf-8") as fh:
            fh.write(blob)
        files[rel] = blob
        written += cur
    return files


# --------------------------------------------------------------------------
# Measurement
# --------------------------------------------------------------------------
@dataclass
class Measurement:
    name: str
    files: int
    lines: int
    seconds: float

    @property
    def ms_per_kloc(self) -> float:
        kloc = max(self.lines, 1) / 1000.0
        return round(self.seconds * 1000.0 / kloc, 3)


def measure_parse(engine: SVEngine, files: Dict[str, str]) -> Measurement:
    t0 = time.perf_counter()
    total_lines = 0
    for text in files.values():
        engine.parse(text)
        total_lines += text.count("\n")
    secs = time.perf_counter() - t0
    return Measurement("parse", len(files), total_lines, secs)


def measure_metrics(engine: SVEngine, files: Dict[str, str]) -> Measurement:
    t0 = time.perf_counter()
    total_lines = 0
    for text in files.values():
        engine.list_definitions(text, file="")
        total_lines += text.count("\n")
    secs = time.perf_counter() - t0
    return Measurement("metrics(list_definitions)", len(files), total_lines, secs)


def measure_index(files: Dict[str, str]) -> Measurement:
    t0 = time.perf_counter()
    idx = SymbolIndex()
    total_lines = 0
    for rel, text in files.items():
        idx.add_file(rel, text)
        total_lines += text.count("\n")
    # Force a full cross-file build pass.
    _ = idx.all_definitions()
    secs = time.perf_counter() - t0
    return Measurement("index(SymbolIndex)", len(files), total_lines, secs)


def measure_search(files: Dict[str, str], needle: str) -> Measurement:
    t0 = time.perf_counter()
    total_lines = 0
    hits = 0
    for text in files.values():
        hits += text.count(needle)
        total_lines += text.count("\n")
    secs = time.perf_counter() - t0
    return Measurement("search(cross-file grep)", len(files), total_lines, secs)


# --------------------------------------------------------------------------
# SLA + reporting
# --------------------------------------------------------------------------
# Performance budget (ms per kLOC). Calibrated from the measured baseline on
# the dev host (~20 parse / ~41 metrics / ~56 index ms/kLOC at 100k lines;
# the metric is size-independent so it holds at 1M). Targets sit ~25-35% above
# the baseline so the gate catches real regressions without failing on normal
# machine variance. Enforced with ``--enforce-sla`` (CI gate).
SLA = {
    "parse": 25.0,
    "metrics(list_definitions)": 50.0,
    "index(SymbolIndex)": 70.0,
    "search(cross-file grep)": 0.5,
}


def write_reports(out_dir: str, measurements: List[Measurement], meta: Dict) -> Dict:
    os.makedirs(out_dir, exist_ok=True)
    rows = []
    breaches = []
    for m in measurements:
        target = SLA.get(m.name)
        status = "n/a"
        if target is not None:
            status = "PASS" if m.ms_per_kloc <= target else "BREACH"
            if status == "BREACH":
                breaches.append(m.name)
        rows.append({
            "name": m.name,
            "files": m.files,
            "lines": m.lines,
            "seconds": round(m.seconds, 4),
            "ms_per_kloc": m.ms_per_kloc,
            "sla_ms_per_kloc": target,
            "status": status,
        })
    report = {"meta": meta, "measurements": rows, "sla_breaches": breaches}
    json_path = os.path.join(out_dir, "benchmark_report.json")
    md_path = os.path.join(out_dir, "benchmark_report.md")
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False)
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write("# SVStudio Performance Benchmark\n\n")
        fh.write(f"- **Generated lines:** {meta['total_lines']:,}\n")
        fh.write(f"- **Files:** {meta['files']}\n")
        fh.write(f"- **Parser backend:** {meta['backend']}\n")
        fh.write(f"- **Machine:** {meta['machine']}\n")
        fh.write(f"- **Date (UTC):** {meta['date']}\n\n")
        fh.write("| Stage | Files | Lines | Seconds | ms/kLOC | SLA ms/kLOC | Status |\n")
        fh.write("|---|---|---|---|---|---|---|\n")
        for r in rows:
            fh.write(
                f"| {r['name']} | {r['files']} | {r['lines']:,} | "
                f"{r['seconds']} | {r['ms_per_kloc']} | {r['sla_ms_per_kloc']} | {r['status']} |\n"
            )
        fh.write("\n")
        if breaches:
            fh.write(f"**SLA breaches:** {', '.join(breaches)}\n")
        else:
            fh.write("All SLA targets met.\n")
    return report


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="SVStudio SV performance benchmark")
    ap.add_argument("--lines", type=int, default=1_000_000, help="target total source lines")
    ap.add_argument("--files", type=int, default=50, help="number of .sv files to emit")
    ap.add_argument("--out", default=os.path.join("benchmarks"), help="report output dir")
    ap.add_argument("--gen-dir", default=os.path.join("benchmarks", "gen"), help="generated project dir")
    ap.add_argument("--seed", type=int, default=20260722)
    ap.add_argument("--enforce-sla", action="store_true", help="exit non-zero on SLA breach")
    args = ap.parse_args(argv)

    print(f"[benchmark] generating ~{args.lines:,} lines across {args.files} files ...")
    files = generate_project(args.gen_dir, args.lines, args.files, args.seed)
    total_lines = sum(t.count("\n") for t in files.values())
    print(f"[benchmark] generated {total_lines:,} lines in {len(files)} files")

    engine = SVEngine(backend="treesitter")
    measurements = [
        measure_parse(engine, files),
        measure_metrics(engine, files),
        measure_index(files),
        measure_search(files, "clk"),
    ]

    meta = {
        "total_lines": total_lines,
        "files": len(files),
        "backend": "treesitter",
        "machine": os.uname().version if hasattr(os, "uname") else sys.platform,
        "date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "python": sys.version.split()[0],
    }
    report = write_reports(args.out, measurements, meta)
    for r in report["measurements"]:
        print(f"  {r['name']:<28} {r['seconds']:>8.3f}s  {r['ms_per_kloc']:>8.3f} ms/kLOC  [{r['status']}]")
    print(f"[benchmark] report -> {os.path.join(args.out, 'benchmark_report.md')}")

    if args.enforce_sla and report["sla_breaches"]:
        print(f"[benchmark] SLA BREACH: {report['sla_breaches']}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
