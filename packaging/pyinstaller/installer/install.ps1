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
﻿<#
 .SYNOPSIS
    Zero-dependency installer for SystemVerilogStudio (Windows).

 .DESCRIPTION
    Copies SystemVerilogStudio.exe into %LOCALAPPDATA%\Programs\SystemVerilogStudio,
    creates a Start Menu shortcut + an optional Desktop shortcut, and adds the
    install folder to the current user's PATH. Requires NO administrator rights
    and NO third-party tooling - just double-click this script (or run it in
    PowerShell). The script auto-discovers the binary: it first honours
    -ExePath, then looks next to itself, then walks UP the directory tree
    (up to 6 levels) for SystemVerilogStudio.exe or a dist\SystemVerilogStudio.exe,
    so it works whether the exe sits beside the script or up in the project
    root's dist\ folder.

 .EXAMPLE
    .\install.ps1                 # auto-detect the exe, install for current user
    .\install.ps1 -Desktop        # also pin a Desktop shortcut
    .\install.ps1 -ExePath D:\dl\SystemVerilogStudio.exe
#>
[CmdletBinding()]
param(
    [string]$ExePath = "",
    [switch]$Desktop
)

$ErrorActionPreference = "Stop"

# 1) locate the binary (search upward so it works from any folder in the tree)
function Find-Exe {
    param([string]$Hint)
    $candidates = New-Object System.Collections.ArrayList
    if ($Hint) { [void]$candidates.Add($Hint) }
    [void]$candidates.Add((Join-Path $PSScriptRoot "SystemVerilogStudio.exe"))
    $dir = $PSScriptRoot
    for ($i = 0; $i -lt 6; $i++) {
        [void]$candidates.Add((Join-Path $dir "SystemVerilogStudio.exe"))
        [void]$candidates.Add((Join-Path $dir "dist\SystemVerilogStudio.exe"))
        $parent = Split-Path $dir -Parent
        if (-not $parent -or $parent -eq $dir) { break }
        $dir = $parent
    }
    foreach ($c in $candidates) {
        if ($c -and (Test-Path $c)) { return (Resolve-Path $c).Path }
    }
    return $null
}

$exe = Find-Exe $ExePath
if (-not $exe) {
    Write-Error "Cannot find SystemVerilogStudio.exe. Place this script next to the exe, or pass -ExePath <path>."
    exit 1
}
Write-Host "Source: $exe"

# 2) install directory (per-user, no admin needed)
$installDir = Join-Path $env:LOCALAPPDATA "Programs\SystemVerilogStudio"
if (-not (Test-Path $installDir)) { New-Item -ItemType Directory -Path $installDir | Out-Null }
$target = Join-Path $installDir "SystemVerilogStudio.exe"
Copy-Item -Force $exe $target
Write-Host "Installed to: $target"

# 3) shortcuts
$shell = New-Object -ComObject WScript.Shell
function New-Shortcut($linkPath, $targetPath, $desc) {
    $sc = $shell.CreateShortcut($linkPath)
    $sc.TargetPath = $targetPath
    $sc.WorkingDirectory = $installDir
    $sc.Description = $desc
    $sc.Save()
}
$startMenu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\SystemVerilogStudio.lnk"
New-Shortcut $startMenu $target "SystemVerilogStudio"
Write-Host "Start Menu shortcut: $startMenu"
if ($Desktop) {
    $dt = Join-Path ([Environment]::GetFolderPath("Desktop")) "SystemVerilogStudio.lnk"
    New-Shortcut $dt $target "SystemVerilogStudio"
    Write-Host "Desktop shortcut: $dt"
}

# 4) add to user PATH (so `SystemVerilogStudio` works from anywhere)
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($userPath -notlike "*$installDir*") {
    $newPath = if ($userPath) { "$userPath;$installDir" } else { $installDir }
    [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
    Write-Host "Added to user PATH: $installDir"
} else {
    Write-Host "Already in user PATH, skipped."
}

Write-Host ""
Write-Host "Install complete. Launch 'SystemVerilogStudio' from the Start Menu, or type SystemVerilogStudio in a terminal."

