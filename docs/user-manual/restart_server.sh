#!/usr/bin/env bash
# Reliably restart the SV Studio web server used for manual screenshots.
#
# Why this exists: Git Bash's `pkill -f` does NOT match Windows process command
# lines, so the old interpreter survives, keeps port 8765, and every backend
# edit silently appears to have "no effect". We therefore kill via PowerShell
# (by TCP owner) and start via nohup (PowerShell's Start-Process trips over the
# duplicated Path/PATH env var in this shell).
set -u
PORT="${1:-8765}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

# Only ever kill *python* processes. An earlier version matched any process
# whose command line mentioned svstudio+web, which also matched the very shell
# running this script -- it killed itself mid-restart.
powershell -NoProfile -NonInteractive -Command "
  Get-NetTCPConnection -LocalPort $PORT -State Listen -ErrorAction SilentlyContinue |
    ForEach-Object {
      \$p = Get-CimInstance Win32_Process -Filter \"ProcessId=\$(\$_.OwningProcess)\" -ErrorAction SilentlyContinue
      if (\$p -and \$p.Name -match 'python|SVRefactorStudio') {
        Stop-Process -Id \$p.ProcessId -Force -ErrorAction SilentlyContinue
      }
    }
  Get-CimInstance Win32_Process |
    Where-Object { \$_.Name -match '^python' -and \$_.CommandLine -like '*svstudio.cli web*' } |
    ForEach-Object { Stop-Process -Id \$_.ProcessId -Force -ErrorAction SilentlyContinue }
" >/dev/null 2>&1
sleep 2

# NOTE: the caller must start the server itself, e.g.
#   bash docs/user-manual/restart_server.sh && \
#     nohup .venv/Scripts/python.exe -m svstudio.cli web --port 8765 \
#       > docs/user-manual/server.log 2>&1 &
# Starting it from inside this script does not work: the background child is
# reaped when the script's shell exits.
echo "old server (if any) stopped; start the new one from the caller shell"
