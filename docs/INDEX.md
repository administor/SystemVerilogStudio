# 文档索引 / Documentation Index

本目录收录 SystemVerilogStudio 的架构、契约、规划与历史交付文档。为便于导航，按用途分类如下。

> 本项目由 AI 辅助开发，目前仍处于开发中（开发未完成）。版权所有 © 2026 Simon，All Rights Reserved By Simon。

---

## 1. 真相源（优先阅读）

| 文档 | 说明 |
|------|------|
| [INTERFACES.md](INTERFACES.md) | **接口契约真相源**（冻结 v0.1.0）——组件间通信的唯一契约 |
| [ROADMAP.md](ROADMAP.md) | 开发计划（重新审视 · 执行版），含原则 10 与当前缺口 |
| [ARCHITECTURE.md](ARCHITECTURE.md) | 架构总纲 |
| [ARCHITECTURE_GUIDELINES.md](ARCHITECTURE_GUIDELINES.md) | **DDD + 设计模式默认开发准则**（限界上下文、通用语言、分层、模式目录、评审清单） |
| [DEVELOPMENT_WORKFLOW.md](DEVELOPMENT_WORKFLOW.md) | **大型工程开发流程与持续 CI**（分支/PR、本地命令、CI 流水线、覆盖率门禁、发布流程） |
| [README.md](../README.md) | 项目主页：安装、用法、依赖、许可 |
| [CLAUDE.md](../CLAUDE.md) | AI 协作开发指南：分层、命令、工程铁律、Skills/MCP/提示词索引 |
| [.workbuddy/skills/systemverilog-studio/SKILL.md](../.workbuddy/skills/systemverilog-studio/SKILL.md) | WorkBuddy 工程总纲 Skill（架构铁律、命令、MCP、CI/交付、UVM 坑） |
| [.workbuddy/prompts/](../.workbuddy/prompts/) | WorkBuddy 提示词模板（feature / design-review / coverage / regression / release / ui-review） |

## 2. 架构与设计

| 文档 | 说明 |
|------|------|
| [ARCHITECTURE-CORE.md](ARCHITECTURE-CORE.md) | 目标 Core 架构（冻结草案 v0.1.0），定义 core = 语义模型 |
| [ARCHITECTURE_MODULES.md](ARCHITECTURE_MODULES.md) | 模块地图（Module Map） |
| [DESIGN-PHILOSOPHY.md](DESIGN-PHILOSOPHY.md) | 设计哲学（团队共识：五支柱 + 五铁律） |
| [ADRS.md](ADRS.md) | 架构决策记录（云端协同重构平台） |
| [SUITE.md](SUITE.md) | SV 开发套件总纲 |
| [CLOUD_ARCHITECTURE.md](CLOUD_ARCHITECTURE.md) | 云端协同扩展架构 |
| [cloud/P0_DESIGN.md](cloud/P0_DESIGN.md) | 云端 P0 基座设计 |

## 3. 规划与需求（历史快照）

| 文档 | 说明 |
|------|------|
| [ENHANCED_IDE_PROMPT.md](ENHANCED_IDE_PROMPT.md) | 跨平台 IDE 开发需求（增强版） |
| [PLAN_next.md](PLAN_next.md) | 实施计划（已执行完，ARCHIVED） |
| [PLAN_structure_framework_gui.md](PLAN_structure_framework_gui.md) | 结构优化 + 总体框架 + 拟人 GUI 测试实施计划 |
| [PRD-commercial-incremental.md](PRD-commercial-incremental.md) | 增量 PRD：商用化 |
| [PRD-standalone-delivery.md](PRD-standalone-delivery.md) | 增量 PRD：多平台独立运行 · 四证闸门 |
| [DESIGN-commercial-incremental.md](DESIGN-commercial-incremental.md) | 增量设计：商用化 |
| [DESIGN-standalone-delivery.md](DESIGN-standalone-delivery.md) | 增量设计：独立运行契约 |

## 4. 交付概览与报告（历史记录）

| 文档 | 说明 |
|------|------|
| [OVERVIEW.md](OVERVIEW.md) | 总体框架 + 拟人 GUI 测试交付总览 |
| [OVERVIEW-commercial-incremental.md](OVERVIEW-commercial-incremental.md) | 商用化增量交付概览 |
| [OVERVIEW-standalone-delivery.md](OVERVIEW-standalone-delivery.md) | 原则 10 · 独立运行交付概览 |
| [GOALS-REVIEW-2026-11-08.md](GOALS-REVIEW-2026-11-08.md) | 开发目标梳理（现状校正版） |
| [incremental-l2-verilator.md](incremental-l2-verilator.md) | 增量开发：语义精度 L2 + 真 Verilator 仿真 |
| [test-report-real-verilator-2026-08-05.md](test-report-real-verilator-2026-08-05.md) | 测试报告：真 Verilator 仿真 + 菜单自测 |
| [uvm-selftest-hardening-2026-08-08.md](uvm-selftest-hardening-2026-08-08.md) | UVM 自测硬化 + 类名统一 |

## 5. 问题复现与修复记录

| 文档 | 说明 |
|------|------|
| [GUI_ISOLATION_FIX.md](GUI_ISOLATION_FIX.md) | 全量测试套件回归修复（2026-07-20） |
| [UVM_GUI_REPRODUCE.md](UVM_GUI_REPRODUCE.md) | 用 GUI 验证 UVM 例子的复现指导 |

## 6. 用户手册

`user-manual/` 目录含 62 页 PDF 手册、HTML 版与自动化截图脚本，详见该目录 README。

---

> 说明：第 3–5 节为历史过程文档，供追溯决策上下文；日常开发以第 1 节真相源为准。
