"""Quick smoke check: vis global + command palette after the fixes."""
import asyncio
from playwright.async_api import async_playwright

URL = "http://127.0.0.1:8765/"
DEMO = "C:/Users/AI/WorkBuddy/Claw/svstudio-demo/simple_counter"


async def main():
    errs = []
    async with async_playwright() as p:
        b = await p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 1480, "height": 920})
        pg.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
        pg.on("dialog", lambda d: asyncio.ensure_future(
            d.accept(DEMO if "根目录" in d.message else "")))
        await pg.goto(URL, wait_until="networkidle")
        await pg.wait_for_timeout(1500)

        vis = await pg.evaluate(
            "() => typeof vis + '|' + (window.vis ? Object.keys(window.vis).slice(0,6).join(',') : '')")
        print("vis global:", vis)
        monaco = await pg.evaluate("() => typeof monaco")
        print("monaco global:", monaco)

        # open project
        await pg.evaluate("window.handleMenuAction('openFolder')")
        await pg.wait_for_timeout(3000)
        tree = await pg.evaluate("() => document.querySelectorAll('#explorerTree .tnode').length")
        print("tree nodes:", tree)

        # graph view
        await pg.click('[data-view="graph"]')
        await pg.wait_for_timeout(2500)
        canvas = await pg.evaluate(
            "() => { const c = document.querySelector('#graphViewCanvas canvas'); return c ? c.width + 'x' + c.height : 'no-canvas'; }")
        print("graph canvas:", canvas)
        gj = await pg.evaluate(
            "() => { const g = window.State && State.graphJson; return g ? 'nodes=' + g.nodes.length + ' edges=' + g.edges.length : 'no-graphJson'; }")
        print("graph data:", gj)

        # command palette
        await pg.keyboard.press("Control+Shift+P")
        await pg.wait_for_timeout(900)
        pal = await pg.evaluate(
            "() => { const n = document.querySelector('#palette'); return (n.classList.contains('hidden') ? 'hidden' : 'open') + '|rows=' + document.querySelectorAll('#paletteList .pitem').length; }")
        print("palette:", pal)
        await pg.keyboard.press("Escape")
        await pg.wait_for_timeout(400)
        pal2 = await pg.evaluate(
            "() => document.querySelector('#palette').classList.contains('hidden') ? 'closed' : 'STILL-OPEN'")
        print("palette after Esc:", pal2)

        print("errors:", errs or "none")
        await b.close()


asyncio.run(main())
