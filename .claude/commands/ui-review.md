---
description: Review and polish the SystemVerilogStudio UI/UX (visual design, accessibility, i18n)
argument-hint: [view-or-page or "all"]
---
Use the `svstudio-ui-ux` skill.

目标：对 $ARGUMENTS 进行界面审查与美化（未指定则审查全部 Studio 界面）。

要求：
1. 先用 Playwright 打开 `svstudio web --root packaging/demo`（或指定工程），对
   explorer / metrics / recommend / graph / search / waveform+log / panels / modals /
   preferences 逐屏截图（1440×900 与 1024×720）。
2. 按 `svstudio-ui-ux` 的设计原则列出具体问题：层级、间距、对比度、状态、空态、
   响应式、键盘可访问性、图标/按钮一致性。
3. 落地修改 `svstudio/web/{index.html,styles.css,theme.css,app.js,i18n.js}`：
   - 所有新文案必须提供 English（默认）/ Deutsch / 中文 三种翻译；
   - 离线、无外链；保持已有功能与测试选择器不回归。
4. 改完重跑浏览器检查（三语切换、无 pageerror、`SV_I18N.missingList()` 为空）、
   `pytest tests/gui tests/unit/test_user_settings.py -q`、`node --check svstudio/web/app.js svstudio/web/i18n.js`。
5. 汇报 before/after 截图路径、变更摘要与验证结果；不要提交除非我要求。
