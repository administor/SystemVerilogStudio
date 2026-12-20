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
"""SV Dev Suite — 套件级统一门面（站在 StudioKernel 之上）。

这是把"SV 开发套件"从概念落成代码的**脊柱**：CLI / 桌面 IDE / Web IDE /
LSP server / 云端网关都是这台"套件引擎"的薄交付面，它们只调用本门面，
绝不直接碰引擎或适配器内部。

关键定位（呼应本次重构）：**重构只是套件里注册进能力表的第 1 个能力**，
不是产品本体。其余能力（language service / collaborate / lint / format /
simulate / waveform）按同一契约接入，缺失时优雅降级，套件照常运行。

设计约束（与架构总纲一致）：
* 门面只依赖 ``svstudio.ports`` 冻结端口 + ``adapters.REGISTRY``，不反向依赖
  任何交付面（IDE/CLI/LSP/cloud）。
* 重构路径走 ``RefactoringPort``（与 IDE/CLI/LSP 完全一致），保证"同一能力、
  多交付面、同一结果"。
* 工具类能力（sim/wave/lint/fmt）走 ``REGISTRY`` 策略工厂，按"首个可用适配器"
  分发；没有任何后端也不崩，只回报 ``ToolResult.failure``。
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Optional

from .adapters.base import (
    REGISTRY, ToolAdapter, ToolKind, ToolResult, merge_stages,
)
from .adapters import sim_verilator, sim_iverilog, wave_gtkwave  # noqa: F401  (self-register)
from .kernel import StudioKernel
from .ports.refactoring import EngineRefactoringAdapter


# Deterministic preference order when nothing pinned a simulator (no project
# descriptor, no tools.toml injection). Order is a deliberate policy, not an
# accident of import order:
#   iverilog  -- seconds to compile plain Verilog/SV, no C++ toolchain needed;
#                the right "just run it" default for an ad-hoc file.
#   verilator -- much faster at runtime but compiles for minutes and needs a
#                C++ toolchain, so it should be an explicit choice.
#   ivl_uvm   -- the UVM bridge; only meaningful for UVM-subset input.
#   questa    -- commercial, licence-gated.
# Any simulator not listed here is still reachable via registration order.
_SIMULATOR_FALLBACK_ORDER = ("iverilog", "verilator", "ivl_uvm", "questa")


@dataclass
class Capability:
    """One suite capability as seen by any delivery surface."""

    id: str
    label: str
    status: str  # ready | no-adapter | backend-missing
    backed_by: str  # impl/adapter class name, or "" if none
    note: str = ""


class SVStudio:
    """Single uniform entry point for the whole SV development suite.

    Construct once, then every delivery surface (CLI subcommand, IDE HTTP
    handler, LSP request, cloud gateway route) calls the same methods. Refactor
    is the first wired capability; the tool adapters are discovered from the
    shared ``REGISTRY`` and reported by availability.
    """

    def __init__(
        self,
        kernel: Optional[StudioKernel] = None,
        root: Optional[str] = None,
        backend: str = "auto",
        adapters: Optional[Dict[ToolKind, ToolAdapter]] = None,
    ) -> None:
        if kernel is None and backend != "auto":
            kernel = StudioKernel(
                root=root,
                refactoring=EngineRefactoringAdapter(backend=backend),
            )
        self.kernel = kernel or StudioKernel(root=root)
        self._refactor = self.kernel.refactoring
        self._collaboration = self.kernel.collaboration
        self._adapters = REGISTRY
        # Pinned active simulator adapter id (set via select_simulator).
        # ""/None -> auto-pick the first available from REGISTRY.
        self._simulator: Optional[str] = None
        # Injected, fully-resolved adapter instances (e.g. produced by
        # StudioApp from tools.toml + provisioned binary paths). These take
        # precedence over REGISTRY discovery so the active selection and the
        # resolved binary path are honored identically on every delivery
        # surface (web / CLI / desktop / LSP). Discovery still works if empty.
        self._injected: Dict[ToolKind, ToolAdapter] = dict(adapters or {})

    # --- capability introspection (what the suite CAN do right now) ------
    def capabilities(self) -> List[Capability]:
        caps: List[Capability] = []

        # Capability #1: refactoring — always ready (pure-Python engine).
        caps.append(
            Capability(
                "refactor",
                "Refactor (rename / extract / symbols)",
                "ready",
                type(self._refactor).__name__,
            )
        )
        # Language service (symbols / classify) — always ready.
        caps.append(
            Capability(
                "language",
                "Language service (definitions / classify)",
                "ready",
                type(self.kernel.language).__name__,
            )
        )
        # Collaboration — local ready; cloud via injected transport.
        caps.append(
            Capability(
                "collaborate",
                "Collaboration (multi-user co-dev)",
                "ready",
                type(self._collaboration).__name__,
            )
        )

        # Tool-backed capabilities — availability depends on installed backends.
        for kind in (
            ToolKind.SIMULATOR,
            ToolKind.WAVEFORM,
            ToolKind.LINTER,
            ToolKind.FORMATTER,
        ):
            names = self._adapters.names(kind)
            if not names:
                caps.append(
                    Capability(
                        kind.value,
                        f"{kind.value.title()} (external tool)",
                        "no-adapter",
                        "",
                        note="no adapter registered yet (see adapters/)",
                    )
                )
                continue
            for n in names:
                inst = self._resolve(kind, n)
                if inst is None:
                    caps.append(
                        Capability(
                            f"{kind.value}:{n}",
                            f"{kind.value.title()} ({n})",
                            "no-adapter",
                            n,
                            note="adapter failed to construct",
                        )
                    )
                    continue
                ok = inst.is_available()
                caps.append(
                    Capability(
                        f"{kind.value}:{n}",
                        f"{kind.value.title()} ({n})",
                        "ready" if ok else "backend-missing",
                        n,
                        note="" if ok else "backend binary not installed",
                    )
                )
        return caps

    def capability_table(self) -> Dict[str, str]:
        """id -> status, handy for /api/status and CLI `--capabilities`."""
        return {c.id: c.status for c in self.capabilities()}

    def status(self) -> Dict[str, Any]:
        return {
            "kernel": self.kernel.status(),
            "capabilities": self.capability_table(),
        }

    # --- the first real, cross-surface capability: refactoring -----------
    def rename(self, project, cursor_file, row, col, new_name):
        return self._refactor.rename(project, cursor_file, row, col, new_name)

    def extract_variable(self, project, file, start, end, new_name=None):
        return self._refactor.extract_variable(project, file, start, end, new_name)

    def list_definitions(self, text, file=""):
        return self._refactor.list_definitions(text, file)

    # --- collaboration (cloud-ready seam, local by default) --------------
    def join_room(self, room: str, user: Optional[str] = None) -> None:
        self._collaboration.join(room, user)

    def leave_room(self) -> None:
        self._collaboration.leave()

    def publish_op(self, op) -> None:
        self._collaboration.publish_local_op(op)

    def presence(self):
        return self._collaboration.presence()

    # --- tool-backed capabilities (degrade gracefully) -------------------
    def lint(self, files: List[str], opts: Optional[Dict[str, str]] = None) -> ToolResult:
        return self._call_tool(ToolKind.LINTER, "lint", files, opts or {})

    def format(self, text: str, opts: Optional[Dict[str, str]] = None) -> ToolResult:
        return self._call_tool(ToolKind.FORMATTER, "format", text, opts or {})

    def open_waveform(self, path: str) -> ToolResult:
        return self._call_tool(ToolKind.WAVEFORM, "open", path)

    def compile(self, files: List[str], opts: Optional[Dict[str, str]] = None) -> ToolResult:
        """Compile (don't run); returns diagnostics + artifact path.

        The result is labelled with the *requested* and *actual* simulator so
        a silent backend fallback can never be misattributed in a build log.
        """
        sim = self._pick_simulator()
        if sim is None:
            return ToolResult.failure("No simulator adapter available")
        return self._annotate_backend(sim.compile(files, opts or {}), sim)

    def regress(self, regress_list: str, opts: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        """Run an automated regression from a ``regress.list`` file."""
        from .regress import RegressionRunner

        return RegressionRunner(self).run(regress_list, opts or {})

    def simulate(self, files: List[str], opts: Optional[Dict[str, str]] = None) -> ToolResult:
        """compile -> simulate; returns the first failing ToolResult if any.

        A compile that only *elaborated* the design (Verilator ``--lint-only``
        fallback when no C++ toolchain is reachable) is reported as an
        actionable failure here instead of being handed an empty artifact and
        surfacing the unhelpful "no simulation artifact (compile first)".
        """
        opts = opts or {}
        sim = self._pick_simulator()
        if sim is None:
            return ToolResult.failure("No simulator adapter available")
        compiled = self._annotate_backend(sim.compile(files, opts), sim)
        if not compiled.ok:
            return compiled
        artifact = compiled.data.get("artifact", "")
        # Older adapters don't carry `runnable`; fall back to "did it emit an
        # artifact" so their behaviour is unchanged.
        runnable = compiled.data.get("runnable", bool(artifact))
        if not runnable:
            data = dict(compiled.data or {})
            data["runnable"] = False
            data["reason"] = (
                "compile produced no executable simulation artifact "
                "(elaboration-only fallback)")
            return replace(
                compiled, ok=False, data=data,
                error=(
                    "Simulation unavailable: the compiler elaborated the design "
                    "but produced no runnable artifact. Verilator --binary needs "
                    "a C++ toolchain (g++/make); install one (e.g. Cygwin/MSYS2 "
                    "with gcc-g++ and make), or use the compile action for "
                    "elaboration diagnostics."),
            )
        result = sim.simulate(artifact, opts)
        # A "simulate" click really runs compile *then* simulate. Returning
        # only the simulate result used to discard the compile transcript, so
        # the console could never show what was built. Carry both stages
        # forward in call order.
        stages = merge_stages(compiled, result)
        data = dict(result.data or {})
        if stages:
            data["stages"] = stages
        # Compile evidence is carried UNCONDITIONALLY: it must survive even
        # when an adapter emits no stage transcript. A "simulate" result then
        # proves both chains (artifact + waveform) without a second build.
        data["artifact"] = artifact
        data["runnable"] = bool(runnable)
        data["auto_timing"] = compiled.data.get("auto_timing", False)
        data["diagnostics"] = compiled.data.get("diagnostics", [])
        result = replace(result, data=data)
        return self._annotate_backend(result, sim)

    # --- honest backend reporting ---------------------------------------
    def _annotate_backend(self, res: ToolResult, sim: ToolAdapter) -> ToolResult:
        """Attach requested/actual backend ids and an explicit fallback warning.

        ``select_simulator(name)`` pins a *request*, but when that backend is
        unavailable ``_pick_simulator`` silently substitutes another one.
        Without these fields every downstream consumer (web console, CLI,
        self-test) attributes the other tool's diagnostics to the pinned name.
        """
        requested = self._simulator or ""
        actual = (getattr(sim, "name", "") or getattr(sim, "display_name", "")
                  or "")
        warning = ""
        if requested and actual and requested != actual:
            warning = (
                f"Requested simulator '{requested}' is unavailable; SVStudio "
                f"fell back to '{actual}'. Diagnostics below come from "
                f"'{actual}', not '{requested}'.")
        data = dict(res.data or {})
        data["requested_backend"] = requested
        data["actual_backend"] = actual
        data["backend_warning"] = warning
        return replace(res, data=data)

    # --- simulator selection (per-project config) ----------------------
    def select_simulator(self, name: str) -> None:
        """Pin the active simulator adapter (matches a REGISTRY id).

        An empty/unknown name clears the pin so :meth:`_pick_simulator`
        falls back to the first available backend.
        """
        self._simulator = name or None

    def active_simulator(self) -> Optional[str]:
        return self._simulator

    def resolved_simulator(self) -> Optional[str]:
        """Display name of the backend a run would actually use.

        ``active_simulator`` only reports the *pin*, which is empty for the
        common unpinned project -- the build console needs to name the tool
        that really executed.
        """
        sim = self._pick_simulator()
        if sim is None:
            return None
        return getattr(sim, "display_name", None) or getattr(sim, "name", None)

    def _pick_simulator(self) -> Optional[ToolAdapter]:
        """Return the pinned simulator if available, else a *predictable* one.

        The unpinned fallback used to be "first available in REGISTRY order",
        i.e. import order -- so which simulator ran depended on which adapter
        module happened to be imported first, and silently flipped the day a
        second simulator became installable on the machine. An unpinned run
        must still be reproducible, so fall back along an explicit preference
        list before resorting to registration order.
        """
        if self._simulator:
            inst = self._resolve(ToolKind.SIMULATOR, self._simulator)
            if inst is not None and inst.is_available():
                return inst
        inj = self._injected_for(ToolKind.SIMULATOR)
        if inj is not None:  # StudioApp resolved tools.toml -- that wins
            return inj
        for name in _SIMULATOR_FALLBACK_ORDER:
            inst = self._safe_create(ToolKind.SIMULATOR, name)
            if inst is not None and inst.is_available():
                return inst
        return self._first_available(ToolKind.SIMULATOR)

    # --- internal helpers ------------------------------------------------
    def _injected_for(self, kind: ToolKind) -> Optional[ToolAdapter]:
        """Return the injected adapter for ``kind`` if present and usable."""
        inst = self._injected.get(kind)
        if inst is not None and inst.is_available():
            return inst
        return None

    @staticmethod
    def _safe_create(kind: ToolKind, name: str) -> Optional[ToolAdapter]:
        try:
            return REGISTRY.create(kind, name)
        except Exception:
            return None

    def _resolve(self, kind: ToolKind, name: str) -> Optional[ToolAdapter]:
        """REGISTRY create, preferring an injected instance of the same name."""
        inj = self._injected.get(kind)
        if inj is not None and inj.name == name:
            return inj if inj.is_available() else None
        return self._safe_create(kind, name)

    def _first_available(self, kind: ToolKind) -> Optional[ToolAdapter]:
        inj = self._injected_for(kind)
        if inj is not None:
            return inj
        for n in self._adapters.names(kind):
            inst = self._safe_create(kind, n)
            if inst is not None and inst.is_available():
                return inst
        return None

    def _call_tool(self, kind: ToolKind, method: str, *args) -> ToolResult:
        inst = self._first_available(kind)
        if inst is None:
            return ToolResult.failure(f"No {kind.value} backend available")
        try:
            return getattr(inst, method)(*args)
        except Exception as exc:  # a broken adapter must not take down the suite
            return ToolResult.failure(f"{kind.value} adapter error: {exc}")

    def shutdown(self) -> None:
        self.kernel.shutdown()
