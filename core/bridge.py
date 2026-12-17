"""Authenticated localhost-only HTTP JSON bridge for VS Code and local editors."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import logging
from pathlib import Path
import secrets
from threading import Event, Lock, Thread

from config.settings import ROOT
from core.copilot import is_sensitive_window
from tools.coding import CodingCopilot
from tools.writing import WritingAssistant

LOG = logging.getLogger("BRIDGE")
RUNTIME_FILE = ROOT / "data/runtime/bridge.json"


class EditorBridge:
    def __init__(self, settings, prefs_getter, on_event=None):
        self.settings = settings
        self.prefs_getter = prefs_getter
        self.on_event = on_event
        self.token = secrets.token_urlsafe(32)
        self.writing = WritingAssistant()
        self.coding = CodingCopilot()
        self.lock = Lock()
        self.active_context: dict = {}
        self._server: ThreadingHTTPServer | None = None
        self._thread: Thread | None = None
        self.port: int = 0

    def start(self, host: str = "127.0.0.1", port: int = 0) -> int:
        if self._server is not None:
            return self.port
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                return

            def _authorized(self) -> bool:
                auth = self.headers.get("Authorization", "")
                if not auth.startswith("Bearer "):
                    return False
                provided = auth[7:].strip()
                return hmac.compare_digest(provided, bridge.token)

            def _send(self, code: int, body: dict):
                raw = json.dumps(body).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)

            def _read_json(self) -> dict | None:
                try:
                    n = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    return None
                if n <= 0 or n > 262144:
                    return None
                try:
                    return json.loads(self.rfile.read(n).decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    return None

            def do_GET(self):
                if not self._authorized():
                    self._send(401, {"error": "Unauthorized"})
                    return
                if self.path == "/health":
                    prefs = bridge.prefs_getter()
                    self._send(
                        200,
                        {
                            "status": "ok",
                            "model": bridge.settings.model,
                            "coding_assist": getattr(prefs, "coding_assist", True),
                            "writing_assist": getattr(prefs, "writing_assist", True),
                        },
                    )
                    return
                if self.path == "/context":
                    with bridge.lock:
                        self._send(200, dict(bridge.active_context))
                    return
                self._send(404, {"error": "Not found"})

            def do_POST(self):
                if not self._authorized():
                    self._send(401, {"error": "Unauthorized"})
                    return
                data = self._read_json()
                if not isinstance(data, dict):
                    self._send(400, {"error": "Invalid JSON body"})
                    return
                if self.path == "/context":
                    fname = str(data.get("file", ""))[:300]
                    if is_sensitive_window("editor", fname) or Path(fname).name.startswith(".env"):
                        self._send(403, {"error": "Sensitive file excluded"})
                        return
                    with bridge.lock:
                        bridge.active_context = {
                            "editor": str(data.get("editor", "vscode"))[:40],
                            "file": fname,
                            "language": str(data.get("language", ""))[:40],
                            "selection": str(data.get("selection", ""))[:8000],
                            "diagnostics": str(data.get("diagnostics", ""))[:2000],
                            "workspace": str(data.get("workspace", ""))[:300],
                        }
                    self._send(200, {"ok": True})
                    return
                if self.path == "/assist":
                    mode = str(data.get("mode", "coding"))
                    action = str(data.get("action", "explain"))
                    text = str(data.get("text", ""))
                    fname = str(data.get("file", ""))
                    lang = str(data.get("language", ""))
                    diag = str(data.get("diagnostics", ""))
                    question = str(data.get("question", ""))
                    prefs = bridge.prefs_getter()
                    try:
                        if mode == "writing":
                            sugg = bridge.writing.suggest(
                                text,
                                action=action,
                                prefs=prefs,
                                default_model=bridge.settings.model,
                                host=bridge.settings.host,
                                stop=Event(),
                            )
                            self._send(
                                200,
                                {
                                    "mode": "writing",
                                    "action": sugg.action,
                                    "suggested": sugg.suggested,
                                    "diff": sugg.diff,
                                    "source": sugg.source,
                                    "changed": sugg.changed,
                                },
                            )
                        else:
                            res = bridge.coding.analyze(
                                text,
                                action=action,
                                language=lang,
                                filename=fname,
                                diagnostics=diag,
                                question=question,
                                prefs=prefs,
                                default_model=bridge.settings.model,
                                host=bridge.settings.host,
                                stop=Event(),
                            )
                            self._send(200, {"mode": "coding", **res})
                    except Exception as exc:
                        self._send(400, {"error": str(exc)})
                    return
                self._send(404, {"error": "Not found"})

        self._server = ThreadingHTTPServer((host, port), Handler)
        self.port = self._server.server_address[1]
        self._write_runtime_info()
        self._thread = Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        LOG.info("editor_bridge_started port=%d", self.port)
        return self.port

    def _write_runtime_info(self):
        RUNTIME_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = RUNTIME_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"host": "127.0.0.1", "port": self.port, "token": self.token}), encoding="utf-8")
        tmp.replace(RUNTIME_FILE)

    def stop(self):
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(0.5)
            self._thread = None
        try:
            RUNTIME_FILE.unlink(missing_ok=True)
        except OSError:
            pass
