"""Exercise every menu action and report which ones misbehave.

For each action we record: JS exceptions, failed HTTP requests, whether the UI
reacted at all (status bar text / dialog / panel change). Output is a table we
use both to fix bugs and to decide what deserves a manual screenshot.
"""
import asyncio
import json
import os

from playwright.async_api import async_playwright

BASE = "http://127.0.0.1:8765/"
DEMO = "C:/Users/AI/WorkBuddy/Claw/svstudio-demo/simple_counter"
HERE = os.path.dirname(os.path.abspath(__file__))

# action -> friendly name (menu path)
ACTIONS = [
    ("openFile", "文件 > 打开文件"),
    ("openProject", "文件 > 打开项目"),
    ("save", "文件 > 保存"),
    ("saveAll", "文件 > 保存全部"),
    ("saveProjectAs", "文件 > 另存项目为"),
    ("closeFolder", "文件 > 关闭文件夹"),
    ("closeProject", "文件 > 关闭项目"),
    ("exitApp", "文件 > 退出"),
    ("toggleSidebar", "视图 > 资源管理器"),
    ("togglePanel", "视图 > 底部面板"),
    ("formatDocument", "编辑 > 格式化文档"),
    ("autorun", "运行 > Autorun"),
    ("runCompile", "运行 > 编译"),
    ("runSimulate", "运行 > 仿真"),
    ("runStop", "运行 > 停止"),
    ("runLint", "运行 > 静态检查"),
    ("debugWaveform", "运行 > 调试 > 波形调试"),
    ("debugDist", "运行 > 调试 > 分布调试"),
    ("debugBreakpoints", "运行 > 调试 > 断点管理"),
    ("debugConfig", "运行 > 调试 > 调试配置"),
    ("runConfigSimulator", "运行 > 配置 > 仿真器选择"),
    ("runConfigFilelist", "运行 > 配置 > Filelist"),
    ("runConfigParams", "运行 > 配置 > 仿真参数"),
    ("runConfigSave", "运行 > 配置 > 保存配置"),
    ("regressRun", "回归 > 运行回归"),
    ("regressStop", "回归 > 停止回归"),
    ("regressModeLocal", "回归 > 回归方式 > 本机"),
    ("regressModeCluster", "回归 > 回归方式 > 集群"),
    ("regressConfigList", "回归 > 回归配置 > 回归列表"),
    ("regressConfigTimeout", "回归 > 回归配置 > 超时设置"),
    ("regressConfigJobs", "回归 > 回归配置 > 并发数"),
    ("regressConfigSave", "回归 > 回归配置 > 保存配置"),
    ("regressReport", "回归 > 查看报告"),
    ("regressGate", "回归 > 设置门禁"),
    ("gitShowChanges", "Git > 查看更改"),
    ("gitCommit", "Git > 提交"),
    ("gitPushPull", "Git > 推送/拉取"),
    ("gitBranch", "Git > 分支管理"),
    ("openAIChat", "AI > 打开 AI 聊天"),
    ("syncCloud", "设置 > 同步云端"),
    ("showShortcuts", "帮助 > 快捷键参考"),
    ("showAbout", "帮助 > 关于 SV Studio"),
    ("checkUpdate", "帮助 > 检查更新"),
]

SKIP_DESTRUCTIVE = {"exitApp", "closeFolder", "closeProject", "regressRun"}

# Actions whose entire effect is a *native* OS dialog. A headless browser shows
# nothing, so "no visible reaction" is the correct outcome, not a bug.
NATIVE_UI = {"openFile"}

