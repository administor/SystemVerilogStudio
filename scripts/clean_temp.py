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
"""One-click cleanup of SVStudio build/test temp artifacts.

Scans the project for compiler / simulator / test / build artifacts and
removes them so the working tree only carries real source + deliverables.

SAFETY (nothing below is ever deleted):
  * ``deliverables/``  - principle-10 evidence (exe / VCD / log / report)
  * ``.git/``          - the repository itself
  * ``svstudio/thirdparty`` - intentional local Verilator/UVM source copy
  * any path still tracked by git (use --force-untrack to drop it from the
    index first; this is only needed for historically-miscommitted generated
    dirs such as ``*_obj_dir`` / ``_vobj_check``)

Usage:
    python scripts/clean_temp.py                 # dry run, prints what would go
    python scripts/clean_temp.py --execute       # actually delete
    python scripts/clean_temp.py --execute --force-untrack   # also untrack
    python scripts/clean_temp.py --execute --with-venv --with-node-modules
"""
from __future__ import annotations

import argparse
import fnmatch
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Exact top-level directories to wipe (relative to ROOT).
TOP_DIRS = [
    "build",
    "benchmarks/gen",
    "packaging/pyinstaller/build",
    "packaging/pyinstaller/out",
    ".pyinstaller-tmp",
    ".diag",
    ".pytest_cache",
    "svstudio.egg-info",
    "svstudio-0.1.0",
    # Questa/ModelSim work library generated inside the uart_uvm fixture
    "svstudio/selftest/fixtures/uart_uvm/env",
]

# Basename globs for temp directories (matched recursively).
TEMP_DIR_GLOBS = ["_vobj", "_vobj_check", "*_obj_dir", "__pycache__",
                  ".pytest-tmp*", "_e2e_out"]

# Filename globs for temp files (matched recursively).
TEMP_FILE_GLOBS = ["*.o", "*.gch", "*.vcd", "*.fst", "*.pyc", "*.log", "*.vvp"]

# Stray scratch files (relative to ROOT).
STRAY_FILES = [
    "dump.vcd", ".build.log", ".exe-run.log",
    "docs/user-manual/regress_out.json",
    "packaging/demo/.svrefactor_history.db",
    "tests/smoke/fakecheck.js",
    "tests/smoke/menu-test.html",
    "svstudio/selftest/uvm/tests/10resources/99Mantis_fixes/3416/simv.log.au.vcs",
]

# Always protected: never scanned or deleted.
PROTECTED_PREFIXES = ["deliverables", ".git", "svstudio/thirdparty"]

# Opt-in extras (regenerable but costly to rebuild).
OPTIN_DIRS = {
    "venv": ".venv",
    "node_modules": "node_modules",
    "dist": "dist",
}


def _is_protected(rel: str) -> bool:
    if rel in PROTECTED_PREFIXES:
        return True
    return any(rel.startswith(p + "/") for p in PROTECTED_PREFIXES)


