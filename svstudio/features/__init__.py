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
"""First-party FEATURES that CONSUME the semantic core (``svstudio.core``).

Per ``docs/ARCHITECTURE-CORE.md``, the canonical core is the semantic model
(``SemanticCore``). Capabilities like refactoring, AI chat, visualization,
etc. are FEATURES that build on top of it — they live here, never inside
``svstudio.core``. This keeps the core small, stable and reusable while
features evolve independently.
"""
