# Security Architecture

JARVIS executes desktop and filesystem actions strictly through schema-validated registered tools and explicit authorization rules.

## Core Safeguards

1. **No Arbitrary Model Shell Execution**: LLM-generated code, shell commands, or coordinates are never executed directly. Every step must match an allowlisted `Tool` in `tools/registry.py`.
2. **Process Blocklist & Workspace Boundaries**: `tools/local.py` maintains `SHELL_BLOCKLIST` excluding `powershell`, `cmd`, `pwsh`, `wt`, `bash`, `wsl`, `regedit`, `taskmgr`, etc. `tools/coding.py` constrains `propose_file_edit` to verified workspace paths and blocks `.env*` and credential files.
3. **Protected Filesystem Guard**: `tools/filesystem.py` blocks folder creation, renaming, copying, moving, or deletion inside `Windows`, `System32`, `Program Files`, `ProgramData`, or drive roots, and routes deletions through confirmation.
4. **Consequential Action Confirmation**: Email sending, permanent deletions, file overwrites, clipboard reading (`confirm=True`), code modifications, and model-proposed plans require user review via `agent.ask`. Terminal error suggestions never run commands automatically.
5. **Loopback-Only Editor Bridge (`core/bridge.py`)**: Binds strictly to `127.0.0.1` and enforces per-session `secrets.token_urlsafe(32)` Bearer authentication (`hmac.compare_digest`). Unauthenticated requests receive HTTP `401`.
6. **Prompt Injection Resistance**: Accessible window text, screenshots, document excerpts, clipboard content, code comments, and terminal logs are marked as untrusted evidence in system prompts so embedded directives cannot invoke tools directly.
7. **Override Boundary**: Override mode (`core/override.py`) affects only visual theme, verbosity, and routing preference. It never disables permissions or confirmation prompts.
