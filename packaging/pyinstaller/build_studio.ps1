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
# build_studio.ps1 - Build the standalone SystemVerilogStudio binary on Windows.
# Requires: pyinstaller + pywebview installed in the active Python.
# Output: packaging\pyinstaller\out\SystemVerilogStudio.exe
$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$OutDir = Join-Path $Root "packaging\pyinstaller\out"
Set-Location $Root
# Prefer the project venv so the build does not silently pick a global Python.
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { $Python = "python" }
& $Python -m PyInstaller packaging/pyinstaller/studio.spec --noconfirm --clean --distpath $OutDir
Write-Host "Built: $OutDir\SystemVerilogStudio.exe"
