// ============================================================================
// SystemVerilogStudio
// Copyright (c) 2026 Simon. All Rights Reserved By Simon.
// Author: Simon
// Version: 0.1.0
// Developed: 2026-12
// Contact: 1470240938@qq.com
// License: Non-commercial use only. Commercial use requires permission.
// Notice: Developed with the assistance of AI. Development is in progress.
// ============================================================================
// SystemVerilog Refactor - VSCode extension entry point.
// Connects to the `svstudio` LSP server (SystemVerilogStudio-lsp) over stdio and adds
// history / undo commands. Cross-file rename, references and hover are
// provided natively by the LSP server, so no extra code is needed for them.

const { workspace, commands, window, ExtensionContext } = require("vscode");
const path = require("path");
const { spawn } = require("child_process");
const { LanguageClient, TransportKind } = require("vscode-languageclient/node");

let client;

function serverCommand(cfg) {
  const sp = cfg.get("serverPath") || "SystemVerilogStudio-lsp";
  if (sp && sp !== "svls-default") {
    return { command: sp, args: [] };
  }
  const py = cfg.get("python") || "python";
  return { command: py, args: ["-m", "svstudio.server"] };
}

function activate(context) {
  const cfg = workspace.getConfiguration("svstudio");
  const { command, args } = serverCommand(cfg);

  const serverOptions = {
    run: { command, args, transport: TransportKind.stdio },
    debug: { command, args, transport: TransportKind.stdio },
  };

  const clientOptions = {
    documentSelector: [{ scheme: "file", language: "systemverilog" }],
    synchronize: {
      fileEvents: workspace.createFileSystemWatcher("**/*.{sv,svh}"),
    },
  };

  client = new LanguageClient(
    "svstudio",
    "SystemVerilog Refactor",
    serverOptions,
    clientOptions
  );

  context.subscriptions.push(
    commands.registerCommand("svstudio.history", async () => {
      const { execFile } = require("child_process");
      const py = cfg.get("python") || "python";
      const db = path.join(workspace.workspaceFolders?.[0]?.uri.fsPath || ".", ".svstudio_history.db");
      execFile(py, ["-m", "svstudio.cli", "history", "--db", db], (err, stdout) => {
        if (err) { window.showErrorMessage("svstudio history failed: " + err.message); return; }
        window.showInformationMessage(stdout || "No refactoring history.", { modal: false });
      });
    })
  );

  context.subscriptions.push(
    commands.registerCommand("svstudio.undo", async () => {
      const { execFileSync } = require("child_process");
      const py = cfg.get("python") || "python";
      const ws = workspace.workspaceFolders?.[0]?.uri.fsPath || ".";
      const db = path.join(ws, ".svstudio_history.db");
      try {
        const out = execFileSync(py, ["-m", "svstudio.cli", "history", "--db", db, "--limit", "1"]).toString();
        const m = out.match(/^#(\d+)/);
        if (!m) { window.showInformationMessage("Nothing to undo."); return; }
        execFileSync(py, ["-m", "svstudio.cli", "undo", "--db", db, "--run", m[1]]);
        window.showInformationMessage("Undid refactoring run #" + m[1]);
      } catch (e) {
        window.showErrorMessage("svstudio undo failed: " + e.message);
      }
    })
  );

  context.subscriptions.push(
    commands.registerCommand("svstudio.install", async () => {
      const { execFileSync } = require("child_process");
      const py = cfg.get("python") || "python";
      try {
        execFileSync(py, ["-m", "pip", "install", "svstudio"], { stdio: "inherit" });
        window.showInformationMessage("svstudio installed. Reload VSCode.");
      } catch (e) {
        window.showErrorMessage("pip install svstudio failed: " + e.message);
      }
    })
  );

  // Open the analytics Studio (complexity / class graph / recommendations)
  // inside a VSCode webview by launching the local web backend.
  context.subscriptions.push(
    commands.registerCommand("svstudio.studio", async () => {
      const py = cfg.get("python") || "python";
      const ws = workspace.workspaceFolders?.[0]?.uri.fsPath;
      if (!ws) {
        window.showErrorMessage("请先在 VSCode 中打开一个 SystemVerilog 项目文件夹。");
        return;
      }
      const port = 8765;
      try {
        const child = spawn(py, ["-m", "svstudio.cli", "web",
          "--root", ws, "--port", String(port)],
          { detached: true, stdio: "ignore" });
        child.unref();
      } catch (e) {
        window.showErrorMessage("启动 SystemVerilogStudio 失败: " + e.message);
        return;
      }
      const panel = window.createWebviewPanel(
        "svStudio", "SystemVerilogStudio",
        window.ViewColumn.Two, { enableScripts: true, retainContextWhenHidden: true }
      );
      panel.webview.html =
        `<!doctype html><html><head><meta charset="utf-8"></head>` +
        `<body style="margin:0;height:100%">` +
        `<iframe src="http://127.0.0.1:${port}/" ` +
        `style="width:100%;height:100vh;border:0"></iframe></body></html>`;
    })
  );

  client.start();
}

function deactivate() {
  return client ? client.stop() : undefined;
}

module.exports = { activate, deactivate };
