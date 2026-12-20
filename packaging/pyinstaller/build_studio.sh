#!/usr/bin/env bash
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
# build_studio.sh - Build the standalone SystemVerilogStudio binary on macOS/Linux.
# Requires: pyinstaller + pywebview installed in the active Python.
#   macOS  -> packaging/pyinstaller/out/SystemVerilogStudio.app  (also needs: pip install pyobjc-framework-WebKit)
#   Linux  -> packaging/pyinstaller/out/SystemVerilogStudio      (also needs system WebKit2GTK, e.g. libgtk-3 / gir1.2-webkit2-4.1)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUTDIR="$ROOT/packaging/pyinstaller/out"
cd "$ROOT"
python3 -m PyInstaller packaging/pyinstaller/studio.spec --noconfirm --clean --distpath "$OUTDIR"
echo "Built under: $OUTDIR/"
