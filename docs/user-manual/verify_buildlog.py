"""Visual check for the build console transcript.

Drives Run > 编译 in a headless browser and dumps what the debug console
actually renders, so we can prove the panel shows the full toolchain log
instead of a bare "成功".
"""
import asyncio
import os
import sys

from playwright.async_api import async_playwright

URL = "http://127.0.0.1:8765/"
ROOT = "C:/Users/AI/WorkBuddy/Claw/svstudio-demo/simple_counter"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshots")


async def run_compile(page, verbose):
    if verbose:
        await page.evaluate("() => { State.verboseLog = true; }")
    # doRunCompile asks for the top module through window.prompt.
    page.once("dialog", lambda d: asyncio.ensure_future(d.accept("counter_tb")))
    await page.evaluate("() => window.handleMenuAction('runCompile')")
    await page.wait_for_timeout(4000)
    return await page.evaluate(
        "() => (document.querySelector('#debugConsole')||{}).innerText || ''")


async def main():
    os.makedirs(OUT, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={"width": 1600, "height": 950})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(URL, wait_until="networkidle")
        await pg.evaluate(f"() => openProject({ROOT!r})")
        await pg.wait_for_timeout(2500)

        text = await run_compile(pg, verbose=False)
        print("=== 默认模式 debug console ===")
        print(text[:1800])
        await pg.screenshot(path=os.path.join(OUT, "60-build-log.png"))

        text_v = await run_compile(pg, verbose=True)
        print("\n=== 详细模式 debug console (前 2500 字符) ===")
        print(text_v[len(text):][:2500])
        await pg.screenshot(path=os.path.join(OUT, "61-build-log-verbose.png"))

        print("\njs_errors:", errs)
        print("默认模式行数:", len(text.splitlines()))
        print("详细模式新增行数:", len(text_v.splitlines()) - len(text.splitlines()))
        await b.close()


if __name__ == "__main__":
    if sys.platform.startswith("win"):
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    asyncio.run(main())
