"""Capture SV Studio UI screenshots for the user manual via Playwright.

Drives the running webapp at http://127.0.0.1:8765/ and saves one PNG per
feature step into screenshots/. Every menu entry of every menu is exercised so
the manual can document the whole product, not just the happy path.

Resilient by design: each step is wrapped in ``safe()`` so one failure never
aborts the run, and overlays are dismissed afterwards so a stale modal cannot
poison the following screenshots. Failures are collected into
capture.errors.txt and printed at the end.
"""
import asyncio
import os
import traceback

from playwright.async_api import async_playwright

BASE = "http://127.0.0.1:8765/"
DEMO = "C:/Users/AI/WorkBuddy/Claw/svstudio-demo/simple_counter"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshots")
os.makedirs(OUT, exist_ok=True)

ERRORS = []
TAKEN = []


async def shot(page, name):
    await page.screenshot(path=os.path.join(OUT, name + ".png"))
    TAKEN.append(name)
    print(f"  [shot] {name}")


async def dismiss_overlays(page):
    """Close any modal/menu left open so the next step's clicks are not
    intercepted by a stale overlay (palette, menu dropdown, ad-hoc dialog)."""
    await page.evaluate(
        "(() => {"
        "  const pal = document.getElementById('palette');"
        "  if (pal) pal.classList.add('hidden');"
        "  const ctx = document.getElementById('ctxmenu');"
        "  if (ctx) ctx.classList.add('hidden');"
        "  const dlg = document.getElementById('menuDialog');"
        "  if (dlg) dlg.remove();"
        "  if (typeof closeAllMenus === 'function') closeAllMenus();"
        "})()"
    )
    await page.wait_for_timeout(120)


async def safe(page, label, coro):
    try:
        await coro()
    except Exception as e:  # noqa: BLE001 - we want every failure recorded
        ERRORS.append(f"{label}: {e}")
        traceback.print_exc()
    finally:
        try:
            await dismiss_overlays(page)
        except Exception:
            pass


async def open_menu(page, menu):
    await page.click(f"#menubar .menu-btn[data-menu='{menu}']")
    try:
        await page.wait_for_selector(f"#menu-{menu}:visible", timeout=3000)
    except Exception:
        pass
    await page.wait_for_timeout(250)


async def menu_shot(page, menu, name):
    await open_menu(page, menu)
    await shot(page, name)
    await page.evaluate("closeAllMenus()")
    await page.wait_for_timeout(120)


async def act_shot(page, action, name, wait=800, panel=None):
    """Trigger a menu action and screenshot whatever it produced."""
    await page.evaluate(f"window.handleMenuAction({action!r})")
    await page.wait_for_timeout(wait)
    if panel:
        await page.evaluate("togglePanel(true)")
        try:
            await page.click(f".ptab[data-ptab='{panel}']", timeout=3000)
        except Exception as e:
            ERRORS.append(f"panel {panel}: {e}")
        await page.wait_for_timeout(450)
    await shot(page, name)


async def panel_shot(page, tab, name):
    await page.evaluate("togglePanel(true)")
    await page.click(f".ptab[data-ptab='{tab}']", timeout=3000)
    await page.wait_for_timeout(600)
    await shot(page, name)


async def view_shot(page, view, name, wait=900):
    await page.evaluate(f"switchView({view!r})")
    await page.wait_for_timeout(wait)
    await shot(page, name)
    await page.evaluate("switchView('explorer')")
    await page.wait_for_timeout(300)


async def open_file(page, filename):
    node = page.locator("#explorerTree .tnode.file .label", has_text=filename).first
    await node.click()
    await page.wait_for_selector(".monaco-editor", timeout=10000)
    await page.wait_for_timeout(700)


