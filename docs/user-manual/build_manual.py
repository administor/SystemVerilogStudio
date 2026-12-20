# -*- coding: utf-8 -*-
"""Compile screenshots + manual text into a single PDF.

Workflow:
1. Import ``manual_content`` (Chinese text + chapter/section metadata).
2. For every section, embed the referenced screenshot as base64.
3. Build a standalone HTML with print-friendly CSS (page breaks, TOC,
   headers/footers, caption styling).
4. Use Playwright's Chromium to render the HTML to PDF.

Output: ``SV_Studio_User_Manual.pdf`` in the current directory.
"""
import base64
import os
import textwrap
import time
from datetime import date

from playwright.async_api import async_playwright

from manual_content import CHAPTERS, ENV, FAQ, INTRO, META, SHORTCUTS

HERE = os.path.dirname(os.path.abspath(__file__))
SHOT_DIR = os.path.join(HERE, "screenshots")
OUT = os.path.join(HERE, "SV_Studio_User_Manual.pdf")

# Optional: scale factor for screenshots. Larger = sharper, but PDF bigger.
IMG_WIDTH_PX = 860


_CSS = """
:root {
  --bg: #fff;
  --fg: #1a1a1a;
  --muted: #555;
  --accent: #0e639c;
  --border: #ddd;
  --cover-bg: #0e639c;
  --cover-fg: #fff;
}

@page {
  size: A4;
  margin: 64px 56px 64px 56px;
  @top-center { content: string(chapter); font-size: 10px; color: #777; }
  @bottom-center { content: counter(page); font-size: 10px; color: #777; }
}
@page cover {
  margin: 0;
  @top-center { content: none; }
  @bottom-center { content: none; }
}
@page toc {
  @top-center { content: "目录"; }
}

* { box-sizing: border-box; }
html, body {
  margin: 0;
  padding: 0;
  font-family: "Microsoft YaHei", "PingFang SC", "Hiragino Sans GB",
               "WenQuanYi Micro Hei", sans-serif;
  font-size: 11pt;
  line-height: 1.75;
  color: var(--fg);
}

.cover {
  page: cover;
  width: 210mm;
  height: 297mm;
  padding: 80px 60px;
  background: var(--cover-bg);
  color: var(--cover-fg);
  display: flex;
  flex-direction: column;
  justify-content: center;
  break-after: page;
}
.cover h1 {
  font-size: 42pt;
  margin: 0 0 18px 0;
  letter-spacing: 2px;
}
.cover .subtitle {
  font-size: 16pt;
  opacity: 0.92;
  margin-bottom: 60px;
}
.cover .meta {
  font-size: 11pt;
  opacity: 0.85;
  line-height: 2;
}
.cover .meta strong { display: inline-block; width: 80px; }

.toc-page {
  page: toc;
  break-after: page;
}
.toc-page h2 {
  margin-top: 0;
  padding-bottom: 8px;
  border-bottom: 2px solid var(--accent);
  color: var(--accent);
}
.toc-entry {
  display: flex;
  align-items: baseline;
  margin: 6px 0;
}
.toc-chapter {
  font-weight: bold;
  margin-top: 14px;
}
.toc-dots {
  flex: 1;
  border-bottom: 1px dotted #bbb;
  margin: 0 8px;
}
.toc-page-no { font-size: 10pt; color: var(--muted); }

h1.chapter-title {
  string-set: chapter content();
  font-size: 24pt;
  margin: 0 0 8px 0;
  color: var(--accent);
  break-before: page;
}
.chapter-intro {
  color: var(--muted);
  margin-bottom: 28px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--border);
}

h3.section-title {
  font-size: 15pt;
  margin: 28px 0 10px 0;
  color: var(--fg);
}
.section-desc { margin: 0 0 12px 0; color: var(--muted); }
.steps { margin: 0 0 14px 0; padding-left: 20px; }
.steps li { margin: 6px 0; }
.steps code, p code, td code {
  font-family: Consolas, "Courier New", monospace;
  background: #f3f4f6;
  padding: 1px 4px;
  border-radius: 3px;
  font-size: 10pt;
}

.figure {
  margin: 16px 0 28px 0;
  text-align: center;
}
.figure img {
  max-width: 100%;
  width: 820px;
  border: 1px solid var(--border);
  border-radius: 4px;
  box-shadow: 0 2px 10px rgba(0,0,0,0.08);
}
.figure .caption {
  margin-top: 8px;
  font-size: 10pt;
  color: var(--muted);
}
.figure .missing {
  display: inline-block;
  padding: 40px 60px;
  background: #f9f9f9;
  border: 2px dashed #ccc;
  color: #999;
}

.tip, .warn {
  padding: 10px 14px;
  margin: 12px 0 18px 0;
  border-left: 4px solid;
  border-radius: 3px;
  font-size: 10.5pt;
}
.tip { background: #f0f8ff; border-color: var(--accent); }
.warn { background: #fff8f0; border-color: #d9534f; }
.tip::before { content: "提示："; font-weight: bold; color: var(--accent); }
.warn::before { content: "注意："; font-weight: bold; color: #d9534f; }

.env-table, .shortcut-table, .faq-table {
  width: 100%;
  border-collapse: collapse;
  margin: 14px 0 22px 0;
}
.env-table th, .env-table td,
.shortcut-table th, .shortcut-table td,
.faq-table th, .faq-table td {
  border: 1px solid var(--border);
  padding: 8px 10px;
  text-align: left;
  vertical-align: top;
}
.env-table th, .shortcut-table th { background: #f7f8fa; }
.faq-table td:first-child { width: 30%; font-weight: bold; background: #f7f8fa; }
.shortcut-table td:first-child {
  font-family: Consolas, "Courier New", monospace;
  white-space: nowrap;
  width: 28%;
}

.preface { break-after: page; }
.preface h2 { color: var(--accent); border-bottom: 2px solid var(--accent); padding-bottom: 6px; }

a { color: var(--accent); text-decoration: none; }
.page-break { break-after: page; }
"""


