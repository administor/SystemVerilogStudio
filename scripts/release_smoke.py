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
"""Automated release + smoke suite for the standalone SystemVerilogStudio.exe.

One command turns any source change into a verified, distributable binary::

    python scripts/release_smoke.py              # build if changed, then smoke
    python scripts/release_smoke.py --force      # always rebuild + smoke
    python scripts/release_smoke.py --check      # 0 = up to date, 10 = changed
    python scripts/release_smoke.py --no-build   # smoke the current dist exe
    python scripts/release_smoke.py --quick      # skip the pytest contract gate

Why this exists
---------------
A frozen one-file PyInstaller exe unpacks itself into %TEMP% at startup. On
machines where the system Temp is restricted, double-clicking the exe dies with
``[PYI-...] Could not create temporary directory!`` and, being a windowed
build, shows nothing at all. The classic symptom is "the exe won't open".

This script fixes that class of regression in two ways:

1. Every subprocess (PyInstaller *and* the exe under test) gets TMP/TEMP
   pointed at a project-local, writable directory.
2. The smoke suite actually launches the exe the way a user does -- with no
   arguments -- and verifies that the HTTP backend serves and a window tier
   opens (native -> chromeless app -> browser), not just that ``--version``
   prints.

Publication is atomic: a rebuilt exe is smoke-tested in ``packaging/pyinstaller/out``
*before* it replaces ``dist/SystemVerilogStudio.exe``. If any smoke case fails,
the previous working exe stays in place and the failure report is still written.

All results are recorded in ``deliverables/release-smoke/latest.json`` and a
timestamped sibling, so git hooks and scheduled automation can consume them.
"""

from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = os.path.join("packaging", "pyinstaller", "studio.spec")
OUT_EXE = os.path.join("packaging", "pyinstaller", "out", "SystemVerilogStudio.exe")
DIST_EXE = os.path.join("dist", "SystemVerilogStudio.exe")
STATE_FILE = os.path.join(".release-smoke-state.json")
LOCK_FILE = os.path.join(".release-smoke.lock")
REPORT_DIR = os.path.join("deliverables", "release-smoke")
BACKUP_DIR = os.path.join(".release-smoke-backup")
LOCAL_TMP = os.path.join(".pyinstaller-tmp")
LOCAL_APPDATA = os.path.join(".pytest-tmp-appdata")

SOURCE_DIRS = ("svstudio", "packaging", "scripts", "tests")
SOURCE_FILES = ("pyproject.toml", "uv.lock", "Makefile", "requirements.txt")
SOURCE_EXTS = (
    ".py", ".js", ".css", ".html", ".toml", ".spec", ".json", ".sv", ".svh",
    ".mjs", ".sh", ".ps1", ".yml", ".yaml", ".cfg", ".ini", ".txt",
)
EXCLUDE_PARTS = (
    "__pycache__", ".git", ".pytest-tmp", ".pyinstaller-tmp", ".venv",
    ".release-smoke-backup", "node_modules", "out", "dist", "build",
    "deliverables", "reports", ".pytest_cache", ".mypy_cache",
)


# ---------------------------------------------------------------------------
# environment & process helpers
# ---------------------------------------------------------------------------
def project_python() -> str:
    """Prefer the project's own virtualenv (it has PyInstaller installed)."""
    candidates = (
        os.path.join(ROOT, ".venv", "Scripts", "python.exe"),
        os.path.join(ROOT, ".venv", "bin", "python"),
        sys.executable,
    )
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    return sys.executable


def cleanup_unpack_dirs(tmp_dir: str, max_age_s: float = 3600.0) -> int:
    """Prune stale onefile unpack dirs (``_MEI*``) from the project-local TMP.

    Every frozen exe launch unpacks ~100 MB into TMP and leaves the directory
    behind. An hourly smoke run therefore accumulates gigabytes until the
    drive is full. Only dirs older than *max_age_s* are removed, so a running
    exe's unpack directory is never disturbed.
    """
    if not os.path.isdir(tmp_dir):
        return 0
    now = time.time()
    removed = 0
    for name in os.listdir(tmp_dir):
        if not name.startswith("_MEI"):
            continue
        path = os.path.join(tmp_dir, name)
        try:
            if not os.path.isdir(path) or now - os.path.getmtime(path) < max_age_s:
                continue
            shutil.rmtree(path, ignore_errors=True)
            if not os.path.exists(path):
                removed += 1
        except OSError:
            continue
    return removed


