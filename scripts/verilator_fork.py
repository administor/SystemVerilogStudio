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
"""Verilator fork manager -- keep SVStudio's modified Verilator in sync with
upstream git.

Layout
------
``svstudio/thirdparty/verilator`` is a real git fork of
``https://github.com/verilator/verilator``:

* ``upstream`` remote points at github (never pushed to);
* branch ``svstudio`` = upstream release tag commit + one commit per patch in
  ``patches/*.patch`` (the *canonical* patch queue, tracked in the main repo);
* the fork's base release tag is recorded in git config
  ``svstudio.basetag`` (e.g. ``v5.030``).

Because the fork carries its modifications as a patch queue on top of an
upstream *tag*, moving to a newer Verilator is a mechanical operation:

    python scripts/verilator_fork.py status
    python scripts/verilator_fork.py sync --ref v5.034
    python scripts/verilator_fork.py sync --ref v5.034 --build
    python scripts/verilator_fork.py export-patches

``sync`` fetches the new upstream tag (shallow, one commit), recreates branch
``svstudio`` from it and replays every patch with ``git apply --3way``. A
patch that no longer applies leaves conflict markers in the working tree and
a non-zero exit status so the conflict is resolved like any git merge. The
previous fork tip is kept as branch ``backup/<old-base>``.

Set ``SVSTUDIO_VERILATOR_UPSTREAM`` to fork from a mirror instead of github.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from typing import List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
FORK_DIR = os.path.join(REPO_ROOT, "svstudio", "thirdparty", "verilator")
PATCH_DIR = os.path.join(FORK_DIR, "patches")
UPSTREAM_URL = os.environ.get(
    "SVSTUDIO_VERILATOR_UPSTREAM", "https://github.com/verilator/verilator.git")
FORK_BRANCH = "svstudio"

_SUBJECT_RE = re.compile(r"^Subject:\s*\[PATCH\s+\d+\]\s*(.*)$")


# ---------------------------------------------------------------------------
# git helpers
# ---------------------------------------------------------------------------
def _run(args: List[str], cwd: str = FORK_DIR, check: bool = True,
         input_text: Optional[str] = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.setdefault("GIT_TERMINAL_PROMPT", "0")
    env.setdefault("LC_ALL", "C")
    proc = subprocess.run(
        args, cwd=cwd, env=env, input=input_text, text=True,
        encoding="utf-8", errors="replace", capture_output=True)
    if check and proc.returncode != 0:
        raise RuntimeError(
            "command failed (%d): %s\n%s%s" % (
                proc.returncode, " ".join(args), proc.stdout, proc.stderr))
    return proc


def _git(args: List[str], **kw) -> str:
    return _run(["git"] + args, **kw).stdout.strip()


def _has_fork_repo() -> bool:
    return os.path.isdir(os.path.join(FORK_DIR, ".git"))


def _base_tag() -> Optional[str]:
    if not _has_fork_repo():
        return None
    proc = _run(["git", "config", "--get", "svstudio.basetag"], check=False)
    tag = proc.stdout.strip()
    if tag:
        return tag
    # Fall back to the tag pointing at the shallow root commit.
    roots = _git(["rev-list", "--max-parents=0", "HEAD"], check=False).split()
    for sha in roots:
        tags = _git(["tag", "--points-at", sha], check=False).split()
        if tags:
            return tags[0]
    return None


def _base_commit(tag: Optional[str]) -> str:
    if tag:
        proc = _run(["git", "rev-parse", "--verify", tag + "^{commit}"],
                    check=False)
        if proc.returncode == 0:
            return proc.stdout.strip()
    return _git(["rev-list", "--max-parents=0", "HEAD"]).split()[0]


def _patch_files() -> List[str]:
    if not os.path.isdir(PATCH_DIR):
        return []
    names = [n for n in os.listdir(PATCH_DIR)
             if re.match(r"^\d{4}-.*\.patch$", n)]
    return [os.path.join(PATCH_DIR, n) for n in sorted(names)]


def parse_patch(path: str) -> Tuple[str, str]:
    """Return ``(subject, commit_message)`` for a patch-queue file.

    The queue format is ``From:`` / ``Subject: [PATCH 000N] ...`` headers,
    a blank line, the body, then ``---`` and the diff. The commit message is
    subject + blank + body (the explanatory notes are kept as the commit body).
    """
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()
    subject = os.path.basename(path)
    body: List[str] = []
    seen_subject = False
    for line in lines:
        m = _SUBJECT_RE.match(line)
        if m:
            subject = m.group(1).strip()
            seen_subject = True
            continue
        if not seen_subject:
            continue
        if line.rstrip() == "---":
            break
        body.append(line)
    while body and not body[0].strip():
        body.pop(0)
    while body and not body[-1].strip():
        body.pop()
    message = subject + "\n"
    if body:
        message += "\n" + "\n".join(body) + "\n"
    return subject, message


def _slugify(text: str, limit: int = 40) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug[:limit].rstrip("-")) or "patch"


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------
def cmd_status(_args) -> int:
    if not _has_fork_repo():
        print("verilator fork repo not initialised: " + FORK_DIR)
        return 1
    base = _base_tag()
    cur = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], check=False)
    print("fork dir : " + FORK_DIR)
    print("branch   : " + cur.stdout.strip())
    print("upstream : " + _git(["remote", "get-url", "upstream"], check=False))
    print("base tag : " + str(base))
    base_sha = _base_commit(base)
    print("base sha : " + base_sha)
    log = _git(["log", "--format=%h %s", base_sha + "..HEAD"], check=False)
    for line in log.splitlines():
        print("  fork commit: " + line)
    dirty = _git(["status", "--porcelain", "--untracked-files=no"], check=False)
    print("worktree : " + ("dirty" if dirty.strip() else "clean"))
    if dirty.strip():
        for line in dirty.splitlines():
            print("  " + line)
    patches = _patch_files()
    print("patch queue: %d file(s)" % len(patches))
    for p in patches:
        subj, _msg = parse_patch(p)
        print("  %s  %s" % (os.path.basename(p), subj))
    return 0


def _apply_patch_queue(base: str, branch: str) -> Tuple[bool, str]:
    """Reset ``branch`` to ``base`` and replay ``patches/*.patch``."""
    patches = _patch_files()
    if not patches:
        return False, "no patch queue files in " + PATCH_DIR
    _run(["git", "checkout", "-q", "-B", branch, base])
    for idx, path in enumerate(patches, 1):
        subject, message = parse_patch(path)
        name = os.path.basename(path)
        proc = _run(["git", "apply", "--index", "--3way",
                     "--whitespace=nowarn", path], check=False)
        if proc.returncode != 0:
            return False, (
                "patch %d/%d failed: %s\n%s%s\n"
                "Resolve the conflict in the working tree, stage the resolved "
                "files with `git add <files>`, then run:\n"
                "  python scripts/verilator_fork.py continue\n"
                "or abort with: git checkout -f svstudio  (keeps old fork tip)"
                % (idx, len(patches), name, proc.stdout, proc.stderr))
        _run(["git", "commit", "-q", "--cleanup=verbatim", "-F", "-"],
             input_text=message)
        print("  applied patch %d/%d: %s (commit %s)"
              % (idx, len(patches), name,
                 _git(["log", "-1", "--format=%h"])))
    return True, ""


def cmd_sync(args) -> int:
    if not _has_fork_repo():
        print("verilator fork repo not initialised: " + FORK_DIR)
        return 1
    ref = args.ref
    dirty = _git(["status", "--porcelain", "--untracked-files=no"], check=False)
    if dirty.strip() and not args.force:
        print("working tree has uncommitted changes; commit/stash or pass "
              "--force:\n" + dirty)
        return 1
    old_base = _base_tag() or "unknown"
    old_tip = _git(["rev-parse", "HEAD"])
    print("fetching upstream %s ..." % ref)
    fetch_ok = False
    for spec in ("refs/tags/" + ref, "refs/heads/" + ref):
        proc = _run(["git", "fetch", "--depth", "1", "upstream",
                     "%s:refs/fork-fetch/%s" % (spec, ref.replace("/", "_"))],
                    check=False)
        if proc.returncode == 0:
            fetch_ok = True
            break
        err = proc.stderr
    if not fetch_ok:
        print("could not fetch %r from upstream:\n%s" % (ref, err))
        return 1
    base = _git(["rev-parse",
                 "refs/fork-fetch/" + ref.replace("/", "_") + "^{commit}"])
    print("upstream base commit: %s" % base)
    # Keep the old fork tip recoverable under backup/<old-base>.
    _run(["git", "branch", "-f", "backup/" + old_base.replace("/", "_"),
          old_tip], check=False)
    branch = "svstudio-" + ref.replace("/", "_") if ref != old_base else (
        "svstudio-rebuild")
    ok, err = _apply_patch_queue(base, branch)
    if not ok:
        _git(["config", "svstudio.pending-base", base])
        _git(["config", "svstudio.pending-ref", ref])
        print("\nSYNC CONFLICT\n" + err)
        print("old fork tip preserved at branch: backup/" + old_base)
        return 2
    return _finish_sync(base, ref, args.build)


def _finish_sync(base: str, ref: str, do_build: bool) -> int:
    _run(["git", "branch", "-M", FORK_BRANCH])
    _git(["config", "svstudio.basetag", ref])
    _git(["config", "--unset", "svstudio.pending-base"], check=False)
    _git(["config", "--unset", "svstudio.pending-ref"], check=False)
    _run(["git", "tag", "-f", "svstudio-base", base], check=False)
    print("\nsynced: fork branch '%s' = %s + %d patch(es)"
          % (FORK_BRANCH, ref, len(_patch_files())))
    print("  tip: " + _git(["log", "-1", "--format=%h %s"]))
    if do_build:
        script = os.path.join(FORK_DIR, "build_svstudio.sh")
        print("\nbuilding fork (build_svstudio.sh) ...")
        proc = _run(["bash", script], cwd=FORK_DIR, check=False)
        sys.stdout.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        if proc.returncode != 0:
            print("build failed (%d)" % proc.returncode)
            return 3
    return 0


def cmd_continue(_args) -> int:
    """Finish a conflicted ``sync`` after the user resolved and staged files."""
    if not _has_fork_repo():
        print("verilator fork repo not initialised: " + FORK_DIR)
        return 1
    base = _git(["config", "--get", "svstudio.pending-base"], check=False).strip()
    ref = _git(["config", "--get", "svstudio.pending-ref"], check=False).strip()
    if not base or not ref:
        print("no pending sync conflict (run `sync --ref <tag>` first)")
        return 1
    unresolved = _git(["diff", "--name-only", "--diff-filter=U"], check=False).strip()
    if unresolved:
        print("unresolved conflicted files:\n" + unresolved)
        return 1
    patches = _patch_files()
    applied = int(_git(["rev-list", "--count", base + "..HEAD"],
                       check=False).strip() or "0")
    if applied >= len(patches):
        print("all patches already committed; finishing sync")
        return _finish_sync(base, ref, False)
    staged = _git(["diff", "--cached", "--name-only"], check=False).strip()
    if staged:
        subject, message = parse_patch(patches[applied])
        print("committing resolved patch %d/%d: %s"
              % (applied + 1, len(patches), subject))
        _run(["git", "commit", "-q", "--cleanup=verbatim", "-F", "-"],
             input_text=message)
        applied += 1
    else:
        print("patch %d/%d is already present upstream (nothing to commit; "
              "delete its .patch file from the queue)" % (applied + 1, len(patches)))
    for idx, path in enumerate(patches[applied:], applied + 1):
        subject, message = parse_patch(path)
        name = os.path.basename(path)
        proc = _run(["git", "apply", "--index", "--3way",
                     "--whitespace=nowarn", path], check=False)
        if proc.returncode != 0:
            print("\nSYNC CONFLICT\n"
                  "patch %d/%d failed: %s\n%s%s\n"
                  "Resolve, `git add <files>`, then run `continue` again."
                  % (idx, len(patches), name, proc.stdout, proc.stderr))
            return 2
        _run(["git", "commit", "-q", "--cleanup=verbatim", "-F", "-"],
             input_text=message)
        print("  applied patch %d/%d: %s (commit %s)"
              % (idx, len(patches), name, _git(["log", "-1", "--format=%h"])))
    return _finish_sync(base, ref, False)


def cmd_export(_args) -> int:
    if not _has_fork_repo():
        print("verilator fork repo not initialised: " + FORK_DIR)
        return 1
    base = _base_commit(_base_tag())
    shas = _git(["rev-list", "--reverse", base + "..HEAD"]).split()
    if not shas:
        print("no fork commits on top of base; nothing to export")
        return 1
    existing = _patch_files()
    os.makedirs(PATCH_DIR, exist_ok=True)
    written = []
    for idx, sha in enumerate(shas, 1):
        subject = _git(["log", "-1", "--format=%s", sha])
        body = _git(["log", "-1", "--format=%b", sha])
        prefix = "%04d-" % idx
        # Keep the existing file name (stable patch identity) when possible.
        target = None
        for old in existing:
            if os.path.basename(old).startswith(prefix):
                target = old
                break
        if target is None:
            target = os.path.join(
                PATCH_DIR, prefix + _slugify(subject) + ".patch")
        # NOTE: raw stdout -- _git() strips trailing blank lines, and a diff
        # hunk often ends with a blank context line that must be preserved.
        diff_all = _run(["git", "diff-tree", "--no-commit-id", "--stat", "-p",
                         sha]).stdout
        parts = []
        parts.append("From: SVStudio <svstudio@localhost>\n")
        parts.append("Subject: [PATCH %04d] %s\n" % (idx, subject))
        parts.append("\n")
        if body.strip():
            parts.append(body.rstrip() + "\n\n")
        parts.append("Applies to: upstream verilator/verilator tag %s (pristine).\n"
                     % (_base_tag() or "?"))
        parts.append("Apply with: git apply patches/%s\n"
                     % os.path.basename(target))
        parts.append("---\n")
        parts.append(diff_all)
        with open(target, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("".join(parts))
        written.append(target)
        print("exported %s  <- %s %s" % (os.path.basename(target), sha[:9],
                                         subject))
    # Drop stale patch files that are no longer part of the queue.
    keep = set(os.path.basename(p) for p in written)
    removed = []
    for old in existing:
        if os.path.basename(old) not in keep:
            os.remove(old)
            removed.append(os.path.basename(old))
    for name in removed:
        print("removed stale " + name)
    print("exported %d patch(es) to %s" % (len(written), PATCH_DIR))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("status", help="show fork base, commits and patch queue")

    p_sync = sub.add_parser(
        "sync", help="rebase the fork onto an upstream tag/branch")
    p_sync.add_argument("--ref", required=True,
                        help="upstream tag/branch, e.g. v5.030 or master")
    p_sync.add_argument("--build", action="store_true",
                        help="run build_svstudio.sh after a clean sync")
    p_sync.add_argument("--force", action="store_true",
                        help="sync even with a dirty working tree")

    sub.add_parser("continue",
                   help="finish a conflicted sync after resolving conflicts")

    sub.add_parser("export-patches",
                   help="regenerate patches/*.patch from fork commits")

    args = ap.parse_args(argv)
    if args.cmd == "status":
        return cmd_status(args)
    if args.cmd == "sync":
        return cmd_sync(args)
    if args.cmd == "continue":
        return cmd_continue(args)
    if args.cmd == "export-patches":
        return cmd_export(args)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