def _embed_png(path: str) -> str:
    if not os.path.exists(path):
        return ""
    with open(path, "rb") as f:
        data = base64.b64encode(f.read()).decode("ascii")
    return f"data:image/png;base64,{data}"


def _html_for_section(section: dict, index: int) -> str:
    shot_name = section.get("shot")
    shot_path = os.path.join(SHOT_DIR, f"{shot_name}.png") if shot_name else None
    img_data = _embed_png(shot_path) if shot_path else ""
    figure = (
        f'<div class="figure"><img src="{img_data}" alt="{section["caption"]}" />'
        f'<div class="caption">图 {index}：{section["caption"]}</div></div>'
        if img_data
        else '<div class="figure"><span class="missing">（截图缺失）</span></div>'
    )

    steps = "\n".join(
        f"<li>{s}</li>" for s in section.get("steps", [])
    )
    body = f"""
<h3 class="section-title">{section["title"]}</h3>
<p class="section-desc">{section["desc"]}</p>
<ol class="steps">
{steps}
</ol>
{figure}
"""
    if "tip" in section:
        body += f'<div class="tip">{section["tip"]}</div>'
    if "warn" in section:
        body += f'<div class="warn">{section["warn"]}</div>'
    return body


def _render_toc() -> str:
    lines = ['<div class="toc-page"><h2>目录</h2>']
    for ch in CHAPTERS:
        lines.append(
            f'<div class="toc-entry toc-chapter">'
            f'<span>第 {ch["num"]} 章 {ch["title"]}</span>'
            f'</div>'
        )
        for sec in ch["sections"]:
            lines.append(
                f'<div class="toc-entry"><span style="margin-left: 20px;">'
                f'&nbsp;{sec["title"]}</span>'
                f'<span class="toc-dots"></span></div>'
            )
    lines.append('</div>')
    return "\n".join(lines)


def _render_preface() -> str:
    env_rows = "".join(
        f"<tr><td><strong>{k}</strong></td><td>{v}</td></tr>"
        for k, v in ENV
    )
    return f"""
<div class="preface">
<h2>前言</h2>
<p>{INTRO}</p>

<h3>适用环境与前提</h3>
<table class="env-table">
<tbody>
{env_rows}
</tbody>
</table>
</div>
"""


def _render_shortcuts() -> str:
    rows = "".join(
        f"<tr><td>{k}</td><td>{v}</td></tr>"
        for k, v in SHORTCUTS
    )
    return f"""
<div class="page-break"></div>
<h1 class="chapter-title">附录 A：快捷键速查</h1>
<table class="shortcut-table">
<thead><tr><th>快捷键</th><th>功能</th></tr></thead>
<tbody>
{rows}
</tbody>
</table>
"""


def _render_faq() -> str:
    rows = "".join(
        f"<tr><td>{q}</td><td>{a}</td></tr>"
        for q, a in FAQ
    )
    return f"""
<div class="page-break"></div>
<h1 class="chapter-title">附录 B：常见问题</h1>
<table class="faq-table">
<tbody>
{rows}
</tbody>
</table>
"""


def build_html() -> str:
    today = date.today().isoformat()
    chapters_html = []
    fig_index = 0
    for ch in CHAPTERS:
        sections_html = []
        for sec in ch["sections"]:
            fig_index += 1
            sections_html.append(_html_for_section(sec, fig_index))
        chapters_html.append(
            f'<h1 class="chapter-title">第 {ch["num"]} 章 {ch["title"]}</h1>\n'
            f'<p class="chapter-intro">{ch["intro"]}</p>\n'
            + "\n".join(sections_html)
        )

    cover = f"""
<div class="cover">
  <h1>{META["title"]}</h1>
  <div class="subtitle">{META["subtitle"]}</div>
  <div class="meta">
    <div><strong>版本</strong>{META["version"]}</div>
    <div><strong>日期</strong>{today}</div>
    <div><strong>读者</strong>{META["audience"]}</div>
  </div>
</div>
"""

    content = "\n".join([
        cover,
        _render_toc(),
        _render_preface(),
        *chapters_html,
        _render_shortcuts(),
        _render_faq(),
    ])

    return textwrap.dedent(f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>{META["title"]}</title>
<style>
{_CSS}
</style>
</head>
<body>
{content}
</body>
</html>
""")


async def build_pdf(html: str, output: str):
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        ctx = await browser.new_context()
        page = await ctx.new_page()
        await page.set_content(html, wait_until="networkidle")
        await page.wait_for_timeout(1200)
        await page.pdf(
            path=output,
            format="A4",
            print_background=True,
            margin={"top": "64px", "right": "56px", "bottom": "64px", "left": "56px"},
            display_header_footer=True,
            header_template='<div style="font-size:9px; color:#777; width:100%; text-align:center;"></div>',
            footer_template='<div style="font-size:9px; color:#777; width:100%; text-align:center;"><span class="pageNumber"></span> / <span class="totalPages"></span></div>',
        )
        await browser.close()


def main():
    html_path = os.path.join(HERE, "SV_Studio_User_Manual.html")
    print("== building HTML ==")
    html = build_html()
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"  wrote {html_path}")

    import asyncio
    print("== rendering PDF ==")
    start = time.time()
    asyncio.run(build_pdf(html, OUT))
    elapsed = time.time() - start
    size = os.path.getsize(OUT) / 1024 / 1024
    print(f"  wrote {OUT} ({size:.2f} MiB) in {elapsed:.1f}s")


if __name__ == "__main__":
    main()
