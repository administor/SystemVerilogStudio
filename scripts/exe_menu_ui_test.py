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
"""Full menu / UI acceptance for the frozen SystemVerilogStudio.exe.

Drives the real frontend that the frozen executable serves and walks *every*
menu entry of the top menu bar (Project / Code / Understand / Verify / Debug /
Collaborate / View / Help), including sub-menu entries.

For each entry the test asserts:

  * the menu opens and every item is reachable,
  * clicking the item does not raise a ``pageerror`` or a console error,
  * the application stays responsive afterwards (backend still answers).

Native OS file dialogs and the process-terminating entries are recorded as
SKIP with an explicit reason instead of being faked.

Usage::

    python scripts/exe_menu_ui_test.py \
      --base http://127.0.0.1:8899 \
      --report deliverables/software-company/2026-12-27/exe-menu-ui.json

Exit code 0 iff no check failed.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import time
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MENUS = ["project", "code", "understand", "verify", "debug", "collaborate",
         "ui", "help"]

#: Items that open a native OS dialog, terminate the process or spawn an
#: external browser window - they cannot be asserted inside the DOM.
#: Labels are the *runtime* (i18n-translated) menu labels.
SKIP_LABELS = {
    "Open File": "native OS file dialog",
    "Open Folder": "native OS folder dialog",
    "Exit": "terminates the application",
    "Close Folder": "closes the project (state changing)",
    "Close Project": "closes the project (state changing)",
    "打开文件": "native OS file dialog",
    "打开文件夹": "native OS folder dialog",
    "退出": "terminates the application",
    "关闭文件夹": "closes the project (state changing)",
    "关闭项目": "closes the project (state changing)",
    "使用说明": "opens an external window",
    "报告问题": "opens an external browser window",
}


class MenuTest:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.checks: List[Dict[str, Any]] = []
        self.screenshots: List[str] = []
        self.errors: List[str] = []
        self.menu_summary: List[Dict[str, Any]] = []
        self.out_dir = os.path.join(
            ROOT, "deliverables", "software-company", "2026-12-27")
        os.makedirs(self.out_dir, exist_ok=True)

    # --- reporting -------------------------------------------------------
    def check(self, name: str, ok: bool, detail: str = "",
              skipped: bool = False) -> bool:
        tag = "SKIP" if skipped else ("PASS" if ok else "FAIL")
        self.checks.append({"name": name, "ok": bool(ok), "status": tag,
                            "detail": str(detail)[:400]})
        print("  [%s] %s%s" % (tag, name,
                               (" - " + detail) if detail else ""), flush=True)
        return bool(ok)

    # --- helpers ---------------------------------------------------------
    def dismiss(self, page) -> None:
        """Close any modal the menu item opened (JS removal - pointer events
        on a native OS dialog would block the following clicks)."""
        try:
            page.evaluate("""() => {
                const d = document.getElementById('menuDialog');
                if (d) d.remove();
                const p = document.getElementById('palette');
                if (p) p.classList.add('hidden');
                const r = document.getElementById('refactorPreview');
                if (r) r.classList.add('hidden');
            }""")
        except Exception:
            pass
        page.wait_for_timeout(120)

    def open_menu(self, page, name: str) -> bool:
        """Open a top-level menu via JS click (immune to modal overlays)."""
        try:
            page.evaluate("""(name) => {
                if (typeof closeAllMenus === 'function') closeAllMenus();
                const b = document.querySelector('button.menu-btn[data-menu="' + name + '"]');
                if (b) b.click();
            }""", name)
            page.wait_for_timeout(250)
            dd = page.locator("#menu-%s" % name)
            return dd.count() > 0 and dd.is_visible()
        except Exception:
            return False

    def run(self) -> int:
        from playwright.sync_api import sync_playwright

        pw_tmp = os.path.join(self.out_dir, "_pw_tmp")
        os.makedirs(pw_tmp, exist_ok=True)
        os.environ["TMP"] = pw_tmp
        os.environ["TEMP"] = pw_tmp

        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.on("pageerror", lambda e: self.errors.append("pageerror: %s" % e))
            page.on("console", lambda m: self.errors.append("console.error: %s" % m.text)
                    if m.type == "error" else None)
            try:
                page.goto(self.args.base + "/", timeout=60000)
                page.wait_for_selector("#menubar", timeout=30000)
                page.wait_for_timeout(1200)
                self._orig_lang = self._read_language()
                self.check("frontend served by the frozen exe",
                           page.locator("button.menu-btn").count() == len(MENUS),
                           "%d top-level menus" % page.locator("button.menu-btn").count())

                for menu in MENUS:
                    self._test_menu(page, menu)

                # Application still alive and backend responsive.
                alive = page.evaluate("() => !!document.getElementById('menubar')")
                self.check("app alive after full menu sweep", bool(alive))
                self._restore_language()
                try:
                    import urllib.request
                    with urllib.request.urlopen(self.args.base + "/api/status",
                                                timeout=10) as resp:
                        ok = resp.status == 200
                    self.check("backend responsive after full menu sweep", ok)
                except Exception as exc:
                    self.check("backend responsive after full menu sweep", False, repr(exc))

                self.check("zero page errors / console errors",
                           not self.errors, "; ".join(self.errors[:4]))
            finally:
                browser.close()

        return self._write_report()

    def _read_language(self) -> str:
        try:
            import urllib.request
            with urllib.request.urlopen(self.args.base + "/api/settings",
                                        timeout=10) as resp:
                return str(json.loads(resp.read().decode("utf-8")).get("language") or "en")
        except Exception:
            return "en"

    def _restore_language(self) -> None:
        """Undo the language switch performed by the View menu test."""
        orig = getattr(self, "_orig_lang", "en")
        try:
            import urllib.request
            body = json.dumps({"language": orig}).encode("utf-8")
            req = urllib.request.Request(
                self.args.base + "/api/settings", data=body, method="POST",
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10):
                pass
            self.check("language restored after menu sweep", True, orig)
        except Exception as exc:
            self.check("language restored after menu sweep", False, repr(exc))

    def _test_menu(self, page, menu: str) -> None:
        opened = self.open_menu(page, menu)
        if not opened:
            self.check("menu opens: %s" % menu, False, "dropdown not visible")
            return
        self.check("menu opens: %s" % menu, True)
        shot = os.path.join(self.out_dir, "menu-%s.png" % menu)
        try:
            page.screenshot(path=shot, full_page=False)
            self.screenshots.append(shot)
        except Exception:
            pass

        items = page.evaluate(
            """(menu) => {
                const dd = document.getElementById('menu-' + menu);
                if (!dd) return [];
                const out = [];
                for (const el of dd.children) {
                    if (!el.classList.contains('menu-item')) continue;
                    const label = (el.querySelector('span') || {}).textContent || '';
                    const kids = [];
                    const sub = el.querySelector('.menu-submenu');
                    if (sub) {
                        for (const k of sub.children) {
                            if (!k.classList.contains('menu-item')) continue;
                            kids.push((k.querySelector('span') || {}).textContent || '');
                        }
                    }
                    out.push({label: label.trim(), sub: kids});
                }
                return out;
            }""", menu)
        self.menu_summary.append({"menu": menu, "items": len(items)})
        self.check("menu has items: %s" % menu, len(items) > 0,
                   "%d entries" % len(items))

        for entry in items:
            label = entry.get("label") or ""
            kids = entry.get("sub") or []
            if kids:
                for kid in kids:
                    self._click_item(page, menu, label + " > " + kid, kid, True)
            else:
                self._click_item(page, menu, label, label, False)

    def _click_item(self, page, menu: str, title: str, label: str,
                    is_sub: bool) -> None:
        if label in SKIP_LABELS:
            self.check("menu item: %s" % title, False,
                       "SKIP: " + SKIP_LABELS[label], skipped=True)
            return
        before = len(self.errors)
        try:
            if not self.open_menu(page, menu):
                self.check("menu item: %s" % title, False, "menu not open")
                return
            clicked = page.evaluate("""({menu, label, isSub}) => {
                const dd = document.getElementById('menu-' + menu);
                if (!dd) return false;
                const norm = (s) => (s || '').replace(/\\s+/g, ' ').trim();
                const direct = Array.from(dd.children)
                    .filter(el => el.classList.contains('menu-item'));
                for (const el of direct) {
                    const span = el.querySelector('span');
                    const own = norm(span ? span.textContent : '');
                    if (isSub) {
                        const sub = el.querySelector('.menu-submenu');
                        if (!sub) continue;
                        const kids = Array.from(sub.children)
                            .filter(k => k.classList.contains('menu-item'));
                        const hit = kids.find(k => norm(
                            (k.querySelector('span') || {}).textContent) === label);
                        if (hit) { hit.click(); return true; }
                    } else if (own === label) {
                        el.click();
                        return true;
                    }
                }
                return false;
            }""", {"menu": menu, "label": label, "isSub": is_sub})
            if not clicked:
                self.check("menu item: %s" % title, False, "item not found")
                return
            page.wait_for_timeout(700)
            new_errors = self.errors[before:]
            self.check("menu item: %s" % title, not new_errors,
                       "; ".join(new_errors[:2]))
        except Exception as exc:
            self.check("menu item: %s" % title, False, repr(exc)[:200])
        finally:
            self.dismiss(page)

    def _write_report(self) -> int:
        passed = sum(1 for c in self.checks if c["ok"] and c["status"] != "SKIP")
        skipped = sum(1 for c in self.checks if c["status"] == "SKIP")
        failed = [c["name"] for c in self.checks
                  if not c["ok"] and c["status"] != "SKIP"]
        rep = {
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "base": self.args.base,
            "menus": self.menu_summary,
            "checks": self.checks,
            "passed": passed,
            "skipped": skipped,
            "failed": failed,
            "total": len(self.checks),
            "all_pass": not failed and bool(self.checks),
            "screenshots": self.screenshots,
            "page_errors": self.errors,
        }
        path = self.args.report
        if not os.path.isabs(path):
            path = os.path.join(ROOT, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(rep, fh, indent=2, ensure_ascii=False)
        print("RESULT: %s (%d passed, %d skipped, %d failed)" % (
            "PASS" if rep["all_pass"] else "FAIL",
            passed, skipped, len(failed)))
        print("report:", path)
        return 0 if rep["all_pass"] else 1


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Menu/UI acceptance for the frozen exe")
    ap.add_argument("--base", default="http://127.0.0.1:8899")
    ap.add_argument("--report", default="deliverables/software-company/2026-12-27/exe-menu-ui.json")
    args = ap.parse_args(argv)
    print("SystemVerilogStudio frozen exe menu/UI acceptance")
    print("  base:", args.base)
    return MenuTest(args).run()


if __name__ == "__main__":
    raise SystemExit(main())