async def main():
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        context = await browser.new_context(
            viewport={"width": 1480, "height": 920}, device_scale_factor=1.5)

        async def on_dialog(dialog):
            msg = dialog.message or ""
            if "根目录" in msg:
                await dialog.accept(DEMO)
            elif "提交信息" in msg or "commit" in msg.lower():
                await dialog.dismiss()  # never actually commit from the manual run
            else:
                await dialog.accept("")

        context.on("dialog", on_dialog)
        page = await context.new_page()
        page.on("pageerror", lambda e: ERRORS.append(f"pageerror: {e}"))
        page.on("console", lambda m: ERRORS.append(f"console.error: {m.text}")
                if m.type == "error" else None)

        print("== loading app ==")
        await page.goto(BASE, wait_until="networkidle")
        await page.wait_for_selector("#menubar .menu-btn", timeout=15000)
        await page.wait_for_timeout(800)

        # ---- 1. Getting started ----------------------------------------
        await safe(page, "welcome", lambda: shot(page, "01-welcome"))
        await safe(page, "menu-file", lambda: menu_shot(page, "file", "02-menu-file"))
        await safe(page, "open-folder",
                   lambda: act_shot(page, "openFolder", "03-project-open", wait=1800))
        await page.wait_for_selector("#explorerTree .tnode", timeout=10000)
        await page.wait_for_timeout(600)
        await safe(page, "explorer", lambda: shot(page, "04-explorer-tree"))

        # ---- 2. Editing -------------------------------------------------
        await safe(page, "open-counter", lambda: open_editor_step(page))
        await safe(page, "tabs", lambda: tabs_step(page))
        await safe(page, "ctxmenu", lambda: ctx_menu_step(page))
        await safe(page, "find", lambda: editor_cmd_step(
            page, "actions.find", "08-editor-find"))
        await safe(page, "replace", lambda: editor_cmd_step(
            page, "editor.action.startFindReplaceAction", "09-editor-replace"))
        await safe(page, "rename", lambda: rename_step(page))
        await safe(page, "format",
                   lambda: act_shot(page, "formatDocument", "11-format", wait=900))
        await safe(page, "vim", lambda: vim_step(page))
        await safe(page, "save",
                   lambda: act_shot(page, "save", "13-save-status", wait=900))
        await safe(page, "menu-edit", lambda: menu_shot(page, "edit", "14-menu-edit"))

        # ---- 3. Navigation & views --------------------------------------
        await safe(page, "menu-view", lambda: menu_shot(page, "view", "15-menu-view"))
        await safe(page, "metrics", lambda: view_shot(page, "metrics", "16-metrics"))
        await safe(page, "recommend", lambda: view_shot(page, "recommend", "17-recommend"))
        await safe(page, "graph", lambda: view_shot(page, "graph", "18-graph", wait=2400))
        await safe(page, "search", lambda: search_step(page))
        await safe(page, "palette-cmd", lambda: palette_step(page, "cmd", "20-palette-cmd"))
        await safe(page, "palette-file", lambda: palette_step(page, "file", "21-palette-file"))

        # ---- 4. Compile / simulate / lint --------------------------------
        await safe(page, "menu-run", lambda: menu_shot(page, "run", "22-menu-run"))
        await page.evaluate(
            "fetch('/api/config',{method:'POST',headers:{'Content-Type':'application/json'},"
            "body:JSON.stringify({simulator:'iverilog'})})")
        await page.wait_for_timeout(300)
        await safe(page, "cfg-sim", lambda: act_shot(
            page, "runConfigSimulator", "23-config-simulator", wait=900))
        await safe(page, "cfg-filelist", lambda: act_shot(
            page, "runConfigFilelist", "24-config-filelist", wait=900))
        await safe(page, "cfg-params", lambda: act_shot(
            page, "runConfigParams", "25-config-params", wait=900))
        await safe(page, "compile", lambda: act_shot(
            page, "runCompile", "26-compile", wait=2800, panel="debug"))
        await safe(page, "simulate", lambda: act_shot(
            page, "runSimulate", "27-simulate", wait=3200, panel="debug"))
        await safe(page, "lint", lambda: act_shot(
            page, "runLint", "28-lint", wait=2200, panel="lint"))
        await safe(page, "problems", lambda: panel_shot(page, "problems", "29-problems-panel"))
        await safe(page, "wave", lambda: act_shot(
            page, "debugWaveform", "30-waveform", wait=900, panel="debug"))
        await safe(page, "bp", lambda: act_shot(
            page, "debugBreakpoints", "31-debug-breakpoints", wait=700))
        await safe(page, "dist", lambda: act_shot(
            page, "debugDist", "32-debug-dist", wait=700))
        await safe(page, "dbgcfg", lambda: act_shot(
            page, "debugConfig", "33-debug-config", wait=700))
        # Autorun opens its own "工具检查" modal -- that modal *is* the shot, so
        # do not try to switch panel tabs underneath it.
        await safe(page, "autorun", lambda: act_shot(
            page, "autorun", "34-autorun", wait=1500))

        # ---- 5. Regression -----------------------------------------------
        await safe(page, "menu-regress", lambda: menu_shot(page, "regress", "35-menu-regress"))
        await safe(page, "reg-list", lambda: act_shot(
            page, "regressConfigList", "36-regress-config-list", wait=900))
        await safe(page, "reg-jobs", lambda: act_shot(
            page, "regressConfigJobs", "37-regress-jobs", wait=800))
        await safe(page, "reg-mode", lambda: act_shot(
            page, "regressModeLocal", "38-regress-mode", wait=800))
        await safe(page, "reg-run", lambda: act_shot(
            page, "regressRun", "39-regress-run", wait=12000, panel="debug"))
        await safe(page, "reg-report", lambda: act_shot(
            page, "regressReport", "40-regress-report", wait=1500))
        await safe(page, "reg-gate", lambda: act_shot(
            page, "regressGate", "41-regress-gate", wait=800))

        # ---- 6. Git --------------------------------------------------------
        await safe(page, "menu-git", lambda: menu_shot(page, "git", "42-menu-git"))
        await safe(page, "git-diff", lambda: act_shot(
            page, "gitShowChanges", "43-git-diff", wait=1600, panel="git"))
        await safe(page, "git-commit", lambda: act_shot(
            page, "gitCommit", "44-git-commit", wait=1000))
        await safe(page, "git-push", lambda: act_shot(
            page, "gitPushPull", "45-git-pushpull", wait=2500))
        await safe(page, "git-branch", lambda: act_shot(
            page, "gitBranch", "46-git-branch", wait=1200))

        # ---- 7. AI ---------------------------------------------------------
        await safe(page, "menu-ai", lambda: menu_shot(page, "ai", "47-menu-ai"))
        await safe(page, "ai-chat", lambda: act_shot(
            page, "openAIChat", "48-ai-chat", wait=1400))

        # ---- 8. Settings ----------------------------------------------------
        await safe(page, "menu-settings", lambda: menu_shot(page, "settings", "49-menu-settings"))
        await safe(page, "appearance", lambda: appearance_step(page))
        await safe(page, "sync", lambda: act_shot(page, "syncCloud", "51-sync-cloud", wait=1500))

        # ---- 9. Help ---------------------------------------------------------
        await safe(page, "menu-help", lambda: menu_shot(page, "help", "52-menu-help"))
        await safe(page, "shortcuts", lambda: act_shot(
            page, "showShortcuts", "53-shortcuts", wait=800))
        await safe(page, "about", lambda: act_shot(page, "showAbout", "54-about", wait=1000))
        await safe(page, "update", lambda: act_shot(
            page, "checkUpdate", "55-check-update", wait=1200))

        # ---- 10. Panels --------------------------------------------------------
        await safe(page, "history", lambda: panel_shot(page, "history", "56-panel-history"))
        await safe(page, "panel-ai", lambda: panel_shot(page, "ai", "57-panel-ai"))

        await browser.close()

    with open(os.path.join(OUT, "..", "capture.errors.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(ERRORS) if ERRORS else "no errors\n")
    print(f"== done: {len(TAKEN)} screenshots, {len(ERRORS)} issues ==")
    for e in ERRORS[:40]:
        print(" -", e)


# ---- step helpers --------------------------------------------------------
async def open_editor_step(page):
    await open_file(page, "counter.sv")
    await shot(page, "05-editor")


async def tabs_step(page):
    await open_file(page, "alu.sv")
    await shot(page, "06-tabs-multi")


async def ctx_menu_step(page):
    box = await page.locator(".monaco-editor").bounding_box()
    await page.mouse.click(box["x"] + box["width"] * 0.4,
                           box["y"] + box["height"] * 0.4, button="right")
    await page.wait_for_timeout(500)
    await shot(page, "07-editor-ctxmenu")
    await page.keyboard.press("Escape")
    await page.wait_for_timeout(200)


async def editor_cmd_step(page, cmd, name):
    await page.evaluate(f"if(window._ed) window._ed.trigger('source',{cmd!r});")
    await page.wait_for_timeout(700)
    await shot(page, name)
    await page.keyboard.press("Escape")
    await page.wait_for_timeout(200)


async def rename_step(page):
    box = await page.locator(".monaco-editor").bounding_box()
    await page.mouse.dblclick(box["x"] + box["width"] * 0.4,
                              box["y"] + box["height"] * 0.4)
    await page.wait_for_timeout(200)
    await page.keyboard.press("F2")
    await page.wait_for_timeout(600)
    await shot(page, "10-rename")
    await page.keyboard.press("Escape")  # cancel -- keep the demo file intact
    await page.wait_for_timeout(200)


async def vim_step(page):
    await page.evaluate("toggleVim()")
    await page.wait_for_timeout(900)
    await shot(page, "12-vim")
    await page.evaluate("toggleVim()")  # back to normal editing
    await page.wait_for_timeout(400)


async def search_step(page):
    await page.evaluate("switchView('search')")
    await page.wait_for_timeout(500)
    await page.fill("#searchQuery", "cnt")
    await page.click("#searchBtn")
    await page.wait_for_timeout(1000)
    await shot(page, "19-search")
    await page.evaluate("switchView('explorer')")
    await page.wait_for_timeout(300)


async def palette_step(page, mode, name):
    await page.evaluate(f"openPalette({mode!r})")
    await page.wait_for_timeout(600)
    await shot(page, name)
    await page.keyboard.press("Escape")
    await page.wait_for_timeout(200)


async def appearance_step(page):
    await page.evaluate("openAppearanceDialog()")
    await page.wait_for_timeout(800)
    await shot(page, "50-appearance")


if __name__ == "__main__":
    asyncio.run(main())
