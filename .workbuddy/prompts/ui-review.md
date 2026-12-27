---
description: 审查与美化 SystemVerilogStudio UI/UX（视觉、可访问性、en/de/zh i18n）
argument-hint: <视图或页面或 all>
---
使用 `systemverilog-studio` skill。

目标：$ARGUMENTS（默认全部 Studio 界面）。

要求：
1. 启动 `python -m svstudio.cli web --root packaging/demo` 并用 Playwright（1440×900 与 1024×720）逐屏截图：explorer / metrics / recommend / graph / search / waveform+log / panels / modals / preferences。
2. 检查离线零外链、design tokens（`svstudio/web/theme.css`）、状态栏快捷入口、菜单与弹窗可访问性。
3. 新增可见文案必须在 `svstudio/web/i18n.js` 同步 en/de/zh（代码/日志区标 `data-no-i18n`）。
4. `node --check svstudio/web/*.js` 与 `make gui-test` 全通过；附截图与 console/pageerror 结论。
