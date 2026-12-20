# 增量开发：语义精度 L2 + 真 Verilator 仿真

> 类型：增量开发（现有项目 SVStudio，commit `3a441c24` 之后）
> 路由判定：**中大型既有项目变更 → 增量 SOP**（PM 增量 PRD → 架构增量设计 → 工程师实现 → QA 测试）
> 运行时说明：本会话未暴露 `TeamCreate` / `Agent` 调度工具，故由主理人直接驱动各 SOP 阶段，产物以本文档 + 代码 + 测试承载。

---

## 1. 现状盘点（决定"补"什么）

| 能力 | 之前状态 | 结论 |
|------|---------|------|
| **L2 语义精度（pyslang）** | `SlangBackend.type_references()` 是 `NotImplementedError` 桩；`SVEngine.slang` 实例化后**从未被 `rename()` 调用**（死代码） | **真正缺口**：需实现真实 pyslang 解析 + 接入 rename |
| L2 实时诊断 | `diagnostics.py` 已实现跨文件"未知类型/pkg 引用"启发式诊断，并接到 LSP + Web | 已就绪，本文档不重写；其 docstring 明确"pyslang 可扩展 family(2)" |
| **真 Verilator 仿真** | `VerilatorSimulatorAdapter` + `verilator_runtime.py` + `run_verilator_uvm.py`（一键脚本，优雅降级）+ 多份 mock/门控测试 | **代码与测试均已齐备**；本次为"验证"而非"重写" |

沙箱硬约束（已确认）：无 `pyslang`、无 `verilator` 二进制、无 C/C++ 工具链 → 任何真执行必须**懒加载/可选 + 门控跳过**，测试走 mock。

---

## 2. 范围（本次交付）

### A. 语义精度 L2（核心新增）
1. 实现 `SlangBackend.type_references(project, type_name)`：构建 pyslang `Compilation` → `lookupName` → 收集引用；**任何 API/版本异常一律返回 `[]`**，由引擎回退 tree-sitter（绝不向调用方抛错）。
2. 新增 `SVEngine.semantic_references(type_name, project)`：slang 可用时优先，否则 tree-sitter 回退；返回 `(file, start, end)` 元组列表——作为 TYPE 重命名 / 未来"查找引用"的唯一来源。
3. `rename()` 的 `TYPE` 分支接入 slang：
   - 引用编辑用 `semantic_references`（精确、解析 `pkg::member`/typedef）。
   - **始终额外用 tree-sitter 保证声明名被重命名**（`_declaration_span`），即使 slang 漏报定义点也不会留下陈旧声明。
   - 跨 span 去重，避免重复编辑。
4. 新增 `_mk_edit_bytes` 辅助（按字节偏移建 `Edit`）。

### B. 真 Verilator 仿真（验证 + 补强测试）
1. 运行既有 Verilator 单测/编排测试确认全绿（mock 路径 + `shutil.which("verilator")` 门控的真机路径）。
2. 新增 `tests/unit/test_l2_semantic.py`：覆盖 slang 接入、回退、去重、Backend 选择安全性。

### 不做（避免过度投入，符合 ROADMAP 降级）
- 百万行全量后台索引（已降级为按需）。
- 完整 pyslang 类型系统接入 diagnostics family(2)（保留接口，本次仅打通 rename 这条最高价值链路）。
- Verilator UI Run 菜单的大改（适配器已注册，真机 `run_verilator_uvm.py` 已可用）。

---

## 3. 架构与调用流

```
SVEngine.rename(TYPE)
   ├─ slang 可用? ── 是 ─→ semantic_references()
   │                         ├─ SlangBackend.type_references()  (pyslang 精确实例)
   │                         │     └─ 异常 → 返回 [] → 回退 tree-sitter type_ref_nodes
   │                         └─ 合并 _declaration_span (tree-sitter, 保证声明名)
   │                     → _mk_edit_bytes 逐 span 生成 Edit
   └─ slang 不可用 → 原 tree-sitter 路径 (行为不变)
```

数据结构：`semantic_references` 返回 `List[Tuple[str, int, int]]` = `(file, start_byte, end_byte)`，与 `_mk_edit_bytes` 对齐。

---

## 4. 文件清单（本次变更）

| 文件 | 变更 |
|------|------|
| `svstudio/engine.py` | `SlangBackend.type_references` 由桩改为真实 best-effort 实现；新增 `SVEngine.semantic_references` / `_declaration_span` / `_mk_edit_bytes`；`rename()` TYPE 分支接入 slang |
| `tests/unit/test_l2_semantic.py` | **新增**：L2 语义精度单测（含 slang 接入/回退/去重/Backend 选择安全 + pyslang 真机门控测试） |

---

## 5. 验收

- ✅ `tests/unit` 全量：318 passed / 3 skipped（真 Verilator 门控）/ 0 failed。
- ✅ `test_l2_semantic.py`：11 用例全过（2 个 skip = 无 pyslang 环境）。
- ✅ 无 pyslang 时 `SVEngine(backend="slang")` 安全回退 tree-sitter。
- ✅ Verilator 适配器/一键脚本经既有测试验证：mock 路径断言编译命令构建、诊断解析、waiver 合并、并行/超时；真机路径在无 verilator 时 `skip`。
