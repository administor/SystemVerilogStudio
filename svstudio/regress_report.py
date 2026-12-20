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
"""Standalone HTML regression report (stdlib only, zero external deps).

Turns the dict returned by ``RegressionRunner.run`` into a self-contained,
openable HTML page (inline CSS, no external assets) so a regression run can be
shared / archived without the IDE. Using only the standard library matches the
project's stdlib-only HTTP posture (see ``webapp``) and avoids pulling a
templating dependency into the frozen desktop build.
"""

from __future__ import annotations

import html
import os
from typing import Any, Dict, List, Optional


def render_html(
    report: Dict[str, Any],
    root: str = "",
    title: str = "SVStudio Regression Report",
) -> str:
    """Render a regression ``report`` dict to a standalone HTML string."""
    total = report.get("total", 0)
    passed = report.get("passed", 0)
    failed = report.get("failed", 0)
    gate = report.get("gate")
    gate_pass = report.get("gate_pass")
    results: List[Dict[str, Any]] = report.get("results", [])

    rows: List[str] = []
    for r in results:
        name = html.escape(str(r.get("name", "")))
        tb = html.escape(str(r.get("tb", "")))
        ok = bool(r.get("ok"))
        status = "PASS" if ok else "FAIL"
        waveform = r.get("waveform") or ""
        if waveform:
            wf = html.escape(str(waveform))
            wf_cell = f'<a href="file://{wf}">{wf}</a>'
        else:
            wf_cell = '<span class="muted">—</span>'
        err = html.escape(str(r.get("error") or ""))
        err_cell = f'<div class="err">{err}</div>' if err else ""
        rows.append(
            '<tr class="{}">'
            '<td>{}</td><td>{}</td>'
            '<td class="status">{}</td>'
            '<td>{}</td><td>{}</td></tr>'.format(
                "ok" if ok else "bad", name, tb, status, wf_cell, err_cell
            )
        )
    rows_html = "\n".join(rows)

    gate_html = ""
    if gate is not None:
        gp = "PASS" if gate_pass else "FAIL"
        gate_html = (
            '<div class="gate {}">Gate (pass ratio ≥ {}): {}</div>'.format(
                "ok" if gate_pass else "bad", gate, gp
            )
        )

    summary = (
        '<div class="summary">'
        '<span class="ok">Passed {}</span> / '
        '<span class="bad">Failed {}</span> / '
        "Total {}</div>".format(passed, failed, total)
    )
    root_html = html.escape(root or "(no project root)")

    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<style>
  body {{ font-family: -apple-system, Segoe UI, Roboto, sans-serif; margin: 2rem; color: #222; }}
  h1 {{ font-size: 1.4rem; }}
  .summary {{ font-size: 1.1rem; margin: 1rem 0; }}
  .ok {{ color: #1a7f37; font-weight: 600; }}
  .bad {{ color: #cf222e; font-weight: 600; }}
  .muted {{ color: #999; }}
  .gate {{ margin: .5rem 0 1rem; padding: .5rem .75rem; border-radius: 6px; display: inline-block; }}
  .gate.ok {{ background: #e6ffed; }}
  .gate.bad {{ background: #ffebe9; }}
  table {{ border-collapse: collapse; width: 100%; font-size: .9rem; }}
  th, td {{ border: 1px solid #e1e4e8; padding: .5rem .75rem; text-align: left; vertical-align: top; }}
  th {{ background: #f6f8fa; }}
  tr.ok td.status {{ color: #1a7f37; }}
  tr.bad td.status {{ color: #cf222e; }}
  .err {{ font-family: ui-monospace, monospace; font-size: .8rem; color: #cf222e; white-space: pre-wrap; }}
  a {{ color: #0969da; }}
  .root {{ color: #57606a; font-size: .85rem; margin-bottom: 1rem; }}
</style>
</head>
<body>
  <h1>{title}</h1>
  <div class="root">Project root: {root}</div>
  {summary}
  {gate}
  <table>
    <thead><tr><th>Test</th><th>Testbench</th><th>Status</th><th>Waveform</th><th>Error</th></tr></thead>
    <tbody>
{rows}
    </tbody>
  </table>
</body>
</html>
""".format(
        title=html.escape(title),
        root=root_html,
        summary=summary,
        gate=gate_html,
        rows=rows_html,
    )


def write_report(
    report: Dict[str, Any],
    root: str,
    out_path: Optional[str] = None,
) -> str:
    """Render ``report`` to an HTML file under ``root`` and return its path."""
    if out_path is None:
        out_path = os.path.join(root, "regress_report.html") if root else "regress_report.html"
    body = render_html(report, root=root)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(body)
    return out_path
