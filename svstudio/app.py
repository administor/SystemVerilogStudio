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
"""Unified application orchestration layer (overall framework).

``StudioApp`` is the single front-door that wires every decoupled subsystem of
SystemVerilogStudio together. It is the composition root: it owns the lifecycle and hands
each subsystem to the next, but it depends only on *frozen ports*, never on
concrete internals. This is what makes the architecture satisfy the brief:

* 高内聚 / 低耦合 — the IDE trunk (this file) only talks to frozen interfaces
  (adapters.AdapterRegistry, extensions.ExtensionContext, sync.SyncTransport,
  webapp's public ``load_project`` / ``run_webapp``). No engine internals leak
  in.
* 持续演进 — every step is an overridable method; swapping a subsystem means
  subclassing one method, not rewriting the trunk.
* 可插拔 — tools come from ``adapters/tools.toml`` + the self-registering
  REGISTRY; features come from extensions. Missing adapters are skipped
  gracefully, so the IDE runs even before every tool backend is wired.
* 可复用 — other tools / the CLI / the GUI / the cloud gateway all go through
  this one object, so 90%+ of the code is shared unchanged.
* 云端协同就绪 — ``init_sync`` installs a ``SyncTransport``. Today it is the
  loopback ``LocalTransport``; dropping in a ``WebSocketTransport`` later
  requires zero changes here or anywhere else.

Lifecycle (each returns ``self`` for fluent chaining)::

    app = StudioApp()
    app.configure()          # read adapters/tools.toml
    app.register_adapters()  # resolve active tools via REGISTRY
    app.load_extensions()    # activate first-party + 3rd-party extensions
    app.init_sync()          # install the document-sync seam
    app.load_project(root)   # (optional) open a project
    app.start_server(...)    # returns a ThreadingHTTPServer (Handler-backed)

The HTTP backend itself (``svstudio.webapp``) is *wrapped*, not replaced:
``load_project`` / ``start_server`` delegate to ``webapp`` so the existing
137-test suite (which drives ``Handler`` directly) stays green.
"""

from __future__ import annotations

import logging
import os
import threading
from http.server import ThreadingHTTPServer
from typing import Any, Dict, List, Optional

from .adapters import REGISTRY, ToolAdapter, ToolKind
from .extensions.api import Extension, ExtensionContext
from .resources import resolve_uvm_home
from .suite import SVStudio
from .util import norm_path

# Default adapter configuration lives next to the adapters package.
import svstudio.adapters as _adapters_pkg

DEFAULT_TOOLS_TOML = os.path.join(
    os.path.dirname(_adapters_pkg.__file__), "tools.toml"
)