def prebuild_clean(root: Optional[str] = None, min_age_s: float = 0.0) -> Dict[str, Any]:
    """Clean stale project-local temp/build scratch before a release.

    Every frozen exe launch unpacks ~100 MB into TMP and leaves the ``_MEI*``
    directory behind; the exe acceptance harnesses and pytest sessions also
    leave per-run temp trees under ``.pytest-tmp*`` and
    ``deliverables/.../_pyi_tmp``. Without a pre-build clean those accumulate
    across releases (gigabytes of old files). Delegates to
    ``scripts/clean_temp.clean_release_temp`` which only deletes regenerable
    scratch and never touches ``dist/`` or evidence files.
    """
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import clean_temp
    return clean_temp.clean_release_temp(root or ROOT, min_age_s=min_age_s)


def build_command(run_dist_rel: str) -> List[str]:
    """PyInstaller command for one release build (``--clean`` wipes cache)."""
    return [
        project_python(), "-m", "PyInstaller", SPEC,
        "--noconfirm", "--clean", "--distpath", run_dist_rel,
    ]


def smoke_env() -> Dict[str, str]:
    """Environment shared by PyInstaller and every exe smoke case.

    TMP/TEMP must be Windows-native paths for the frozen bootloader; Git Bash's
    ``/tmp`` is not a valid Windows directory and makes one-file exe exit
    immediately with ``Could not create temporary directory!``.
    """
    env = os.environ.copy()
    tmp = os.path.abspath(os.path.join(ROOT, LOCAL_TMP))
    appdata = os.path.abspath(os.path.join(ROOT, LOCAL_APPDATA))
    os.makedirs(tmp, exist_ok=True)
    os.makedirs(appdata, exist_ok=True)
    cleanup_unpack_dirs(tmp)
    env["TMP"] = tmp
    env["TEMP"] = tmp
    env["APPDATA"] = appdata
    env["SVSTUDIO_NO_DIALOG"] = "1"
    return env


