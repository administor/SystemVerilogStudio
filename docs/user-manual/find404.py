"""Locate which feature action triggers a 404 request."""
import asyncio
from playwright.async_api import async_playwright

DEMO = "C:/Users/AI/WorkBuddy/Claw/svstudio-demo/simple_counter"
ACTIONS = [
    "runCompile", "runSimulate", "runLint", "runConfigSimulator", "debugWaveform",
    "regressGate", "regressReport", "gitShowChanges", "gitCommit", "gitBranch",
    "openAIChat", "openAppearanceDialog", "syncCloud",
    "showShortcuts", "showAbout", "checkUpdate", "formatDocument", "toggleVim",
]


async def main():
    hits = []
    async with async_playwright() as p:
        b = await p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 1480, "height": 920})
        pg.on("response", lambda r: hits.append((r.status, r.url)) if r.status >= 400 else None)
        pg.on("dialog", lambda d: asyncio.ensure_future(
            d.accept(DEMO if "根目录" in d.message else "")))
        await pg.goto("http://127.0.0.1:8765/", wait_until="networkidle")
        await pg.wait_for_timeout(1000)
        await pg.evaluate("window.handleMenuAction('openFolder')")
        await pg.wait_for_timeout(2500)
        await pg.evaluate(
            "document.querySelector(\"#explorerTree .tnode.file .label\")?.click()")
        await pg.wait_for_timeout(1500)

        for view in ("metrics", "recommend", "graph", "search", "explorer"):
            await pg.evaluate(f"switchView({view!r})")
            await pg.wait_for_timeout(900)
            if hits:
                print(f"[view {view}]", hits)
                hits.clear()

        for act in ACTIONS:
            before = len(hits)
            try:
                await pg.evaluate(f"window.handleMenuAction({act!r})")
            except Exception as e:
                print(f"[{act}] EXC {e}")
            await pg.wait_for_timeout(1400)
            await pg.evaluate(
                "(()=>{const d=document.getElementById('menuDialog');if(d)d.remove();"
                "const p=document.getElementById('palette');if(p)p.classList.add('hidden');})()")
            if len(hits) > before:
                for st, url in hits[before:]:
                    print(f"[{act}] {st} {url}")
        await b.close()
    if not hits:
        print("no failing requests")


asyncio.run(main())
