# JARVIS VS Code Bridge Extension

This lightweight extension connects VS Code to a running local JARVIS Desktop instance over an authenticated loopback-only HTTP bridge (`127.0.0.1` + ephemeral per-session bearer token written to `data/runtime/bridge.json`).

## Capabilities

- `JARVIS: Explain Selection`
- `JARVIS: Fix Selection / Error`
- `JARVIS: Generate Unit Tests`
- `JARVIS: Add Docstrings & Comments`
- `JARVIS: Ask About Selection`

Never automatically overwrites workspace files. Outputs recommendations into the **JARVIS Copilot** panel.

## Local Development Installation

Copy or symlink this folder into `%USERPROFILE%\.vscode\extensions\jarvis-copilot-bridge`, reload VS Code, and ensure JARVIS Desktop (`main.py --desktop`) is running.

## Antigravity Compatibility Note

Because Antigravity is a Chromium/Electron VS Code-compatible host whose extension marketplace/extension directory isolation varies by build, this integration targets standard VS Code Extension Host APIs (`vscode.window`, `vscode.languages.getDiagnostics`) and remains untested for automatic sideloading inside Antigravity. Global Desktop Copilot (`Ctrl+Alt+K`) and UIA selection work directly on any active window without modifying IDE internals.