def _git_tracked() -> set[str]:
    try:
        out = subprocess.run(
            ["git", "ls-files"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except Exception:
        return set()
    return {line.rstrip("\n") for line in out.splitlines() if line.strip()}


def _path_tracked(p: Path, tracked: set[str]) -> bool:
    rel = str(p.relative_to(ROOT)).replace(os.sep, "/")
    if rel in tracked:
        return True
    prefix = rel + "/"
    return any(t.startswith(prefix) for t in tracked)


def _dir_size(p: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(p):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def _rmtree(p: Path) -> None:
    def _onerror(func, path, _exc):
        # Windows: nested .git repos / read-only objects raise PermissionError.
        # Clear the read-only bit and retry; if it still fails, skip that path.
        try:
            os.chmod(path, 0o700)
            func(path)
        except OSError:
            pass
    shutil.rmtree(p, onerror=_onerror)


def _scan(extra: list[str]) -> tuple[list[Path], list[Path]]:
    """Pruned walk: collect temp dirs + files WITHOUT descending into them
    or into protected/heavy trees. Fast even on multi-GB working trees."""
    dir_hits: list[Path] = []
    file_hits: list[Path] = []

    # Top-level exact dirs are stat'd directly (no walk needed).
    top_set = {d for d in (TOP_DIRS + extra)}
    for d in top_set:
        p = ROOT / d
        if p.is_dir():
            dir_hits.append(p)

    # Trees we never descend into.
    no_descend = set(PROTECTED_PREFIXES) | {".venv", "node_modules"}
    selected_extra = set(extra)
    skip_optin = set(OPTIN_DIRS.values()) - selected_extra

    for root, dirs, files in os.walk(ROOT):
        rel_root = os.path.relpath(root, ROOT).replace(os.sep, "/")
        # Hard-prune protected / heavy trees (forward-slash normalized).
        if rel_root != "." and (
            rel_root in no_descend
            or any(rel_root == p or rel_root.startswith(p + "/")
                   for p in no_descend)
        ):
            dirs[:] = []
            continue
        kept = []
        for d in dirs:
            drel = d if rel_root == "." else rel_root + "/" + d
            if drel in top_set or drel in skip_optin:
                if drel in top_set:
                    dir_hits.append(Path(root) / d)
                # do not descend
                continue
            if any(fnmatch.fnmatch(d, g) for g in TEMP_DIR_GLOBS):
                dir_hits.append(Path(root) / d)  # rmtree handles contents
                continue
            kept.append(d)
        dirs[:] = kept
        for f in files:
            if any(fnmatch.fnmatch(f, g) for g in TEMP_FILE_GLOBS):
                file_hits.append(Path(root) / f)
    for s in STRAY_FILES:
        p = ROOT / s
        if p.is_file():
            file_hits.append(p)
    return dir_hits, file_hits


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--execute", action="store_true",
                    help="actually delete; without this it is a dry run")
    ap.add_argument("--force-untrack", action="store_true",
                    help="git rm --cached tracked temp before deleting")
    for k in OPTIN_DIRS:
        ap.add_argument(f"--with-{k.replace('_', '-')}", action="store_true",
                       help=f"also clean {OPTIN_DIRS[k]}/")
    args = ap.parse_args()

    extra: list[str] = [v for k, v in OPTIN_DIRS.items()
                        if getattr(args, f"with_{k}")]

    tracked = _git_tracked()
    dir_hits, file_hits = _scan(extra)
    dirs = sorted(set(dir_hits))
    files = sorted(set(file_hits))

    # A file that lives inside a collected temp dir is already accounted for by
    # the dir's total size; exclude it to avoid double-counting and stale unlinks.
    dir_rel = {str(d.relative_to(ROOT)).replace(os.sep, "/") for d in dirs}
    files = sorted({f for f in files
                    if not any(str(f.relative_to(ROOT)).replace(os.sep, "/")
                               .startswith(r + "/") for r in dir_rel)})

    rows: list[tuple[str, int, str]] = []
    skipped: list[str] = []
    total = 0
    for p in dirs + files:
        rel = str(p.relative_to(ROOT))
        if _path_tracked(p, tracked):
            skipped.append(rel)
            continue
        try:
            sz = p.stat().st_size if p.is_file() else _dir_size(p)
        except OSError:
            sz = 0
        total += sz
        rows.append((rel, sz, "dir" if p.is_dir() else "file"))

    print(f"Project root : {ROOT}")
    print(f"Mode         : {'EXECUTE' if args.execute else 'DRY-RUN (nothing deleted)'}")
    print(f"Protected    : deliverables/ .git/ svstudio/thirdparty/")
    if extra:
        print(f"Opt-in extra : {', '.join(extra)}")
    print("-" * 72)
    for rel, sz, kind in rows:
        print(f"  [{kind:4}] {sz / 1024 / 1024:8.2f} MB  {rel}")
    print("-" * 72)
    print(f"  TOTAL to remove : {total / 1024 / 1024:.2f} MB ({total:,} bytes)")
    if skipped:
        print(f"  SKIPPED (tracked by git{', use --force-untrack' if not args.force_untrack else ''}): "
              f"{len(skipped)} items")
        for s in skipped[:25]:
            print(f"      - {s}")
    if not args.execute:
        print("\nDry run complete. Re-run with --execute to actually delete.")
        return 0

    if args.force_untrack and skipped:
        # Drop tracked (miscommitted) generated paths from the index.
        try:
            subprocess.run(
                ["git", "rm", "--cached", "-q", "-r", "--ignore-unmatch", "--",
                 *skipped],
                cwd=ROOT,
                check=True,
            )
            tracked = _git_tracked()
        except subprocess.CalledProcessError as e:
            print(f"  ! git rm --cached failed: {e}")

    removed = 0
    for p in dirs + files:
        if _path_tracked(p, tracked):
            continue
        try:
            if p.is_dir():
                _rmtree(p)
            else:
                p.unlink()
            removed += 1
        except OSError as e:
            print(f"  ! failed: {p}: {e}")
    print(f"\nRemoved {removed} items.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
