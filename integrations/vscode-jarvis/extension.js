const fs = require("fs");
const http = require("http");
const os = require("os");
const path = require("path");
const vscode = require("vscode");

function readBridgeInfo() {
  const candidates = [];
  const folders = vscode.workspace.workspaceFolders || [];
  for (const f of folders) {
    candidates.push(path.join(f.uri.fsPath, "data", "runtime", "bridge.json"));
  }
  candidates.push(path.join("C:", "collegeproject", "jarvis", "data", "runtime", "bridge.json"));
  candidates.push(path.join(os.homedir(), ".jarvis-bridge.json"));
  for (const p of candidates) {
    if (fs.existsSync(p)) {
      return JSON.parse(fs.readFileSync(p, "utf8"));
    }
  }
  return null;
}

function postJson(info, route, payload) {
  return new Promise((resolve, reject) => {
    const data = JSON.stringify(payload);
    const req = http.request(
      {
        hostname: info.host || "127.0.0.1",
        port: info.port,
        path: route,
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Content-Length": Buffer.byteLength(data),
          Authorization: `Bearer ${info.token}`,
        },
      },
      (res) => {
        let out = "";
        res.on("data", (chunk) => (out += chunk));
        res.on("end", () => {
          try {
            const parsed = JSON.parse(out || "{}");
            if (res.statusCode >= 400) reject(new Error(parsed.error || `HTTP ${res.statusCode}`));
            else resolve(parsed);
          } catch (e) {
            reject(e);
          }
        });
      }
    );
    req.on("error", reject);
    req.write(data);
    req.end();
  });
}

async function runAction(action, askQuestion = false) {
  const editor = vscode.window.activeTextEditor;
  if (!editor) {
    vscode.window.showInformationMessage("JARVIS: Open a file and select code first.");
    return;
  }
  const info = readBridgeInfo();
  if (!info || !info.port || !info.token) {
    vscode.window.showWarningMessage("JARVIS desktop bridge is not running.");
    return;
  }
  const selText = editor.document.getText(editor.selection) || editor.document.getText();
  const diags = vscode.languages
    .getDiagnostics(editor.document.uri)
    .slice(0, 8)
    .map((d) => `L${d.range.start.line + 1}: ${d.message}`)
    .join("\n");
  let question = "";
  if (askQuestion) {
    question = (await vscode.window.showInputBox({ prompt: "Ask JARVIS about this selection" })) || "";
    if (!question.trim()) return;
  }
  const channel = vscode.window.createOutputChannel("JARVIS Copilot");
  channel.show(true);
  channel.appendLine(`JARVIS (${action}) analyzing ${path.basename(editor.document.fileName)}...`);
  try {
    const res = await postJson(info, "/assist", {
      mode: "coding",
      action,
      text: selText.slice(0, 12000),
      file: editor.document.fileName,
      language: editor.document.languageId,
      diagnostics: diags,
      question,
    });
    channel.clear();
    if (res.diagnostics && res.diagnostics.length) {
      channel.appendLine("Static checks:\n- " + res.diagnostics.join("\n- ") + "\n");
    }
    channel.appendLine(res.analysis || "No suggestion returned.");
  } catch (err) {
    channel.appendLine("Error: " + err.message);
  }
}

function activate(context) {
  for (const [cmd, action, ask] of [
    ["jarvis.explain", "explain", false],
    ["jarvis.fix", "fix", false],
    ["jarvis.tests", "tests", false],
    ["jarvis.document", "document", false],
    ["jarvis.ask", "explain", true],
  ]) {
    context.subscriptions.push(vscode.commands.registerCommand(cmd, () => runAction(action, ask)));
  }
}

function deactivate() {}

module.exports = { activate, deactivate };
