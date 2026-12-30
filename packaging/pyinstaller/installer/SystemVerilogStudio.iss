; ============================================================================
; SystemVerilogStudio
; Copyright (c) 2026 Simon. All Rights Reserved By Simon.
; Author: Simon
; Version: 0.1.0
; Developed: 2026-12
; Contact: 1470240938@qq.com
; License: Non-commercial use only. Commercial use requires permission.
; Notice: Developed with the assistance of AI. Development is in progress.
; ============================================================================
; SystemVerilogStudio.iss - Inno Setup installer script for SystemVerilogStudio.
;
; Build (on a Windows machine with Inno Setup installed):
;   1. Place SystemVerilogStudio.exe next to this script (or in ..\dist).
;   2. Right-click this file -> "Compile"  (or: ISCC.exe SystemVerilogStudio.iss)
;   3. Output: dist\SystemVerilogStudio-Setup.exe  (a standard, signed-ready installer)
;
; The installer is fully self-contained and needs no manual configuration:
; it installs per-user to {localappdata}\Programs (no administrator rights),
; adds a Start Menu + Desktop shortcut and a per-user uninstall entry,
; and never writes machine-level registry keys or PATH.

#define MyAppName "SystemVerilogStudio"
#define MyAppVersion "0.1.0"
#define MyAppPublisher "Simon"
#define MyAppURL "https://github.com/administor/SystemVerilogStudio"
#define MyExe "SystemVerilogStudio.exe"

[Setup]
AppId={{A1B2C3D4-E5F6-7890-ABCD-1234567890AB}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
OutputDir=..\dist
OutputBaseFilename=SystemVerilogStudio-Setup
SetupIconFile=
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
; Uninstall everything we wrote; never touch the user's project files.
UninstallDisplayName={#MyAppName}
ArchitecturesInstallIn64BitMode=x64

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "chinese"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Files]
; The single-file exe carries Python, tree-sitter grammar, Monaco and vis-network.
Source: "{#MyExe}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyExe}"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyExe}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式(&D)"; GroupDescription: "附加任务:"; Flags: unchecked

[Run]
; Offer to launch on finish.
Filename: "{app}\{#MyExe}"; Description: "启动 {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: files; Name: "{app}\{#MyExe}"