# Fingerprint of everything a menu action could plausibly change. Compared
# before/after so we can tell "the UI did something" from "nothing happened".
SIG_JS = """() => {
  const vis = (el) => !!(el && el.offsetParent !== null);
  const d = document.getElementById('menuDialog');
  const pal = document.getElementById('palette');
  const q = (s) => document.querySelector(s);
  return {
    status: ((q('#statusMsg') || {}).textContent || '').slice(0, 120),
    dialog: d ? (d.innerText || '').replace(/\\s+/g, ' ').slice(0, 160) : '',
    palette: pal ? !pal.classList.contains('hidden') : false,
    view: Array.from(document.querySelectorAll('.view'))
            .filter((v) => v.style.display !== 'none' && vis(v))
            .map((v) => v.id).join(','),
    activity: (q('.activity-item.active') || {}).title || '',
    panel: vis(q('#panel')),
    panelTab: (q('.panel-tab.active') || {}).textContent || '',
    panelLen: ((q('#panel') || {}).innerText || '').length,
    tabs: Array.from(document.querySelectorAll('.tab'))
            .map((t) => t.textContent.trim()).join('|').slice(0, 200),
    domLen: document.body.innerHTML.length,
  };
}"""


async def main():
    report = []
    async with async_playwright() as pw:
        b = await pw.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = await b.new_context(viewport={"width": 1480, "height": 920})

        async def on_dialog(d):
            msg = d.message or ""
            if "根目录" in msg:
                await d.accept(DEMO)
            else:
                await d.accept("")

        ctx.on("dialog", on_dialog)
        pg = await ctx.new_page()

        errs, bad_http = [], []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
        pg.on("response", lambda r: bad_http.append(f"{r.status} {r.url}") if r.status >= 400 else None)

        await pg.goto(BASE, wait_until="networkidle")
        await pg.wait_for_selector("#menubar .menu-btn", timeout=15000)
        await pg.evaluate("window.handleMenuAction('openFolder')")
        await pg.wait_for_selector("#explorerTree .tnode", timeout=15000)
        await pg.evaluate(
            "document.querySelector(\"#explorerTree .tnode.file .label\")?.click()")
        await pg.wait_for_timeout(1500)
        errs.clear(); bad_http.clear()

        for act, label in ACTIONS:
            if act in SKIP_DESTRUCTIVE:
                report.append({"action": act, "menu": label, "status": "skipped (destructive)"})
                continue
            errs.clear(); bad_http.clear()
            before = await pg.evaluate(SIG_JS)
            try:
                await pg.evaluate(f"window.handleMenuAction({act!r})")
            except Exception as e:
                report.append({"action": act, "menu": label, "status": "THREW",
                               "detail": str(e)[:200]})
                continue
            await pg.wait_for_timeout(1300)
            sig = await pg.evaluate(SIG_JS)
            after = sig["status"]
            dlg = sig["dialog"]
            # "Reacted" means *any* observable change: status bar text, an open
            # dialog/palette, a different active view or panel tab, or simply a
            # different amount of DOM. The old check only looked at the status
            # bar and produced a flood of false "no-visible-reaction" reports.
            reacted = any(before.get(k) != sig.get(k) for k in sig) or bool(dlg)
            if errs:
                status = "ERRORS"
            elif reacted:
                status = "ok"
            elif act in NATIVE_UI:
                status = "ok (native dialog)"
            else:
                status = "no-visible-reaction"
            entry = {"action": act, "menu": label, "status": status,
                     "status_text": after[:100], "dialog": dlg[:120],
                     "changed": [k for k in sig if before.get(k) != sig.get(k)]}
            if errs:
                entry["js_errors"] = errs[:3]
            if bad_http:
                entry["http"] = bad_http[:3]
            report.append(entry)
            # clean up whatever the action opened
            await pg.evaluate(
                "(()=>{const d=document.getElementById('menuDialog');if(d)d.remove();"
                "const p=document.getElementById('palette');if(p)p.classList.add('hidden');"
                "if(typeof closeAllMenus==='function')closeAllMenus();})()")
            await pg.wait_for_timeout(150)

        await b.close()

    out = os.path.join(HERE, "probe_all.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(f"{'ACTION':<24}{'STATUS':<22}MENU")
    for r in report:
        print(f"{r['action']:<24}{r['status']:<22}{r['menu']}")
    print("\n--- problems ---")
    for r in report:
        if r["status"] in ("THREW", "ERRORS", "no-visible-reaction"):
            print(f"* {r['action']} ({r['menu']}): {r['status']}")
            for k in ("detail", "js_errors", "http", "status_text"):
                if r.get(k):
                    print(f"    {k}: {r[k]}")


asyncio.run(main())
