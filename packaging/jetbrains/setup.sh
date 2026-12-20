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
# setup.sh - Prepare SystemVerilog Refactor for a JetBrains IDE project.
#
#   1. Locates the `SystemVerilogStudio-lsp` backend on PATH (or a virtualenv).
#   2. Writes <ProjectDir>/.idea/lsp4ij.json so LSP4IJ auto-loads the server.
#   3. Prints the next steps.
#
# Usage:
#   ./setup.sh                 # current directory
#   ./setup.sh /path/to/project

set -euo pipefail

PROJECT_DIR="${1:-.}"
SVLS="$(command -v SystemVerilogStudio-lsp || true)"
if [ -z "$SVLS" ] && [ -x "$HOME/.workbuddy/binaries/python/envs/default/bin/SystemVerilogStudio-lsp" ]; then
  SVLS="$HOME/.workbuddy/binaries/python/envs/default/bin/SystemVerilogStudio-lsp"
fi
if [ -z "$SVLS" ]; then
  echo "SystemVerilogStudio-lsp not found on PATH. Install with: pip install svstudio" >&2
  exit 1
fi
echo "Found SystemVerilogStudio-lsp: $SVLS"

IDEA="$PROJECT_DIR/.idea"
mkdir -p "$IDEA"

cat > "$IDEA/lsp4ij.json" <<EOF
{
  "servers": [
    {
      "id": "svstudio",
      "name": "SystemVerilog Refactor",
      "transport": "stdio",
      "command": "$SVLS",
      "args": [],
      "languages": [
        { "documentSelector": { "language": "systemverilog" } }
      ],
      "fileExtensions": [".sv", ".svh"]
    }
  ]
}
EOF

echo "Wrote $IDEA/lsp4ij.json"
echo "Next: install the LSP4IJ plugin, open $PROJECT_DIR, restart the IDE."
