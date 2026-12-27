---
name: svstudio-ui-ux
description: Redesign and polish the SystemVerilogStudio web IDE UI/UX (visual hierarchy, consistency, accessibility, responsiveness, i18n in English default + German + Chinese) with real browser verification.
---

# SVStudio UI/UX polish

Use this to make the Studio interface look and feel like a modern commercial IDE while
keeping it 100% offline and multilingual (English default, Deutsch, 中文).

## Architecture defaults (DDD)

Follow `docs/ARCHITECTURE_GUIDELINES.md` by default: the frontend is the **presentation
layer** — it may validate input, call backend use cases and render DTOs, but must not own
domain/business rules (thresholds, gate logic, regression policy, path rules) or duplicate
them from Python. New interactions should map to an explicit application use case / API
route; UI strings live in `i18n.js` (en/de/zh) and visual values come from design tokens,
not scattered inline styles. See `svstudio-ddd-patterns` for the checklist.

## Files that define the UI

| File | Role |
|---|---|
| `svstudio/web/index.html` | Workbench DOM: menubar, activity bar, sidebar, editor, feature views, bottom panel, status bar, modals. Static text uses English defaults + `data-i18n*` keys. |
| `svstudio/web/app.js` | Rendering + interactions (menus, views, Monaco, search, wave/log, dialogs, status messages). |
| `svstudio/web/styles.css` | Base layout/theme variables (`:root` tokens) and component styles. |
| `svstudio/web/theme.css` | 2026-12 UI polish layer loaded after styles/dock — put new visual refinements here or in `styles.css` tokens. |
| `svstudio/web/app-dock.js`, `dock.css`, `popout.html` | Detachable panes / independent windows. |
| `svstudio/web/i18n.js` | `UI` (data-i18n keys), `PHRASES` (Chinese dynamic source → [en, de]), `TEMPLATES` (Chinese template with `{0}`), DOM observer + reverse translation on language switch. |

Compiled frontend assets are vendored offline under `svstudio/web/vendor/` — never add
CDN/external URLs.

## Design direction (use, don't invent a parallel style)

- **Tokens**: keep `:root` variables in `styles.css`/`theme.css`; consistent radius
  (6–8px), 4/8px spacing scale, 12–13px UI text, subtle borders, one accent (`#4daafc`),
  semantic severity colors. Dark theme primary; keep Monaco theme settings working
  (`vs-dark`, `vs`, `hc-black`, `hc-light`).
- **Hierarchy**: strong primary action per view, muted secondary text, clear empty states,
  hover/active/focus states. Every interactive element needs a visible `:focus-visible`.
- **Density**: IDE workbench layout stays compact; avoid oversized padding in panels,
  tables, trees, tabs, and dialogs.
- **Consistency**: buttons (`.codicon-btn`, `.welcome-btn`), inputs/selects, tabs, list
  rows, modals, tooltips, status bar must share radius/color/transition patterns.
- **Accessibility**: WCAG-ish contrast on text ≥ 4.5:1, keyboard navigable menus/modals,
  `aria-label`/`title` on icon-only buttons, no color-only status (pair icon/label).
- **Responsive**: verify at 1440×900 and ~1024×720; sidebar/panel widths clamp; text
  doesn't overflow; waveform/log split still usable.

## Known improvement targets (prioritize with user)

1. **Welcome / empty state**: already has quick-action tiles; polish cards, recent
   projects, and onboarding hints.
2. **Metrics / recommendations / graph / search views**: tables/lists lack visual rhythm,
   severity pills, sticky headers, empty/loading states, and graph canvas styling.
3. **Bottom panel**: problems/history/debug/lint/git/AI tabs styling and counts.
4. **Regression & coverage**: add clear regression dashboard (pass/fail/gate, per-test
   waveform links) and a coverage panel/view backed by `/api/...` or CLI reports.
5. **Settings dialog**: language/theme/font/vim/simulator params — group into sections,
   consistent labels, keyboard save/cancel.
6. **Status bar**: quick actions (compile/simulate/waveform) + language selector already
   present; add branch/file/issue affordances with tooltips.
7. **Micro-interactions**: transitions (120ms), hover states, subtle shadows, skeletons,
   copy-to-clipboard feedback, no layout shift.

## i18n rules (mandatory)

- Default `<html lang="en">`; `SV_I18N.SUPPORTED = ["en","de","zh"]`; `DEFAULT_LANG = "en"`.
- New static HTML element: add English text + `data-i18n="key"` and add `UI[key] = [en, de, zh]`.
- New JS-created Chinese text: add exact Chinese string to `PHRASES: { "中文": [en, de] }`
  (or `TEMPLATES` with `{0}` placeholders and call `t("中文模板 {0}", arg)`).
- Never translate editor content, `#logContent`, simulation/debug output: those containers
  use `data-no-i18n` / skip selectors in `i18n.js`.
- Language switch must immediately translate already-rendered dynamic text (reverse
  translation map). Test all three languages and check `SV_I18N.missingList()` is empty
  (language menu labels like 中文 are intentionally exempt via PHRASES).
- Language selection persists through `POST /api/settings {language}` and
  `UserSettings.language` (default `"en"`).

## Verification workflow (real browser)

Use Playwright MCP (`playwright` in `.mcp.json`) **or** a short Python Playwright script
against a running server (see `scripts/release_selftest.py` `step_ui` for a reliable
launcher pattern):

1. Start `python -m svstudio.cli web --root packaging/demo --port <free>` (or the AXI4
   project / frozen exe for release checks).
2. In the browser: open every activity view (explorer/metrics/recommend/graph/search/
   waveform/chat), open a file, open Preferences, open command palette, switch language
   through `en → de → zh → en`, trigger a dialog/modal, resize to 1024×720.
3. Assert: no `pageerror`, `#sbStatus` updates, `SV_I18N.missingList().length === 0`,
   no unintended Chinese in English UI outside user content/logs, screenshots reviewed at
   before/after.
4. Run GUI tests: `pytest tests/gui -q` (structural tests always run; human-flow tests
   need Chromium). Run `node --check svstudio/web/app.js svstudio/web/i18n.js`.
5. For release-facing UI changes rebuild the exe and run `scripts/release_selftest.py`.

## Acceptance checklist

- [ ] Visual hierarchy/material polish: spacing, type, contrast, states, hover/focus
- [ ] All views and modals checked in real browser; screenshots before/after
- [ ] English default; German + Chinese complete; no missing translations
- [ ] Offline only; no external URLs; no console/page errors
- [ ] Keyboard accessibility and aria labels for icon buttons
- [ ] 1440×900 and ~1024×720 layouts usable
- [ ] Tests updated (`tests/gui`, `tests/unit/test_user_settings.py`, structure tests)
- [ ] CHANGELOG/README updated; frozen exe rebuilt if needed