class StudioApp:
    """Composition root that wires the decoupled SystemVerilogStudio subsystems."""

    def __init__(self, tools_toml: Optional[str] = None) -> None:
        self.tools_toml = tools_toml or DEFAULT_TOOLS_TOML
        self._tools_cfg: Dict[str, Any] = {}
        # kind -> active adapter instance (only successfully-resolved tools)
        self.adapters: Dict[ToolKind, ToolAdapter] = {}
        self.ext_ctx: Optional[ExtensionContext] = None
        self.extensions: List[Extension] = []
        self.sync: Optional[Any] = None
        self._root: Optional[str] = None
        self._server: Optional[ThreadingHTTPServer] = None
        # The single SVStudio instance (built by build_suite, shared with the
        # webapp backend so every delivery surface resolves tools identically).
        self._suite: Optional[SVStudio] = None
        # resolves / bundles / auto-installs external EDA tool binaries so the
        # user never has to fetch a simulator by hand (see adapters/provision.py)
        from .adapters.provision import ToolProvisioner

        self.provisioner = ToolProvisioner()

    # --- 1. configuration ------------------------------------------------
    def configure(self, tools_toml: Optional[str] = None) -> "StudioApp":
        """Load the adapter configuration (adapters/tools.toml by default).

        Missing file is not fatal — the IDE boots with no external tools and
        the user can point it at a config later.
        """
        if tools_toml:
            self.tools_toml = tools_toml
        self._tools_cfg = self._read_tools_toml(self.tools_toml)
        return self

    def check_tools(self) -> Dict[str, Optional[str]]:
        """Report resolved path (or None) for every configured active tool.

        Used by `svstudio doctor` and the first-run status panel. Never raises.
        """
        report: Dict[str, Optional[str]] = {}
        for kind_name, section in self._tools_cfg.items():
            if not isinstance(section, dict):
                continue
            active = section.get("active")
            if not active:
                continue
            cfg = self._adapter_cfg(kind_name, active, section, self._tools_cfg)
            report[f"{kind_name}:{active}"] = self.provisioner.resolve(
                active, cfg.get("path")
            )
        return report

    @staticmethod
    def _read_tools_toml(path: str) -> Dict[str, Any]:
        """Parse the adapter config; never fatal, but never *silent* either.

        A missing file is a legitimate state (fresh install, no external tools
        yet) and returns ``{}`` quietly. A **malformed** file is not: swallowing
        a syntax error degrades the whole IDE to "no tools configured", which
        looks exactly like "the tools are not installed" and is miserable to
        diagnose. So a parse failure is warned about loudly and still returns
        ``{}`` so the IDE boots.
        """
        try:
            import tomllib  # py3.11+
        except ModuleNotFoundError:  # pragma: no cover - very old pythons
            try:
                import tomli as tomllib  # type: ignore
            except ModuleNotFoundError:
                logging.getLogger(__name__).warning(
                    "no TOML parser available (need Python 3.11+ or tomli); "
                    "external tool adapters are disabled"
                )
                return {}
        try:
            with open(path, "rb") as fh:
                return tomllib.load(fh)
        except FileNotFoundError:
            return {}  # fresh install -- fine, the IDE boots tool-less
        except OSError as e:
            logging.getLogger(__name__).warning(
                "cannot read tool config %s: %s; external tools disabled", path, e
            )
            return {}
        except Exception as e:  # malformed TOML -- the dangerous one
            logging.getLogger(__name__).error(
                "tool config %s is invalid (%s); ALL external tool adapters are "
                "disabled until it is fixed", path, e
            )
            return {}

    # --- 2. tool adapters (pluggable tools) ------------------------------
    def register_adapters(self) -> "StudioApp":
        """Resolve the active adapter for every configured tool kind.

        Adapters self-register into ``REGISTRY`` on import. A kind whose active
        adapter is not (yet) implemented is skipped silently — the IDE stays
        usable, the missing capability is simply absent. This is what lets us
        ship the framework before every tool backend (simulator/waveform/...)
        is wired (ROADMAP: Batch 2).
        """
        self.adapters = {}
        for kind_name, section in self._tools_cfg.items():
            if not isinstance(section, dict):
                continue
            try:
                kind = ToolKind(kind_name)
            except ValueError:
                # unknown section in toml -> ignore defensively
                continue
            active = section.get("active")
            if not active:
                continue
            cfg = self._adapter_cfg(kind_name, active, section, self._tools_cfg)
            # Resolve the binary path through the provisioner so a bundled or
            # PATH-resident tool works with zero manual configuration.
            resolved = self.provisioner.resolve(active, cfg.get("path"))
            if resolved is not None:
                cfg = dict(cfg)
                cfg["path"] = resolved
            try:
                inst = REGISTRY.create(kind, active, **cfg)
            except KeyError:
                # no adapter registered for this (kind, name) yet -> skip
                continue
            except Exception as e:
                # One misconfigured adapter must not abort the loop and strand
                # every *other* tool kind; degrade just this one, and say so.
                logging.getLogger(__name__).warning(
                    "cannot construct %s adapter %r (%s); that tool is disabled",
                    kind_name, active, e,
                )
                continue
            self.adapters[kind] = inst
        return self

    @staticmethod
    def _adapter_cfg(kind_name: str, active: str, section: Dict[str, Any], tools_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Pull the per-adapter sub-table (e.g. [simulator.iverilog]) if present.

        This is a *pure projection* of the config: whatever the sub-table says
        reaches the adapter constructor verbatim. Nothing is invented here, so
        "what I configured" and "what the tool got" can never drift (the glue
        contract locked by ``test_adapter_config_glue.py``).

        The single exception is the simulator-INDEPENDENT **default** UVM
        library: for the ``simulator`` kind, the top-level ``[uvm].home`` is
        injected as ``uvm_home`` so one path serves every UVM-capable simulator
        adapter — iverilog / verilator / questa / make alike. ``tools_cfg`` is
        the full parsed tools.toml; callers holding a ``StudioApp`` should pass
        ``self._tools_cfg`` so the injection takes effect.

        Two rules keep that injection honest:

        * A per-simulator ``uvm_home`` always wins and is passed through **as
          written** — even if it points nowhere. An explicit choice must fail
          loudly at compile time, never be silently swapped for another
          library (the "no 空头支票" rule, applied to config).
        * The *shared default* is resolved through ``resources.resolve_uvm_home``:
          a stale ``[uvm].home`` (e.g. this build's dev-machine path, absent on
          the user's box) degrades to the UVM library bundled inside the build.
          That is what lets the standalone binary run UVM with no UVM install,
          while a real user-supplied library keeps priority.

        When nothing configures UVM at all, nothing is added.
        """
        sub = section.get(active)
        cfg = dict(sub) if isinstance(sub, dict) else {}
        if kind_name == "simulator" and "uvm_home" not in cfg:
            uvm_section = (tools_cfg or {}).get("uvm")
            if isinstance(uvm_section, dict) and "home" in uvm_section:
                resolved = resolve_uvm_home(uvm_section.get("home"))
                if resolved:
                    cfg["uvm_home"] = resolved
        return cfg

    def active_adapter(self, kind: ToolKind) -> Optional[ToolAdapter]:
        """The resolved active adapter for a tool kind, or None if absent."""
        return self.adapters.get(kind)

    def adapter_summary(self) -> Dict[str, Optional[str]]:
        """Map of tool-kind -> active adapter name (for /api/status, UI, tests)."""
        out: Dict[str, Optional[str]] = {}
        for kind in ToolKind:
            inst = self.adapters.get(kind)
            out[kind.value] = inst.name if inst is not None else None
        return out

    # --- 3. extensions (pluggable features) ------------------------------
    def load_extensions(self, extensions: Optional[List[Extension]] = None) -> "StudioApp":
        """Activate first-party extensions plus any caller-supplied ones.

        Each extension receives the platform ``IDEExtensionContext`` and
        registers its commands/views against it. Disabling an extension drops
        its contributions with no residue — proof the boundary holds.
        """
        from .core import SemanticCore
        from .extensions.context import IDEExtensionContext

        self.ext_ctx = IDEExtensionContext(core=SemanticCore(backend="auto"))
        # Expose registered extensions to the HTTP backend so the frontend can
        # render extension-contributed commands/views (e.g. AI Chat) through the
        # frozen port -- keeping the IDE trunk decoupled (INTERFACES.md §3).
        try:
            import svstudio.webapp as _webapp

            _webapp.set_extension_context(self.ext_ctx)
        except Exception:
            pass
        self.extensions = []

        all_ext: List[Extension] = list(self._builtin_extensions())
        if extensions:
            all_ext.extend(extensions)
        for ext in all_ext:
            try:
                ext.activate(self.ext_ctx)
            except Exception:
                # a broken extension must not take down the IDE
                continue
            self.extensions.append(ext)
        return self

    @staticmethod
    def _builtin_extensions() -> List[Extension]:
        """First-party extensions shipped with the IDE.

        Kept as an explicit list (not auto-import scanning) so the set is
        auditable and ordering is deterministic.
        """
        out: List[Extension] = []
        try:
            from .extensions.refactor import RefactorExtension

            out.append(RefactorExtension())
        except Exception:
            pass
        try:
            from .extensions.aichat import AIChatExtension

            out.append(AIChatExtension())
        except Exception:
            pass
        try:
            from .extensions.livepause import LivePauseExtension

            out.append(LivePauseExtension())
        except Exception:
            pass
        return out

    def extension_commands(self) -> Dict[str, Any]:
        if self.ext_ctx is None:
            return {}
        return dict(self.ext_ctx.commands)  # type: ignore[attr-defined]

    def extension_views(self) -> Dict[str, Any]:
        if self.ext_ctx is None:
            return {}
        return dict(self.ext_ctx.views)  # type: ignore[attr-defined]

    # --- 4. sync seam (cloud-collaboration ready) ------------------------
    def init_sync(self, transport: Optional[Any] = None) -> "StudioApp":
        """Install the document-sync transport.

        Defaults to the loopback ``LocalTransport``. Swapping in a future
        ``WebSocketTransport`` is a one-line change here and touches nothing
        downstream (ROADMAP §9).
        """
        if transport is None:
            from .sync.local import LocalTransport

            transport = LocalTransport()
        self.sync = transport
        return self

    # --- 5. project + server (wrap, don't replace, webapp) ---------------
    def load_project(self, root: str) -> Dict[str, Any]:
        """Open a project. Delegates to ``webapp.load_project`` so the
        ``Handler``-backed HTTP server sees the same global state, then shares
        the *single* resolved ``SVStudio`` with the HTTP backend and applies
        the per-project simulator selection from ``.svproject.json``."""
        from .webapp import load_project as wp_load_project
        import svstudio.webapp as _webapp

        self._root = norm_path(os.path.abspath(root))
        info = wp_load_project(root)
        # Build (or reuse) the suite and hand the exact same instance to the
        # webapp backend so web / CLI / desktop all resolve tools identically.
        self.build_suite()
        _webapp._SUITE = self._suite
        cfg = _webapp.STATE.get("config")
        if cfg is not None and getattr(cfg, "simulator", None):
            self._suite.select_simulator(cfg.simulator)
        return info

    def start_server(
        self, host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False
    ) -> ThreadingHTTPServer:
        """Build the HTTP server (Handler-backed). Does NOT serve yet."""
        from .webapp import run_webapp
        import svstudio.webapp as _webapp

        # Ensure the webapp backend shares the resolved suite even when no
        # project has been opened yet.
        if self._suite is None:
            self.build_suite()
        _webapp._SUITE = self._suite
        # Projects opened later over HTTP (/api/open) must keep the
        # tools.toml-resolved adapters (UVM home, simulator path, ...).
        # Keep a reference so shutdown() can unregister it (otherwise a
        # stopped StudioApp's factory leaks into later webapp users/tests).
        self._suite_factory = lambda root: self.build_suite(root=root).suite()
        _webapp.set_suite_factory(self._suite_factory)
        self._server = run_webapp(host, port, open_browser=open_browser)
        return self._server

    # --- 5b. the unified suite spine (single source of truth) ------------
    def build_suite(self, root: Optional[str] = None, backend: str = "auto") -> "StudioApp":
        """Assemble ``SVStudio`` once, injecting the resolved tool adapters.

        ``register_adapters`` already resolved each active tool from
        ``tools.toml`` (with provisioned binary paths). We inject those exact
        instances so the suite honors the active selection + paths identically
        to the IDE shell, on every delivery surface. When no project has pinned
        a simulator, the tools.toml ``active`` simulator becomes the baseline
        pin so ``active_simulator()`` / ``/api/simulators`` agree.
        """
        if root:
            self._root = norm_path(os.path.abspath(root))
        self._suite = SVStudio(
            adapters=self.adapters,
            root=self._root,
            backend=backend,
        )
        if self._suite.active_simulator() is None:
            sim = self.adapters.get(ToolKind.SIMULATOR)
            if sim is not None:
                self._suite.select_simulator(sim.name)
        return self

    def suite(self) -> SVStudio:
        """The single SVStudio instance (built on demand)."""
        if self._suite is None:
            self.build_suite()
        return self._suite

    # --- convenience: full lifecycle for the CLI / embedded hosts --------
    def run(
        self,
        host: str = "127.0.0.1",
        port: int = 8765,
        root: Optional[str] = None,
        open_browser: bool = False,
    ) -> ThreadingHTTPServer:
        """Wire everything (idempotent), optionally open a project, then serve
        until interrupted. Returns the server so callers may shut it down."""
        self.configure().register_adapters().load_extensions().init_sync().build_suite()
        if root:
            self.load_project(root)
        server = self.start_server(host, port, open_browser=open_browser)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.shutdown()
        return server

    def shutdown(self) -> None:
        if self._server is not None:
            self._server.shutdown()
        if self.sync is not None:
            try:
                self.sync.close()
            except Exception:
                pass
        # Release the webapp suite factory if it still belongs to this app.
        factory = getattr(self, "_suite_factory", None)
        if factory is not None:
            try:
                import svstudio.webapp as _webapp
                if getattr(_webapp, "_SUITE_FACTORY", None) is factory:
                    _webapp.set_suite_factory(None)
            except Exception:
                pass
            self._suite_factory = None

    # --- introspection ---------------------------------------------------
    def status(self) -> Dict[str, Any]:
        return {
            "root": self._root,
            "adapters": self.adapter_summary(),
            "extensions": [getattr(e, "id", repr(e)) for e in self.extensions],
            "commands": list(self.extension_commands().keys()),
            "sync": type(self.sync).__name__ if self.sync is not None else None,
        }
