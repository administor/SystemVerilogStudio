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
"""Flat VS Code theme acceptance + screenshot review automation.

Every run wipes ``deliverables/ui-review/`` first, then captures a fresh
screenshot of each workbench state (welcome, all activity views, editor,
palette, panel) and audits the computed styles: flat surfaces (no gradients),
square corners, stock VS Code Dark+ chrome colors. Screenshots stay on disk for
human review; the assertions keep the theme honest.

NOTE: the wipe test runs first by definition order and uses an isolated scratch
dir, so the real ``deliverables/ui-review`` screenshots produced by the capture
test always remain on disk afterwards for review.
"""

import importlib.util
import json
import os
import shutil

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(REPO, "scripts", "ui_review.py")


def _load():
    spec = importlib.util.spec_from_file_location("ui_review", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_ui_review_dir_is_wiped_before_each_run():
    """Stale review files from a previous run never survive into the next."""
    ui = _load()
    scratch = ui.REVIEW_DIR.parent / "ui-review-selftest"
    scratch.mkdir(parents=True, exist_ok=True)
    stale = scratch / "stale-from-previous-run.png"
    stale.write_bytes(b"old")
    try:
        ui.reset_review_dir(scratch)
        assert not stale.exists(), "review dir was not wiped before the run"
        assert scratch.is_dir()
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def test_ui_flat_vscode_theme_and_screenshots(page, studio_server):
    """Capture every UI state (dir auto-wiped) and assert the flat theme."""
    ui = _load()
    report = ui.run_review(page, studio_server)

    # Every state must have produced a screenshot for review.
    assert report["screenshots"], "no screenshots captured"
    assert not report["missing_screenshots"], report["missing_screenshots"]
    for name in ("01-welcome.png", "08-editor.png", "09-palette.png", "10-panel.png"):
        assert name in report["screenshots"], name

    # Flat VS Code theme must hold on every audited surface.
    failed = [c for c in report["theme_checks"] if not c["ok"]]
    assert not failed, "flat-theme checks failed: %s" % json.dumps(failed, ensure_ascii=False)

    # Report artifact exists and is self-consistent.
    report_path = os.path.join(REPO, "deliverables", "ui-review", "report.json")
    assert os.path.isfile(report_path)
    with open(report_path, "r", encoding="utf-8") as fh:
        on_disk = json.load(fh)
    assert on_disk["all_pass"] is True
