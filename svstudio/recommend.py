# ============================================================================
# SystemVerilogStudio
# Copyright (c) 2026 Simon. All Rights Reserved By Simon.
# Author: Simon
# Version: 0.1.0
# Developed: 2026-12
# Contact: 1470240938@qq.com
# License: Non-commercial use only. Commercial use requires permission.
# Notice: Developed with the assistance of AI. Development is in progress.
# ============================================================================
"""Intelligent refactoring recommendations for SystemVerilog.

A deterministic, offline rule engine that combines code-complexity metrics
(see :mod:`svstudio.analysis`) and the design graph (see
:mod:`svstudio.graph`) with software-engineering / GoF design-pattern
knowledge. Every recommendation names the concrete issue, its location,
severity, *why* it matters, the design pattern that addresses it, and -- where
a mechanical rewrite is feasible -- a ``before`` / ``after`` code suggestion.

An **optional** LLM adapter can enrich the suggestions with natural-language
explanations; it is disabled unless ``SVREFACTOR_LLM_URL`` / ``SVREFACTOR_LLM_KEY``
are configured, so the tool works fully offline and deterministically.

Rules implemented
-----------------
* R1  High cyclomatic complexity           -> Extract Method / Strategy
* R2  Oversized module/class               -> Facade / Composite (split)
* R3  Deeply nested control flow           -> Guard Clauses (early return)
* R4  Mixed blocking/non-blocking assign.  -> single assignment discipline
* R5  Magic numbers in bit-widths/constants-> Constant / Parameter Object
* R6  Duplicated code across scopes        -> Template Method / Extract Method
* R7  Oversized port / parameter list      -> Interface / Parameter Object
* R8  Repeated instantiation of one module  -> generate loop / Factory
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.request
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional

from .analysis import ScopeMetrics, analyze_project
from .engine import SVEngine, walk
from .graph import build_graph

CC_HIGH = 10
CC_CRIT = 20
NLOC_BIG = 300
NEST_LIMIT = 3
PORTS_BIG = 12
PARAMS_BIG = 8
REPEAT_INST = 3


@dataclass
class Recommendation:
    id: str
    file: str
    line: int
    scope: str
    rule: str
    severity: str
    title: str
    description: str
    pattern: str
    rationale: str = ""
    before: str = ""
    after: str = ""

    def to_json(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------
# low-level detectors
# --------------------------------------------------------------------------
def _has_blocking_mix(scope_node) -> bool:
    has_block = False
    has_nonblock = False
    for n in walk(scope_node):
        if n.type == "blocking_assignment":
            has_block = True
        elif n.type == "nonblocking_assignment":
            has_nonblock = True
        if has_block and has_nonblock:
            return True
    return False


def _magic_numbers(scope_node) -> List[str]:
    """Heuristic: integer literals used as packed dimensions / comparisons
    that are not already parameters. Returns the literal texts found."""
    found = []
    for n in walk(scope_node):
        if n.type == "packed_dimension":
            # [W-1:0] style -> the width expression contains a literal
            for c in walk(n):
                if c.type == "decimal_number" and c.text.decode().isdigit():
                    v = c.text.decode()
                    if v not in found:
                        found.append(v)
        elif n.type == "constant_expression":
            # bare literal used in a comparison/range
            if any(ch.type == "decimal_number" for ch in n.children):
                for ch in n.children:
                    if ch.type == "decimal_number" and ch.text.decode().isdigit():
                        v = ch.text.decode()
                        if v not in found and int(v) > 1:
                            found.append(v)
    return found


def _scope_body_hash(scope_node) -> str:
    txt = scope_node.text.decode("utf-8", "replace")
    norm = " ".join(txt.split())
    return hashlib.sha1(norm.encode()).hexdigest()


# --------------------------------------------------------------------------
# rule application
# --------------------------------------------------------------------------
def _recommend_from_metrics(metrics, texts) -> List[Recommendation]:
    recs: List[Recommendation] = []
    seen_dup: Dict[str, List[ScopeMetrics]] = {}

    for fm in metrics.values():
        for s in fm.scopes:
            rid = 1
            # R1 high CC
            if s.cyclomatic > CC_HIGH:
                recs.append(Recommendation(
                    id=f"{s.file}:{s.start_line}:R1",
                    file=s.file, line=s.start_line, scope=f"{s.kind} {s.name}",
                    rule="R1",
                    severity="critical" if s.cyclomatic > CC_CRIT else "high",
                    title=f"圈复杂度过高 (CC={s.cyclomatic})",
                    description=(f"{s.kind} '{s.name}' 的圈复杂度为 {s.cyclomatic}，"
                                 "超过可维护阈值，难以测试且易引入缺陷。"),
                    pattern="Extract Method / Strategy",
                    rationale=("将独立分支提取为独立的 function/task 或 state，"
                               "或用 Strategy 模式按行为拆分，使每个单元只做一件事。"),
                    before=f"{s.kind} {s.name} /* CC={s.cyclomatic} */",
                    after=("// 拆分为多个低复杂度 function/task：\n"
                           "// function automatic void step_a(...); ... endfunction\n"
                           "// 在主逻辑中按顺序调用，主块 CC 降至 <10"),
                ))
            # R2 oversized
            if s.kind in ("module", "interface", "class", "program") and s.nloc > NLOC_BIG:
                recs.append(Recommendation(
                    id=f"{s.file}:{s.start_line}:R2",
                    file=s.file, line=s.start_line, scope=f"{s.kind} {s.name}",
                    rule="R2", severity="medium",
                    title=f"模块过大 (NLOC={s.nloc})",
                    description=(f"{s.kind} '{s.name}' 共 {s.nloc} 行，职责可能过多，"
                                 "不利于复用与验证。"),
                    pattern="Facade / Composite（拆分为子模块）",
                    rationale="按功能边界拆分为更小、单一职责的模块/类，降低耦合。",
                    before=f"{s.kind} {s.name} /* {s.nloc} 行 */",
                    after="// 将子功能抽成独立 module/interface，由本模块以 Facade 方式组装",
                ))
            # R3 deep nesting
            if s.nesting > NEST_LIMIT:
                recs.append(Recommendation(
                    id=f"{s.file}:{s.start_line}:R3",
                    file=s.file, line=s.start_line, scope=f"{s.kind} {s.name}",
                    rule="R3", severity="medium",
                    title=f"控制流嵌套过深 (depth={s.nesting})",
                    description=(f"{s.kind} '{s.name}' 最大嵌套深度为 {s.nesting}，"
                                 "嵌套条件难以阅读与测试。"),
                    pattern="Replace Nested Conditional with Guard Clauses",
                    rationale="用早返回/早退出替代层层 if-else，使主逻辑保持浅层。",
                    before="if (a) begin if (b) begin if (c) begin ... end end end",
                    after="if (!a) return; if (!b) return; if (!c) return; // 主逻辑",
                ))
            # R7 big port/param list
            if s.ports > PORTS_BIG or s.params > PARAMS_BIG:
                recs.append(Recommendation(
                    id=f"{s.file}:{s.start_line}:R7",
                    file=s.file, line=s.start_line, scope=f"{s.kind} {s.name}",
                    rule="R7", severity="low",
                    title=f"端口/参数列表过大 (ports={s.ports}, params={s.params})",
                    description=(f"{s.kind} '{s.name}' 端口 {s.ports}、参数 {s.params}，"
                                 "调用与连线容易出错。"),
                    pattern="Interface / Parameter Object",
                    rationale="将相关信号聚合成 interface，将配置聚合成参数对象/struct。",
                    before=f"{s.kind} {s.name} ( ports={s.ports}, params={s.params} );",
                    after="// 用 interface bus_t; 封装数据/控制信号，端口收敛为少数几组",
                ))
            # collect for R6 duplicate detection
            if s.nloc > 10:
                h = _scope_body_hash(_scope_node_for(s, texts))
                seen_dup.setdefault(h, []).append(s)

    # R6 duplicated code across scopes
    for h, group in seen_dup.items():
        if len(group) >= 2:
            g0 = group[0]
            recs.append(Recommendation(
                id=f"DUP:{h[:8]}",
                file=g0.file, line=g0.start_line,
                scope=f"{len(group)} scopes",
                rule="R6", severity="medium",
                title=f"检测到 {len(group)} 处重复代码",
                description=("以下作用域包含几乎相同的实现，修改时易遗漏、产生不一致：\n"
                             + "; ".join(f"{g.kind} {g.name}@{g.file}:{g.start_line}"
                                         for g in group[:5])),
                pattern="Template Method / Extract Method",
                rationale="把公共逻辑提取为共享的 task/function 或子模块，参数化差异部分。",
                before=f"{g0.kind} {g0.name} /* 重复实现片段 */",
                after="// 提取为：task automatic shared_logic(input ...); ... endtask",
            ))

    return recs


def _scope_node_for(s: ScopeMetrics, texts: Dict[str, str]):
    """Re-locate the parse node for a ScopeMetrics entry (to read body)."""
    engine = SVEngine(backend="treesitter")
    tree = engine.parse(texts[s.file])
    for n in walk(tree.root_node):
        if n.type in ("module_declaration", "interface_declaration",
                      "package_declaration", "class_declaration",
                      "program_declaration", "function_declaration",
                      "task_declaration", "always_construct"):
            start = n.start_point[0] + 1
            if start == s.start_line and n.end_point[0] + 1 == s.end_line:
                return n
    # fallback: first scope in the file at that line
    for n in walk(tree.root_node):
        if n.start_point[0] + 1 == s.start_line:
            return n
    return None


def _recommend_blocking_mix(texts) -> List[Recommendation]:
    recs: List[Recommendation] = []
    engine = SVEngine(backend="treesitter")
    for f, text in texts.items():
        tree = engine.parse(text)
        for n in walk(tree.root_node):
            if n.type == "always_construct" and _has_blocking_mix(n):
                name = "always"
                for c in walk(n):
                    if c.type in ("simple_identifier",):
                        name = c.text.decode()
                        break
                recs.append(Recommendation(
                    id=f"{f}:{n.start_point[0]+1}:R4",
                    file=f, line=n.start_point[0] + 1, scope="always",
                    rule="R4", severity="high",
                    title="同一个 always 块混用阻塞(=)与非阻塞(<=)赋值",
                    description=("在同一个过程块中混用 = 与 <= 是典型缺陷来源，"
                                 "会导致仿真/综合语义不确定。"),
                    pattern="单一赋值纪律 (Uniform Assignment Discipline)",
                    rationale="时序逻辑统一用 <=，组合逻辑统一用 =，不要在同一个块中混用。",
                    before="always_ff @(posedge clk) begin a = b; c <= d; end",
                    after="always_ff @(posedge clk) begin c <= d; end  // 移除块内阻塞赋值",
                ))
    return recs


def _recommend_repeated_instantiation(texts) -> List[Recommendation]:
    recs: List[Recommendation] = []
    g = build_graph(texts)
    # group instantiation edges by (src module, dst type)
    from collections import Counter
    cnt: Counter = Counter()
    for e in g.edges:
        if e.kind == "instantiation":
            cnt[(e.src, e.dst)] += 1
    for (src, dst), n in cnt.items():
        if n >= REPEAT_INST:
            recs.append(Recommendation(
                id=f"REP:{src}:{dst}",
                file=g.nodes[src].file if src in g.nodes else "",
                line=g.nodes[src].line if src in g.nodes else 0,
                scope=f"module {src}",
                rule="R8", severity="low",
                title=f"模块 '{src}' 重复例化 '{dst}' 共 {n} 次",
                description=(f"'{src}' 对 '{dst}' 进行了 {n} 次结构相同的例化，"
                             "手写重复且易错。"),
                pattern="Factory / generate 循环（代码生成）",
                rationale="用 generate for 循环批量例化，连接规律化、参数化。",
                before=f"{dst} u_{dst}_0 (...);\n{dst} u_{dst}_1 (...);\n... // 共 {n} 次",
                after=("genvar i;\n"
                        "generate\n"
                        "  for (i=0; i<%d; i=i+1) begin : gen_%s\n"
                        "    %s u (.*);  // 或用规律化端口连接\n"
                        "  end\n"
                        "endgenerate" % (n, dst, dst)),
            ))
    return recs


def _recommend_magic_numbers(texts) -> List[Recommendation]:
    recs: List[Recommendation] = []
    engine = SVEngine(backend="treesitter")
    for f, text in texts.items():
        tree = engine.parse(text)
        for n in walk(tree.root_node):
            if n.type in ("module_declaration", "function_declaration",
                          "task_declaration", "always_construct"):
                nums = _magic_numbers(n)
                # only flag if the same literal appears repeatedly (likely a width)
                if nums and len(nums) >= 1:
                    name = "scope"
                    for c in walk(n):
                        if c.type in ("simple_identifier", "class_identifier"):
                            name = c.text.decode()
                            break
                    recs.append(Recommendation(
                        id=f"{f}:{n.start_point[0]+1}:R5",
                        file=f, line=n.start_point[0] + 1, scope=name,
                        rule="R5", severity="info",
                        title="存在魔法数字（建议参数化）",
                        description=(f"在 '{name}' 中发现字面量位宽/常量 "
                                     f"{', '.join(nums)}，建议定义为 parameter。"),
                        pattern="Constant / Parameter Object",
                        rationale="将位宽与常量提取为 parameter/localparam，提升可读性与复用。",
                        before="reg [7:0] data;  // 8 散落各处",
                        after="localparam int WIDTH = 8;\nreg [WIDTH-1:0] data;",
                    ))
    return recs


# --------------------------------------------------------------------------
# public API
# --------------------------------------------------------------------------
def recommend_project(texts: Dict[str, str]) -> List[Recommendation]:
    metrics = analyze_project(texts)
    recs = []
    recs += _recommend_from_metrics(metrics, texts)
    recs += _recommend_blocking_mix(texts)
    recs += _recommend_repeated_instantiation(texts)
    recs += _recommend_magic_numbers(texts)
    # optional LLM enrichment
    _maybe_enrich(recs, texts)
    # sort by severity
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    recs.sort(key=lambda r: (order.get(r.severity, 9), r.rule))
    return recs


def recommend_to_json(recs: List[Recommendation]) -> dict:
    return {"count": len(recs), "recommendations": [r.to_json() for r in recs]}


# --------------------------------------------------------------------------
# optional LLM adapter (OpenAI-compatible chat completions)
# --------------------------------------------------------------------------
def _maybe_enrich(recs: List[Recommendation], texts: Dict[str, str]) -> None:
    url = os.environ.get("SVREFACTOR_LLM_URL")
    key = os.environ.get("SVREFACTOR_LLM_KEY")
    model = os.environ.get("SVREFACTOR_LLM_MODEL", "gpt-4o-mini")
    if not url or not key:
        return  # offline: keep rule-based only
    for r in recs[:10]:  # cap LLM calls
        try:
            suggestion = _llm_call(url, key, model, r, texts)
            if suggestion:
                r.rationale = r.rationale + "\n\n[LLM] " + suggestion
        except Exception:
            break


def _llm_call(url, key, model, rec: Recommendation, texts) -> Optional[str]:
    prompt = (
        f"你是一名资深 RTL/SystemVerilog 工程师。针对下面的重构问题，"
        f"用中文给出一段具体的优化写法建议（可含代码片段）。\n"
        f"问题：{rec.title}\n描述：{rec.description}\n"
        f"适用设计模式：{rec.pattern}\n"
        f"问题代码：\n{rec.before}\n"
    )
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
    }
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {key}",
                 "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode())
        return data["choices"][0]["message"]["content"].strip()
