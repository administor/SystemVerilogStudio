---
name: svstudio-ddd-patterns
description: Apply Domain-Driven Design and design-pattern guidelines to SystemVerilogStudio designs, feature implementations, refactors and code reviews by default.
---

# SVStudio DDD & design patterns

Use this skill whenever designing, implementing, refactoring, reviewing or debugging
SystemVerilogStudio code. The full mandatory standard is
`docs/ARCHITECTURE_GUIDELINES.md`; this skill is the quick operational checklist.

## Quick workflow

1. **Frame the use case**
   - Who calls it (UI / CLI / LSP / extension / cloud) and what is the observable outcome?
   - Which bounded context owns it? (refactoring & language model, analysis & insight,
     project & config, verification & toolchain, application orchestration, extension
     platform, collaboration & cloud, delivery/presentation).
   - Name concepts using the ubiquitous language glossary; register new terms before using
     near-synonyms.

2. **Model before code (lightweight DDD)**
   - Value objects: immutable facts (`frozen=True` dataclasses / plain immutable tuples),
     e.g. spans, options, diagnostics, filters, version.
   - Entities/aggregates: identity + invariants (Project, RefactorRun, Job, Extension).
   - Domain services: stateless pure computations (rename engine, metrics, graph,
     recommendations, regression gate decision, waveform parsing/rendering).
   - Application use case: orchestration steps in `SVStudio` / `StudioApp` / a new service —
     validate input, load config/aggregate, call domain + ports, record result, return DTO.
   - Ports & ACL adapters: any subprocess/tool/storage/HTTP boundary gets an explicit port
     and adapter; translate external output into domain DTOs; keep `is_available()` truthful.

3. **Check dependency direction**
   - Domain must not import adapters, webapp, CLI, subprocess, SQLite, HTTP or frontend code.
   - Presentation (`webapp.py`, `cli.py`, `server.py`, `desktop.py`, `svstudio/web/*`) is thin:
     validation + DTO + call use case + render. No business rules in routes/JS.
   - Dependencies point inward; cross-context communication goes through ports/events.

4. **Pick the minimal pattern set**
   - Multi-implementation tool/mode → **Strategy** + **Adapter** + **Registry/Factory**
   - Stable facade over use cases → **Facade** + **Composition Root/DI** (`StudioApp`)
   - Persistence → **Repository** port; boundary data → **Value Object / DTO / Assembler**
   - Undo/snapshot → **Command + Memento** (existing `HistoryStore`)
   - Cross-module notification → existing **Observer/EventBus** only when decoupling is real
   - Long-running work → **State / Job** application service with explicit states,
     progress and real cancellation (kill subprocess/raise cancel) — no fake stop
   - Configurable rules/thresholds → pure **Policy/Rule** functions or registry
   - Rule of Three; composition over inheritance; inject dependencies; avoid pattern for
     pattern's sake.

5. **Red flags to stop and fix**
   - God class/module mixing parsing + I/O + HTTP + persistence
   - Anemic domain with business rules in handlers/frontend/adapters
   - New global mutable state, implicit singleton or service locator
   - Leaking raw tool output/absolute paths/exit codes across boundaries
   - Single-implementation interface / pure forwarding layer / speculative abstraction
   - Fake buttons, fake cancel, silent fallback, misleading menu labels
   - Duplicated rules across backend and frontend

6. **Prove it**
   - Pure domain unit tests (fast, no I/O); port contract tests; adapter failure/probe tests;
     application/e2e tests for use cases and cancellation/error paths.
   - Public contract change → update `docs/INTERFACES.md` + `tests/contract/` first.
   - UI change → i18n en/de/zh, design tokens, Playwright/HTTP acceptance where applicable.
   - Finish with the review checklist in `docs/ARCHITECTURE_GUIDELINES.md §7` and update
     `CHANGELOG.md`.

## Design note template (include in plan/final response for non-trivial changes)

```
Use case:
Bounded context:
Glossary terms:
Domain model (VO/Entity/Domain service):
Application service / use case:
Ports & adapters (ACL):
Patterns chosen (and why minimal):
Layer placement & dependency check:
Tests:
```