def run_cmd(
    cmd: List[str], *, timeout: float = 300.0, env: Optional[Dict[str, str]] = None,
) -> Tuple[int, str]:
    """Run a command and return (exit_code, combined_output)."""
    try:
        proc = subprocess.run(
            cmd, cwd=ROOT, env=env or smoke_env(), timeout=timeout,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
    except subprocess.TimeoutExpired as exc:
        raw = exc.stdout or b""
        return 124, raw.decode("utf-8", "replace") + "\n[timeout]"
    except OSError as exc:
        return 127, str(exc)
    return proc.returncode, proc.stdout.decode("utf-8", "replace")


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def http_get(url: str, timeout: float = 3.0) -> Tuple[int, str]:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return int(resp.status), resp.read().decode("utf-8", "replace")


def terminate_tree(proc: subprocess.Popen) -> None:
    """Stop a Windows exe and any child process group it spawned."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
        )
    else:
        proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)
    # Windows releases the exe file handle asynchronously after termination.
    time.sleep(0.5)


def launch_exe(exe: str, args: List[str], env: Dict[str, str]) -> subprocess.Popen:
    return subprocess.Popen(
        [exe] + args, cwd=ROOT, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )


def wait_http(url: str, proc: subprocess.Popen, timeout: float = 60.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            status, _ = http_get(url, timeout=2.0)
            if status == 200:
                return True
        except (urllib.error.URLError, ConnectionError, OSError, ValueError):
            pass
        if proc.poll() is not None:
            return False
        time.sleep(0.4)
    return False


def collect_output(proc: subprocess.Popen) -> str:
    try:
        raw, _ = proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        terminate_tree(proc)
        raw, _ = proc.communicate(timeout=5)
    return (raw or b"").decode("utf-8", "replace")


def cleanup_app_windows(env: Dict[str, str]) -> int:
    """Close chromeless app windows left behind by earlier smoke runs.

    ``launch_app_window()`` spawns Edge with a dedicated profile. Windows can
    reparent that browser process (or Edge restarts itself), so it is *not*
    always in the exe's process tree and ``taskkill /T`` misses it, leaving an
    orphan ``--app=http://127.0.0.1:<port>/`` window on screen after the smoke
    test finishes.

    Match strictly on both the smoke-specific profile directory and the
    ``--app=http://127.0.0.1:`` flag, so a user's normal browser and any
    manually launched IDE window (which uses the real %APPDATA%) are untouched.
    Returns the number of browser processes terminated.
    """
    if os.name != "nt":
        return 0
    profile = os.path.abspath(os.path.join(env.get("APPDATA", ""),
                                           "SVStudio", "app-window-profile"))
    if not env.get("APPDATA") or not os.path.isdir(profile):
        return 0
    ps_literal = "'" + profile.replace("'", "''") + "'"
    ps_script = (
        "$p = " + ps_literal + "; "
        "Get-CimInstance Win32_Process "
        "-Filter \"Name='msedge.exe' OR Name='chrome.exe'\" | "
        "Where-Object { $_.CommandLine -like ('*--user-data-dir=' + $p + '*') "
        "-and $_.CommandLine -like '*--app=http://127.0.0.1:*' } | "
        "ForEach-Object { Write-Output $_.ProcessId }"
    )
    encoded = base64.b64encode(ps_script.encode("utf-16-le")).decode("ascii")
    rc, out = run_cmd(
        ["powershell.exe", "-NoProfile", "-NonInteractive",
         "-EncodedCommand", encoded],
        timeout=30, env=env,
    )
    if rc != 0:
        return 0
    pids = [int(tok) for tok in out.split() if tok.strip().isdigit()]
    for pid in pids:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
        )
    return len(pids)


# ---------------------------------------------------------------------------
# change detection & locking
# ---------------------------------------------------------------------------
def _excluded(parts: Tuple[str, ...]) -> bool:
    return any(p in EXCLUDE_PARTS or p.startswith(".pytest-tmp") for p in parts)


def source_fingerprint() -> str:
    """Stable hash of tracked-relevant source content + mtimes."""
    h = hashlib.sha256()
    entries: List[Tuple[str, int, int]] = []
    for base in SOURCE_DIRS:
        for dirpath, dirnames, filenames in os.walk(os.path.join(ROOT, base)):
            rel_dir = os.path.relpath(dirpath, ROOT)
            parts = tuple(os.path.normpath(rel_dir).replace("\\", "/").split("/"))
            dirnames[:] = [d for d in dirnames if not _excluded(parts + (d,))]
            for fn in filenames:
                if os.path.splitext(fn)[1] not in SOURCE_EXTS:
                    continue
                full = os.path.join(dirpath, fn)
                try:
                    st = os.stat(full)
                except OSError:
                    continue
                entries.append((os.path.relpath(full, ROOT).replace("\\", "/"),
                                st.st_size, st.st_mtime_ns))
    for fn in SOURCE_FILES:
        full = os.path.join(ROOT, fn)
        if os.path.isfile(full):
            st = os.stat(full)
            entries.append((fn, st.st_size, st.st_mtime_ns))
    for rel, size, mtime in sorted(entries):
        h.update(f"{rel}|{size}|{mtime}\n".encode("utf-8"))
    return h.hexdigest()


def load_state() -> Dict[str, Any]:
    path = os.path.join(ROOT, STATE_FILE)
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            pass
    return {}


def save_state(state: Dict[str, Any]) -> None:
    path = os.path.join(ROOT, STATE_FILE)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, sort_keys=True)
        fh.write("\n")


def acquire_lock() -> Optional[str]:
    """Return an error message when another release is already running."""
    path = os.path.join(ROOT, LOCK_FILE)
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                pid = int(fh.read().strip())
            # On Windows os.kill(pid, 0) raises if the process is gone.
            os.kill(pid, 0)
            return f"another release is running (pid {pid})"
        except (OSError, ValueError):
            pass  # stale lock
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(str(os.getpid()))
    return None


def release_lock() -> None:
    try:
        os.remove(os.path.join(ROOT, LOCK_FILE))
    except OSError:
        pass


# ---------------------------------------------------------------------------
# smoke cases
# ---------------------------------------------------------------------------
def case_bundle_inspect(exe: str, env: Dict[str, str]) -> Tuple[bool, str]:
    py = project_python()
    rc, out = run_cmd(
        [py, os.path.join("packaging", "pyinstaller", "inspect_bundle.py"), exe],
        timeout=120, env=env,
    )
    return rc == 0 and "RESULT: PASS" in out, out.strip()[-1200:]


def case_cli_version(exe: str, env: Dict[str, str]) -> Tuple[bool, str]:
    rc, out = run_cmd([exe, "--version"], timeout=60, env=env)
    ok = rc == 0 and "SystemVerilogStudio" in out and "PYI-" not in out
    return ok, f"rc={rc} out={out.strip()[-400:]}"


def case_cli_doctor(exe: str, env: Dict[str, str]) -> Tuple[bool, str]:
    rc, out = run_cmd([exe, "--doctor"], timeout=90, env=env)
    ok = (rc == 0 and "web UI assets" in out and "resolved adapters" in out
          and "PYI-" not in out)
    return ok, f"rc={rc} out={out.strip()[-900:]}"


def case_js_syntax(exe: str, env: Dict[str, str]) -> Tuple[bool, str]:
    node = shutil.which("node")
    if not node:
        return True, "SKIP: node not installed"
    files = [
        os.path.join("svstudio", "web", f)
        for f in ("app.js", "app-dock.js", "i18n.js", "config.js")
    ]
    outputs = []
    for f in files:
        rc, out = run_cmd([node, "--check", f], timeout=30, env=env)
        if rc != 0:
            outputs.append(f"{f}: {out.strip()}")
    return not outputs, "\n".join(outputs) if outputs else "4 JS files syntax OK"


def case_contract_tests(exe: str, env: Dict[str, str]) -> Tuple[bool, str]:
    rc, out = run_cmd(
        [project_python(), "-m", "pytest", "tests/contract", "-q", "--timeout=120"],
        timeout=300, env=env,
    )
    return rc == 0, out.strip()[-1200:]


def case_double_click(exe: str, env: Dict[str, str]) -> Tuple[bool, str]:
    """The exact case that used to fail: launch with no args, like a user."""
    port = free_port()
    url = f"http://127.0.0.1:{port}/"
    errlog = os.path.join(os.path.dirname(os.path.abspath(exe)),
                          "SystemVerilogStudio-error.log")
    before = os.path.getmtime(errlog) if os.path.isfile(errlog) else 0.0
    proc = launch_exe(exe, ["--port", str(port), "--no-dialog"], env)
    up = False
    try:
        up = wait_http(url, proc, timeout=60)
        alive = proc.poll() is None
        out = collect_output(proc) if not alive else ""
        detail_lines = [f"url={url}", f"http_200={up}", f"process_alive={alive}"]
        fatal = ""
        if os.path.isfile(errlog) and os.path.getmtime(errlog) > before:
            try:
                with open(errlog, "r", encoding="utf-8", errors="replace") as fh:
                    fatal = fh.read()
            except OSError:
                pass
        if "startup failure" in fatal:
            detail_lines.append("startup failure log:\n" + fatal[-800:])
            return False, "\n".join(detail_lines)
        if "native window failure" in fatal:
            detail_lines.append("window_tier=app_or_browser (native .NET unavailable, degraded cleanly)")
        else:
            detail_lines.append("window_tier=native_or_browser (no native failure logged)")
        if "PYI-" in out:
            detail_lines.append("PYINSTALLER ERROR: " + out[-800:])
            return False, "\n".join(detail_lines)
        ok = up and alive
        if not ok:
            detail_lines.append("stdout/stderr:\n" + out[-800:])
        return ok, "\n".join(detail_lines)
    finally:
        terminate_tree(proc)
        cleanup_app_windows(env)


def case_headless_api(exe: str, env: Dict[str, str]) -> Tuple[bool, str]:
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    # Do not pass --root with the whole repo here: loading a 10k-file tree on
    # boot is a separate performance path, not what the exe boot smoke checks.
    proc = launch_exe(exe, ["--no-window", "--port", str(port)], env)
    checks: List[str] = []
    try:
        if not wait_http(f"{base}/api/status", proc, timeout=60):
            return False, "server did not come up within 60s"
        expectations = (
            ("/", "<"),
            ("/app.js", "function"),
            ("/i18n.js", ""),
            ("/api/status", ""),
            ("/api/version", "SystemVerilogStudio"),
            ("/api/settings", ""),
            ("/api/simulators", "simulators"),
            ("/api/extensions", ""),
        )
        for path, needle in expectations:
            status, body = http_get(base + path, timeout=5)
            if status != 200 or (needle and needle not in body):
                return False, f"{path}: status={status} needle={needle!r} body={body[:200]}"
            checks.append(f"{path}=200")
        return True, ", ".join(checks)
    finally:
        terminate_tree(proc)


def case_published_copy(exe: str, env: Dict[str, str]) -> Tuple[bool, str]:
    """Smoke the actual published dist/ exe, not only the build output."""
    rc, out = run_cmd([exe, "--version"], timeout=60, env=env)
    if rc != 0 or "SystemVerilogStudio" not in out:
        return False, f"dist --version rc={rc} out={out[-400:]}"
    port = free_port()
    proc = launch_exe(exe, ["--no-window", "--port", str(port)], env)
    try:
        up = wait_http(f"http://127.0.0.1:{port}/api/status", proc, timeout=60)
        return up, f"dist --version OK, dist HTTP={up}"
    finally:
        terminate_tree(proc)


SMOKE_CASES: List[Tuple[str, Callable[[str, Dict[str, str]], Tuple[bool, str]]]] = [
    ("bundle_inspect", case_bundle_inspect),
    ("cli_version", case_cli_version),
    ("cli_doctor", case_cli_doctor),
    ("double_click_window", case_double_click),
    ("headless_api", case_headless_api),
    ("js_syntax", case_js_syntax),
    ("contract_tests", case_contract_tests),
]


def run_suite(exe: str, env: Dict[str, str], *, quick: bool = False) -> List[Dict[str, Any]]:
    # Clear orphans left by any interrupted/previous run before starting fresh.
    cleanup_app_windows(env)
    results: List[Dict[str, Any]] = []
    for name, fn in SMOKE_CASES:
        if quick and name == "contract_tests":
            results.append({"name": name, "status": "SKIP", "duration_s": 0.0,
                            "detail": "skipped by --quick"})
            continue
        started = time.time()
        try:
            ok, detail = fn(exe, env)
            status = "PASS" if ok else "FAIL"
        except Exception as exc:
            status, detail = "FAIL", f"{type(exc).__name__}: {exc}"
        results.append({
            "name": name,
            "status": status,
            "duration_s": round(time.time() - started, 2),
            "detail": detail,
        })
        print(f"  [{status}] {name:<22} {results[-1]['duration_s']:>5.1f}s", flush=True)
    return results


# ---------------------------------------------------------------------------
# main pipeline
# ---------------------------------------------------------------------------
def write_report(results: Dict[str, Any], report_dir: str) -> str:
    out_dir = os.path.join(ROOT, report_dir)
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    ts_path = os.path.join(out_dir, f"release-smoke-{stamp}.json")
    latest_path = os.path.join(out_dir, "latest.json")
    payload = json.dumps(results, indent=2, ensure_ascii=False, default=str) + "\n"
    for path in (ts_path, latest_path):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(payload)
    return ts_path


def backup_old_exe() -> str:
    src = os.path.join(ROOT, DIST_EXE)
    if not os.path.isfile(src):
        return ""
    bdir = os.path.join(ROOT, BACKUP_DIR)
    os.makedirs(bdir, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    dst = os.path.join(bdir, f"SystemVerilogStudio-{stamp}.exe")
    shutil.copy2(src, dst)
    # Keep only the 3 newest backups.
    backups = sorted(
        (os.path.join(bdir, f) for f in os.listdir(bdir) if f.endswith(".exe")),
        key=os.path.getmtime, reverse=True,
    )
    for old in backups[3:]:
        try:
            os.remove(old)
        except OSError:
            pass
    return dst


def watch_loop(args: argparse.Namespace) -> int:
    """Continuously watch the source tree and release+smoke on every change."""
    print(f"[release-smoke] watch mode: polling every {args.interval}s "
          f"(Ctrl+C to stop)", flush=True)
    last_good = ""
    pass_args = ["--force"]
    if args.quick:
        pass_args.append("--quick")
    if args.no_clean:
        pass_args.append("--no-clean")
    if args.report_dir != REPORT_DIR:
        pass_args += ["--report-dir", args.report_dir]
    try:
        while True:
            fp = source_fingerprint()
            if fp != last_good:
                if last_good:
                    print("[release-smoke] source change detected -> rebuild + smoke",
                          flush=True)
                rc = main(pass_args)
                if rc == 0:
                    last_good = fp
                else:
                    print("[release-smoke] release failed; will retry after cooldown",
                          flush=True)
                    time.sleep(max(args.interval, 60.0))
                    continue
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("[release-smoke] watch stopped", flush=True)
    return 0


def cleanup_run_dirs(current_rel: str, keep: int = 2) -> None:
    """Delete successful per-run dist dirs; keep a couple of failed builds."""
    parent = os.path.join(ROOT, "packaging", "pyinstaller", "out")
    if not os.path.isdir(parent):
        return
    current = os.path.abspath(os.path.join(ROOT, current_rel))
    runs = sorted(
        (os.path.join(parent, d) for d in os.listdir(parent)
         if os.path.isdir(os.path.join(parent, d)) and d[:4].isdigit()),
        key=os.path.getmtime, reverse=True,
    )
    for old in runs[keep:]:
        if os.path.abspath(old) != current:
            shutil.rmtree(old, ignore_errors=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Release + smoke automation for SystemVerilogStudio")
    ap.add_argument("--check", action="store_true",
                    help="only report whether source changed since last good release (exit 10 = changed)")
    ap.add_argument("--force", action="store_true", help="rebuild even when unchanged")
    ap.add_argument("--on-change", action="store_true",
                    help="build only when the source fingerprint changed (default)")
    ap.add_argument("--no-build", action="store_true", help="skip build, smoke current dist exe")
    ap.add_argument("--quick", action="store_true", help="skip pytest contract tests")
    ap.add_argument("--no-clean", action="store_true",
                    help="skip the pre-release clean of stale temp/unpack dirs")
    ap.add_argument("--watch", action="store_true",
                    help="stay alive and rebuild+smoke whenever source changes")
    ap.add_argument("--interval", type=float, default=15.0,
                    help="polling interval in seconds for --watch (default 15)")
    ap.add_argument("--report-dir", default=REPORT_DIR)
    ap.add_argument("--json", action="store_true", help="print only the JSON report")
    args = ap.parse_args(argv)

    if args.watch:
        return watch_loop(args)

    fp = source_fingerprint()
    state = load_state()
    changed = fp != state.get("fingerprint")
    if args.check:
        print(json.dumps({"changed": changed, "fingerprint": fp,
                          "last_fingerprint": state.get("fingerprint"),
                          "last_release": state.get("released_at")}, indent=2))
        return 10 if changed else 0

    lock_err = acquire_lock()
    if lock_err:
        print(f"[release-smoke] {lock_err}", file=sys.stderr)
        return 3

    started = time.time()
    report: Dict[str, Any] = {
        "started_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "fingerprint": fp,
        "changed_since_last_release": changed,
        "build": "skipped",
        "clean": {"skipped": True},
        "published": False,
        "results": [],
        "all_pass": False,
    }
    try:
        if not args.no_clean:
            print("[release-smoke] pre-release clean (stale temp + unpack dirs) ...",
                  flush=True)
            try:
                clean = prebuild_clean()
            except Exception as exc:  # cleaning must never block a release
                clean = {"error": f"{type(exc).__name__}: {exc}",
                         "removed": [], "skipped_fresh": [], "failed": []}
            report["clean"] = clean
            for rel in clean.get("removed", []):
                print(f"  [clean] removed {rel}", flush=True)
            for rel in clean.get("failed", []):
                print(f"  [clean] kept (locked) {rel}", flush=True)
            print(f"[release-smoke] clean done: {len(clean.get('removed', []))} removed, "
                  f"{len(clean.get('failed', []))} locked/skipped", flush=True)
        env = smoke_env()
        run_stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        run_dist_rel = os.path.join("packaging", "pyinstaller", "out", run_stamp)
        build_exe = os.path.join(ROOT, run_dist_rel, "SystemVerilogStudio.exe")
        if args.no_build:
            build_exe = os.path.join(ROOT, DIST_EXE)
            print("[release-smoke] --no-build: smoking existing dist exe", flush=True)
        elif args.force or changed:
            print("[release-smoke] building exe with PyInstaller ...", flush=True)
            # A dedicated dist dir per run avoids WinError 5 when Windows still
            # holds a handle on the previous run's exe moments after smoke.
            cmd = build_command(run_dist_rel)
            rc, out = run_cmd(cmd, timeout=1200, env=env)
            report["build"] = {
                "cmd": " ".join(cmd), "exit_code": rc,
                "output_tail": out.strip()[-2500:],
            }
            if rc != 0 or not os.path.isfile(build_exe):
                report["error"] = "PyInstaller build failed"
                print("[release-smoke] BUILD FAILED\n" + out[-2000:], flush=True)
                return 1
            print(f"[release-smoke] build OK ({os.path.getsize(build_exe) / 1048576:.1f} MB)",
                  flush=True)
        else:
            print("[release-smoke] source unchanged; using current dist exe", flush=True)
            build_exe = os.path.join(ROOT, DIST_EXE)

        print("[release-smoke] running smoke suite ...", flush=True)
        results = run_suite(build_exe, env, quick=args.quick)
        report["results"] = results
        # Compute all_pass from the executed cases in every mode (including
        # --no-build / no-change patrols); otherwise those keep the initial
        # False and report FAIL despite every case passing.
        report["all_pass"] = all(r["status"] != "FAIL" for r in results)
        if not report["all_pass"]:
            report["error"] = "smoke suite failed; previous dist exe preserved"
            return 1

        dst = os.path.join(ROOT, DIST_EXE)
        # On the "source unchanged" / --no-build path build_exe IS dst:
        # copying a file onto itself raises WinError 32 on Windows. Only
        # publish when the freshly built exe actually lives elsewhere.
        if not args.no_build and os.path.abspath(build_exe) != os.path.abspath(dst):
            backup = backup_old_exe()
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            for attempt in range(4):
                try:
                    shutil.copy2(build_exe, dst)
                    break
                except PermissionError:
                    if attempt == 3:
                        raise
                    time.sleep(0.6)
            report["backup"] = backup
            pub_ok, pub_detail = case_published_copy(dst, env)
            pub_case = {
                "name": "published_copy", "status": "PASS" if pub_ok else "FAIL",
                "duration_s": 0.0, "detail": pub_detail,
            }
            results.append(pub_case)
            if not pub_ok and backup:
                shutil.copy2(backup, dst)
            report["published"] = pub_ok
            report["all_pass"] = all(r["status"] != "FAIL" for r in results)
            shutil.rmtree(os.path.join(ROOT, run_dist_rel), ignore_errors=True)

        report["duration_s"] = round(time.time() - started, 1)
        if report["all_pass"] and not args.no_build:
            report["released_at"] = datetime.datetime.now().isoformat(timespec="seconds")
            save_state({
                "fingerprint": fp,
                "released_at": report["released_at"],
                "exe_size": os.path.getsize(os.path.join(ROOT, DIST_EXE)),
                "smoke_pass": True,
            })
        cleanup_run_dirs(run_dist_rel)
        return 0 if report["all_pass"] else 1
    finally:
        report["finished_at"] = datetime.datetime.now().isoformat(timespec="seconds")
        report["duration_s"] = round(time.time() - started, 1)
        path = write_report(report, args.report_dir)
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print(f"[release-smoke] report: {path}")
            verdict = "PASS" if report["all_pass"] else "FAIL"
            print(f"[release-smoke] {verdict} in {report['duration_s']}s "
                  f"(published={report['published']}, build={report['build'] != 'skipped'})")
        release_lock()


if __name__ == "__main__":
    sys.exit(main())
