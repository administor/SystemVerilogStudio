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
"""Pre-release clean pass: stale temp trees and ``_MEI*`` unpack dirs go,
published ``dist/`` exe and delivery evidence files stay."""

import importlib.util
import os

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS = os.path.join(REPO, "scripts")


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _touch(path, data=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_clean_release_temp_removes_stale_temps_but_keeps_evidence(tmp_path):
    clean = _load("clean_temp", "clean_temp.py")

    # The two reported leftovers: _MEI unpack trees holding svstudio/tools/win.
    _touch(tmp_path / ".pytest-tmp-rebuild/t/_MEI113922/svstudio/tools/win/verilator_bin.exe")
    _touch(tmp_path / "deliverables/software-company/2026-12-27/_pyi_tmp"
                     "/_MEI51082/svstudio/tools/win/verilator_bin.exe")
    _touch(tmp_path / "deliverables/software-company/2026-12-27/_pyi_tmp"
                     "/svstudio_obj_abc/.svstudio_build_stamp.json")
    _touch(tmp_path / "deliverables/software-company/2026-12-27/_pw_tmp/x.png")
    _touch(tmp_path / "deliverables/software-company/2026-12-27/_appdata/SVStudio/settings.json")
    _touch(tmp_path / "deliverables/software-company/2026-12-27/work/pytest/t0/x")
    # Other project-local scratch created by the release/smoke pipeline.
    _touch(tmp_path / ".pyinstaller-tmp/_MEI777/svstudio/tools/win/bin")
    _touch(tmp_path / "build/studio/localpycs/x.pyc")
    _touch(tmp_path / "packaging/pyinstaller/out/20260101-000000/SystemVerilogStudio.exe")
    _touch(tmp_path / "tmpabc123/regress_report.html")
    # 2027-01-01 deep-clean additions reported by the user.
    _touch(tmp_path / "tmp_bo2ei4y/regress_report.html")     # underscore suffix
    _touch(tmp_path / ".ui-tmp-c/playwright-artifacts-x/y")  # ui-review temp
    _touch(tmp_path / ".release-smoke-backup/SV.exe")        # old exe backups
    # Evidence + published artifacts that must survive.
    _touch(tmp_path / "deliverables/software-company/2026-12-27/free_run_countr.vcd")
    _touch(tmp_path / "deliverables/software-company/2026-12-27/free_run_countr.log")
    _touch(tmp_path / "deliverables/software-company/2026-12-27/delivery-report.json")
    _touch(tmp_path / "deliverables/software-company/2026-12-27/exe-ui-home.png")
    _touch(tmp_path / "deliverables/coverage/latest/index.html")
    _touch(tmp_path / "deliverables/release-smoke/latest.json")
    _touch(tmp_path / "dist/SystemVerilogStudio.exe")
    _touch(tmp_path / "svstudio/tools/win/NOTICE.txt")
    _touch(tmp_path / "svstudio/tools/win/verilator_bin.exe")

    stats = clean.clean_release_temp(str(tmp_path), min_age_s=0.0)

    removed = set(stats["removed"])
    # Everything regenerable is gone...
    for rel in (
        ".pytest-tmp-rebuild",
        ".pyinstaller-tmp",
        "build",
        "packaging/pyinstaller/out",
        "tmpabc123",
        "tmp_bo2ei4y",
        ".ui-tmp-c",
        ".release-smoke-backup",
        "deliverables/software-company/2026-12-27/_pyi_tmp",
        "deliverables/software-company/2026-12-27/_pw_tmp",
        "deliverables/software-company/2026-12-27/_appdata",
        "deliverables/software-company/2026-12-27/work",
    ):
        assert rel in removed, f"{rel} not cleaned: {stats}"
        assert not (tmp_path / rel).exists(), rel
    # ...including the exact nested unpack dirs the user reported.
    assert not (tmp_path / ".pytest-tmp-rebuild/t/_MEI113922").exists()
    assert not (tmp_path / "deliverables/software-company/2026-12-27"
                         "/_pyi_tmp/_MEI51082").exists()
    # ...and nothing that is evidence or a published artifact.
    for rel in (
        "deliverables/software-company/2026-12-27/free_run_countr.vcd",
        "deliverables/software-company/2026-12-27/free_run_countr.log",
        "deliverables/software-company/2026-12-27/delivery-report.json",
        "deliverables/software-company/2026-12-27/exe-ui-home.png",
        "deliverables/coverage/latest/index.html",
        "deliverables/release-smoke/latest.json",
        "dist/SystemVerilogStudio.exe",
        "svstudio/tools/win/NOTICE.txt",
        "svstudio/tools/win/verilator_bin.exe",
    ):
        assert (tmp_path / rel).is_file(), f"evidence deleted: {rel}"
    assert not stats["failed"], stats["failed"]


def test_clean_release_temp_skips_fresh_dirs_within_min_age(tmp_path):
    clean = _load("clean_temp", "clean_temp.py")
    _touch(tmp_path / ".pyinstaller-tmp/_MEIfresh/svstudio/tools/win/bin")

    stats = clean.clean_release_temp(str(tmp_path), min_age_s=3600.0)

    assert (tmp_path / ".pyinstaller-tmp/_MEIfresh/svstudio/tools/win/bin").is_file()
    assert ".pyinstaller-tmp" in stats["skipped_fresh"]
    assert not stats["removed"]


def test_scan_includes_deliverable_scratch_for_manual_clean(tmp_path, monkeypatch):
    clean = _load("clean_temp", "clean_temp.py")
    _touch(tmp_path / "deliverables/software-company/2026-12-27/_pyi_tmp/_MEI51082/x")
    _touch(tmp_path / "deliverables/software-company/2026-12-27/work/pytest/a")
    _touch(tmp_path / "deliverables/software-company/2026-12-27/selftest.json")
    monkeypatch.setattr(clean, "ROOT", tmp_path)

    dirs, _files = clean._scan([])
    rels = {p.relative_to(tmp_path).as_posix() for p in dirs}
    assert "deliverables/software-company/2026-12-27/_pyi_tmp" in rels
    assert "deliverables/software-company/2026-12-27/work" in rels


def test_release_smoke_preclean_delegates_and_build_uses_pyinstaller_clean(tmp_path):
    rs = _load("release_smoke", "release_smoke.py")
    _touch(tmp_path / ".pytest-tmp-rebuild/t/_MEI113922/svstudio/tools/win/verilator_bin.exe")

    stats = rs.prebuild_clean(str(tmp_path))

    assert not (tmp_path / ".pytest-tmp-rebuild").exists()
    assert ".pytest-tmp-rebuild" in stats["removed"]
    assert "--clean" in rs.build_command("packaging/pyinstaller/out/run")
