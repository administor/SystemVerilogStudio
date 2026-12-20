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
# setup.ps1 - Prepare SystemVerilog Refactor for a JetBrains IDE project.
#
#   1. Locates the `SystemVerilogStudio-lsp` backend (managed venv first, then PATH).
#   2. Writes <ProjectDir>\.idea\lsp4ij.json so LSP4IJ auto-loads the server.
#   3. Prints the next steps.
#
# Usage:
#   .\setup.ps1                 # current directory
#   .\setup.ps1 -ProjectDir D:\work\my_design

param(
  [string]$ProjectDir = "."
)

$ErrorActionPreference = "Stop"

# 1) locate SystemVerilogStudio-lsp (managed venv preferred on this machine, then PATH)
$venv = "C:/Users/AI/.workbuddy/binaries/python/envs/default/Scripts/SystemVerilogStudio-lsp.exe"
$svls = $null
if (Test-Path $venv) {
  $svls = $venv
} else {
  $found = Get-Command SystemVerilogStudio-lsp -ErrorAction SilentlyContinue
  if ($found) { $svls = $found.Source }
}

if (-not $svls) {
  Write-Warning "SystemVerilogStudio-lsp backend not found. Install it with: pip install svstudio"
  Write-Warning "(or install into the WorkBuddy-managed Python environment first)"
  exit 1
}
Write-Host "Found SystemVerilogStudio-lsp: $svls"

# 2) prepare <ProjectDir>/.idea/lsp4ij.json (ConvertTo-Json escapes backslashes)
$proj = Resolve-Path $ProjectDir
$idea = Join-Path $proj ".idea"
if (-not (Test-Path $idea)) { New-Item -ItemType Directory -Path $idea | Out-Null }

$config = [ordered]@{
  servers = @(
    [ordered]@{
      id            = "svrefactor"
      name          = "SystemVerilog Refactor"
      transport     = "stdio"
      command       = $svls
      args          = @()
      languages     = @( [ordered]@{ documentSelector = [ordered]@{ language = "systemverilog" } } )
      fileExtensions = @(".sv", ".svh")
    }
  )
}

$out = Join-Path $idea "lsp4ij.json"
$config | ConvertTo-Json -Depth 5 | Set-Content -Path $out -Encoding UTF8
Write-Host "Wrote $out"

Write-Host ""
Write-Host "Next steps:"
Write-Host "  1. Install the 'LSP4IJ' plugin in your JetBrains IDE (Marketplace)."
Write-Host "  2. Open the project at: $proj"
Write-Host "  3. LSP4IJ auto-loads .idea/lsp4ij.json (restart the IDE if needed)."
Write-Host "  4. Open a .sv file -> Shift+F6 rename, Ctrl+Click go-to-def, Alt+F7 find usages."
Write-Host "  5. Metrics / class graph / smart recommendations: run 'SystemVerilogStudio gui' (or 'SystemVerilogStudio web')."
