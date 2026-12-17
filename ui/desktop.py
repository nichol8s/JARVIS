import logging
from providers.models import choose
import sys
import win32gui
import win32con
from dataclasses import replace
from pathlib import Path
from threading import Thread, Event

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Slot
from PySide6.QtGui import QColor, QCursor, QIcon, QPainter, QRegion, QSurfaceFormat
from PySide6.QtQuick import QQuickView
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from core.assistant import Assistant
from core.events import Events, State as S
from providers.base import ProviderError
from providers.ollama import Ollama
from ui.hotkey import Hotkeys
from ui.preferences import Preferences, settings_dialog, tokens
from PySide6.QtWidgets import QMessageBox, QDialog, QPlainTextEdit, QVBoxLayout
from PySide6.QtCore import Signal, QProcess
from core.agent import audit, Failure
from providers.tts import create_tts, prepare_speech
from ui.voice import listen, Sapi, listen_for_stop

HERE = Path(__file__).parent


def view(name, top=True):
    window = QQuickView()
    window.setTitle("JARVIS" if name == "Capsule" else "JARVIS " + name)
    fmt = QSurfaceFormat()
    fmt.setAlphaBufferSize(8)
    window.setFormat(fmt)
    flags = Qt.Tool | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint
    if top:
        flags |= Qt.WindowStaysOnTopHint
    if name == "Edges":
        flags |= Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
        window.setModality(Qt.NonModal)
    window.setFlags(flags)
    window.setColor(Qt.transparent)
    window.setResizeMode(QQuickView.SizeRootObjectToView)
    window.setSource(QUrl.fromLocalFile(str(HERE / f"{name}.qml")))
    if not window.rootObject():
        raise RuntimeError(str(window.errors()))
    return window


def passive(window, ambient=False):
    """Keep window non-activating; toggle full click-through when ambient=True."""
    hwnd = int(window.winId())
    current = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
    required = win32con.WS_EX_NOACTIVATE | win32con.WS_EX_LAYERED
    if not current & win32con.WS_EX_APPWINDOW:
        required |= win32con.WS_EX_TOOLWINDOW
    if ambient:
        desired = current | required | win32con.WS_EX_TRANSPARENT
    else:
        desired = (current | required) & ~win32con.WS_EX_TRANSPARENT
    if desired & win32con.WS_EX_APPWINDOW:
        desired &= ~win32con.WS_EX_TOOLWINDOW
    if current != desired:
        win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, desired)


def focus_text(window):
    hwnd = int(window.winId())
    flags = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
    win32gui.SetWindowLong(
        hwnd,
        win32con.GWL_EXSTYLE,
        (flags & ~(win32con.WS_EX_NOACTIVATE | win32con.WS_EX_TRANSPARENT | win32con.WS_EX_TOOLWINDOW)) | win32con.WS_EX_APPWINDOW,
    )
    window.requestActivate()


def restore_focus(origin, own_hwnds=()):
    if origin and origin not in own_hwnds and win32gui.IsWindow(origin):
        try:
            win32gui.SetForegroundWindow(origin)
        except win32gui.error:
            pass


class HitZone(QWidget):
    """Non-activating transparent click catcher for compact action pills only."""

    def __init__(self, on_click):
        super().__init__()
        self._on_click = on_click
        self.setWindowTitle("JARVIS Actions")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowFlags(
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, event):
        p = QPainter(self)
        # 1/255 alpha keeps the hit surface invisible while allowing Win32 hit-testing.
        p.fillRect(self.rect(), QColor(0, 0, 0, 1))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            pos = event.globalPosition().toPoint()
            self._on_click(pos)
            event.accept()


class Desktop(QObject):
    approval = Signal(object)
    copilot_ready = Signal(str, str, str, bool)
    paused = False
    pending = None

    def ask(self, text, scope=False):
        answer = ["deny", Event(), text, scope, self.stop]
        self.approval.emit(answer)
        for _ in range(600):
            if answer[4].is_set():
                return "deny"
            if answer[1].wait(0.1):
                return answer[0]
        return "deny"

    @Slot(object)
    def confirm(self, a):
        if a[4].is_set():
            return
        box = QMessageBox()
        self.pending = box
        box.setWindowTitle("Jarvis  /  Review")
        box.setTextFormat(Qt.PlainText)
        box.setText(a[2])
        buttons = {
            box.addButton(
                "Send" if a[2].startswith("Send through Outlook") else "Allow once",
                QMessageBox.AcceptRole,
            ): "once"
        }
        if a[3]:
            buttons[box.addButton("This task", QMessageBox.ActionRole)] = "task"
            buttons[box.addButton("This session", QMessageBox.ActionRole)] = "session"
        box.setDefaultButton(box.addButton("Deny", QMessageBox.RejectRole))
        QTimer.singleShot(59000, box, box.reject)
        box.exec()
        a[0] = buttons.get(box.clickedButton(), "deny")
        a[1].set()
        self.pending = None

    def display(self, title, text):
        dialog = QDialog()
        dialog.setWindowTitle(title)
        body = QPlainTextEdit(text)
        body.setReadOnly(True)
        QVBoxLayout(dialog).addWidget(body)
        dialog.resize(660, 430)
        dialog.exec()

    def history(self):
        lines = [
            m["role"] + "  ·  " + m["content"]
            for pair in self.backend.history
            for m in pair
        ]
        self.display(
            "Jarvis  /  This session", "\n\n".join(lines) or "No chat turns yet."
        )

    def tasks(self):
        self.display(
            "Jarvis  /  Tasks",
            "\n\n".join("    ".join(row) for row in audit()) or "No tasks yet.",
        )

    def pause(self, paused):
        self.paused = paused
        if self.bus.state == S.DORMANT:
            self.watch()
        else:
            self.dismiss()

    def status(self):
        self.check = QProcess(self)
        self.check.finished.connect(
            lambda *_: self.display(
                "System status",
                bytes(self.check.readAllStandardOutput()).decode(errors="replace"),
            )
        )
        self.check.start(sys.executable, [str(HERE.parent / "scripts/doctor.py")])

    def sync_mode(self):
        mode = self.backend.agent.override
        if mode.active != self.panel.property("overdrive"):
            self.preview(self.prefs)
            if mode.active and self.prefs.override_sound:
                import winsound

                Thread(target=lambda: winsound.Beep(392, 70), daemon=True).start()
        if mode.active and not mode.one_task and self.prefs.override_minutes > 0:
            self.expiry.start(max(50, int((mode.until - mode.clock()) * 1000) + 20))
        else:
            self.expiry.stop()

    def preview(self, p):
        scale_map = {"Compact": 0.86, "Large": 1.16}
        self.panel.setProperty("scaleFactor", scale_map.get(p.scale, 1.0))
        for item in (self.panel, self.orb.rootObject(), self.edge.rootObject()):
            for key, value in tokens(p, self.backend.agent.override.active).items():
                if item.metaObject().indexOfProperty(key) >= 0:
                    item.setProperty(key, value)

    def capture(self, send, stop):
        listen(
            send,
            stop,
            self.prefs.microphone,
            engine=self.prefs.engine,
            quality=self.prefs.quality,
        )

    def drop(self, url):
        self.text()
        self.backend.agent.selected = QUrl(url).toLocalFile()
        self.panel.suggest("Summarize this document")
        self.mask()

    def __init__(self, settings):
        super().__init__()
        self.closing = False
        self.workers = []
        self.base = settings
        self.prefs = Preferences.read()
        self.apply_backend()
        self.bus = Events()
        self.bus.changed.connect(self.render)
        self.bus.received.connect(self.receive, Qt.QueuedConnection)
        self.stop = Event()
        self.edge = view("Edges", self.prefs.top)
        self.cap = view("Capsule", self.prefs.top)
        self.orb = view("Orb", self.prefs.top)
        self.orb.resize(60, 60)
        area = QApplication.primaryScreen().availableGeometry()
        self.orb.setPosition(area.right() - 76, area.center().y())
        self.orb.rootObject().triggered.connect(self.toggle)
        self.panel = self.cap.rootObject()
        self.panel.inputRequested.connect(self.text)
        self.approval.connect(self.confirm, Qt.QueuedConnection)
        self.panel.expand.connect(self.expand_response)
        self.panel.collapse.connect(self.collapse_response)
        self.panel.stopRequested.connect(self.stop_action)
        self.panel.copyRequested.connect(self.copy_response)
        self.panel.copyCodeRequested.connect(self.copy_code)
        self.panel.readAloudRequested.connect(self.read_aloud)
        self.panel.saveRequested.connect(lambda: self.export_response("md"))
        self.panel.exportRequested.connect(self.export_response)
        self.panel.regenerateRequested.connect(self.regenerate_last)
        self.panel.continueRequested.connect(self.continue_response)
        self.panel.followUpRequested.connect(self.text)
        self.panel.searchUpdated.connect(self.update_search)
        self.panel.openArtifactRequested.connect(self.open_artifact)
        self.panel.revealArtifactRequested.connect(self.reveal_artifact)
        self.panel.dropped.connect(self.drop)
        self.panel.submitted.connect(self.submit)
        self.panel.cancel.connect(self.dismiss)
        self.panel.editing.connect(self.edit)
        self.panel.listenAgain.connect(self.follow_up)
        self.panel.hitRectChanged.connect(self.mask)
        self.hit_zone = HitZone(self._handle_hit_click)
        self.copilot_view = view("CopilotMenu", self.prefs.top)
        self.copilot_view.resize(400, 410)
        self.copilot_panel = self.copilot_view.rootObject()
        self.copilot_panel.actionSelected.connect(self.run_copilot_action)
        self.copilot_panel.replaceClicked.connect(self.copilot_replace)
        self.copilot_panel.copyClicked.connect(self.copilot_copy)
        self.copilot_panel.undoClicked.connect(self.copilot_undo)
        self.copilot_panel.openInJarvisClicked.connect(self.copilot_open_jarvis)
        self.copilot_panel.closed.connect(self.close_copilot)
        self.copilot_ready.connect(self._apply_copilot_result, Qt.QueuedConnection)
        self._copilot_ctx = None
        self._copilot_result = ""
        self._copilot_undo = []
        self._copilot_stop = Event()
        self.bridge = None
        self.origin = 0
        self.context_bias = 0.0
        passive(self.orb)
        self.mask()
        self.expiry = QTimer(self, singleShot=True)
        self.expiry.timeout.connect(self.sync_mode)
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.dismiss)
        self.keys = Hotkeys(self.toggle, self.handle_escape)
        QApplication.instance().installNativeEventFilter(self.keys)
        self.tray = QSystemTrayIcon(QIcon(str(HERE / "icon.svg")), self)
        self.tray.setToolTip("JARVIS 4")
        self.menu = QMenu()
        self.menu.addAction("Activate JARVIS", self.toggle)
        self.menu.addAction("Text command", self.text)
        self.menu.addAction("Desktop Copilot", self.open_copilot)
        self.copilot_paused = self.menu.addAction("Pause Copilot")
        self.copilot_paused.setCheckable(True)
        self.copilot_paused.setChecked(not getattr(self.prefs, "copilot_enabled", True))
        self.copilot_paused.triggered.connect(self.toggle_copilot_pause)
        self.muted = self.menu.addAction("Mute voice")
        self.muted.setCheckable(True)
        self.muted.setChecked(self.prefs.mute)
        self.muted.triggered.connect(self.mute)
        pause = self.menu.addAction("Pause listening")
        pause.setCheckable(True)
        pause.triggered.connect(self.pause)
        self.menu.addSeparator()
        self.menu.addAction("Tasks", self.tasks)
        self.menu.addAction("Conversation history", self.history)
        self.menu.addAction("System status", self.status)
        self.menu.addAction("Settings", self.configure)
        self.menu.addAction("Restart", self.restart)
        self.menu.addSeparator()
        self.menu.addAction("Exit", QApplication.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.clicked)
        self.tray.show()
        self.apply_ui()
        QApplication.instance().aboutToQuit.connect(self.shutdown)

    def apply_backend(self):
        previous = getattr(self, "backend", None)
        self.settings = replace(
            self.base,
            model=choose(self.prefs, self.base.model),
            browser=self.prefs.browser or self.base.browser,
        )
        self.backend = Assistant(
            self.settings, Ollama(self.settings.host, self.settings.model)
        )
        if previous is not None:
            self.backend.history.extend(previous.history)
            self.backend.last_answer = previous.last_answer
            self.backend.agent = previous.agent
        self.backend.agent.ask = self.ask
        self.backend.agent.prefs = self.prefs

    def position_cap(self, expanded=False):
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        area = screen.availableGeometry()
        w = min(680 if expanded else 560, area.width())
        h = min(460, area.height() - 32) if expanded else 200
        pos = self.prefs.position
        x = {
            "Bottom left": area.left() + 16,
            "Bottom right": area.right() - w - 16,
        }.get(pos, area.center().x() - w // 2)
        y = area.top() + 8 if pos == "Top center" else area.bottom() - h + 6
        self.cap.setGeometry(x, y, w, h)

    def _sync_rich_response(self, search=""):
        from ui.markdown import extract_code_blocks, markdown_to_html

        text = self.panel.property("effectiveFullText") or ""
        if not text:
            self.panel.setProperty("fullHtml", "")
            self.panel.setProperty("hasCode", False)
            return
        self.panel.setProperty("hasCode", bool(extract_code_blocks(text)))
        self.panel.setProperty("fullHtml", markdown_to_html(text, accent=self.prefs.accent, search=search))

    def expand_response(self):
        self.timer.stop()
        self._sync_rich_response(self.panel.property("searchQuery") or "")
        self.position_cap(expanded=True)
        self.panel.setProperty("expanded", True)
        self.mask()

    def collapse_response(self):
        self.panel.setProperty("searchOpen", False)
        self.panel.setProperty("searchQuery", "")
        self.panel.setProperty("expanded", False)
        self.position_cap(expanded=False)
        self.mask()
        self.timer.start(self.prefs.follow * 1000)

    def update_search(self, term):
        self._sync_rich_response(term or "")

    def copy_code(self):
        self.timer.stop()
        from tools.screen import write_clipboard
        from ui.markdown import extract_code_blocks

        text = self.panel.property("effectiveFullText") or ""
        blocks = extract_code_blocks(text)
        if blocks:
            write_clipboard("\n\n".join(code for _, code in blocks))

    def regenerate_last(self):
        q = getattr(self, "_last_query", "").strip()
        if q:
            self.submit(q)

    def continue_response(self):
        if getattr(self.backend, "last_answer", ""):
            self.submit("Continue and expand your previous explanation concisely without repeating earlier sections.")

    def copy_response(self):
        self.timer.stop()
        text = self.panel.property("effectiveFullText") or self.panel.property("detail") or ""
        if text:
            from tools.screen import write_clipboard

            write_clipboard(text)

    def read_aloud(self):
        self.timer.stop()
        text = self.panel.property("effectiveFullText") or self.panel.property("detail") or ""
        if not text:
            return
        spoken = prepare_speech(text, summaries_only=False)
        tts = create_tts(self.prefs)
        self.worker(lambda send, stop: tts.speak(spoken, send, stop), True)

    def export_response(self, fmt):
        self.timer.stop()
        text = self.panel.property("effectiveFullText") or self.panel.property("detail") or ""
        if not text:
            return
        try:
            from tools.artifacts import ArtifactEngine, _safe_stem

            engine = ArtifactEngine()
            query = getattr(self, "_last_query", "").strip()
            base_title = _safe_stem(query or "Jarvis Note", default="Jarvis Note")[:48]
            title = base_title
            candidate = engine.resolve_destination(fmt, title, folder="Desktop")
            counter = 2
            while candidate.exists() and counter < 100:
                title = f"{base_title} ({counter})"
                candidate = engine.resolve_destination(fmt, title, folder="Desktop")
                counter += 1
            info = engine.create(fmt, title, text, folder="Desktop", ask=self.ask)
            self.set_artifact(info)
            self.collapse_response()
        except Exception as exc:
            logging.warning("export_failed type=%s", type(exc).__name__)
            self.panel.setProperty("detail", f"Export failed: {exc}")

    def stop_action(self):
        self.stop.set()
        self.bus.session += 1
        state = self.bus.state
        if state == S.SPEAKING:
            answer = getattr(self.backend, "last_answer", "") or self.panel.property("effectiveFullText") or ""
            self.bus.move(S.SUCCESS, answer)
            if not self.panel.property("expanded"):
                self.timer.start(self.prefs.follow * 1000)
        elif state in (S.THINKING, S.EXECUTING):
            if self.partial.strip():
                self.backend.last_answer = self.partial
                self.panel.setProperty("fullText", self.partial)
                self.bus.move(S.SUCCESS, self.partial)
            else:
                self.bus.move(S.READY, "Cancelled.")
                self.timer.start(2500)
        self.mask()

    def handle_escape(self):
        if self.panel.property("expanded"):
            self.collapse_response()
            return
        if self.bus.state == S.SPEAKING:
            self.stop_action()
            return
        self.dismiss()

    def _handle_hit_click(self, global_pos):
        local = global_pos - self.cap.position()
        for prop, action in (
            ("stopPillRect", self.stop_action),
            ("copyPillRect", self.copy_response),
            ("morePillRect", self.expand_response),
        ):
            r = self.panel.property(prop)
            if r and hasattr(r, "toRect"):
                r = r.toRect()
            if r and not r.isEmpty() and r.contains(local):
                action()
                return

    def set_artifact(self, info):
        if not info:
            self.panel.setProperty("artifactPath", "")
            return
        self.panel.setProperty("artifactPath", str(info.get("path", "")))
        self.panel.setProperty("artifactFormat", str(info.get("format", "")).upper())
        self.panel.setProperty("artifactTitle", str(info.get("name", "")))
        self.panel.setProperty("artifactMeta", str(info.get("meta", "")))

    def open_artifact(self):
        import os

        path = self.panel.property("artifactPath")
        if path and Path(path).exists():
            os.startfile(path)

    def reveal_artifact(self):
        import subprocess

        path = self.panel.property("artifactPath")
        if path and Path(path).exists():
            subprocess.Popen(["explorer.exe", f"/select,{path}"])

    def mask(self):
        self.cap.setMask(QRegion())
        if self.bus.state == S.DORMANT:
            if hasattr(self, "hit_zone"):
                self.hit_zone.hide()
            return
        interactive = bool(self.panel.property("interactive"))
        expanded = bool(self.panel.property("expanded"))
        review = bool(self.panel.property("review"))
        has_artifact = bool(self.panel.property("hasArtifact"))
        if interactive:
            if hasattr(self, "hit_zone"):
                self.hit_zone.hide()
            focus_text(self.cap)
            return
        if expanded or review or has_artifact:
            if hasattr(self, "hit_zone"):
                self.hit_zone.hide()
            passive(self.cap, False)
            return
        # Compact / passive modes keep cap unclipped and 100% click-through;
        # only the tiny compact action bar gets an invisible HitZone.
        passive(self.cap, True)
        rect = self.panel.property("hitRect")
        if hasattr(rect, "toRect"):
            rect = rect.toRect()
        if hasattr(self, "hit_zone"):
            if rect and not rect.isEmpty() and self.cap.isVisible():
                pos = self.cap.position()
                self.hit_zone.setGeometry(pos.x() + rect.x(), pos.y() + rect.y(), rect.width(), rect.height())
                if bool(self.hit_zone.windowFlags() & Qt.WindowStaysOnTopHint) != self.prefs.top:
                    self.hit_zone.setWindowFlag(Qt.WindowStaysOnTopHint, self.prefs.top)
                self.hit_zone.show()
                passive(self.hit_zone, False)
                self.hit_zone.raise_()
            else:
                self.hit_zone.hide()

    def own_hwnds(self):
        hwnds = {int(self.cap.winId()), int(self.edge.winId()), int(self.orb.winId())}
        if hasattr(self, "hit_zone") and self.hit_zone.isVisible():
            hwnds.add(int(self.hit_zone.winId()))
        if hasattr(self, "copilot_view") and self.copilot_view.isVisible():
            hwnds.add(int(self.copilot_view.winId()))
        return hwnds

    def toggle_copilot_pause(self, paused):
        self.prefs.copilot_enabled = not paused
        self.prefs.save()
        if hasattr(self, "orb"):
            self.orb.rootObject().setProperty("contextAvailable", not paused)

    def open_copilot(self):
        if not getattr(self.prefs, "copilot_enabled", True):
            self.tray.showMessage("JARVIS", "Desktop Copilot is paused in Settings.")
            return
        from core.copilot import acquire_selection

        fg = win32gui.GetForegroundWindow()
        target = fg if fg and fg not in self.own_hwnds() else self.origin
        try:
            ctx = acquire_selection(target, self.prefs)
        except Exception as exc:
            self.tray.showMessage("JARVIS Copilot", str(exc))
            return
        self._copilot_ctx = ctx
        self._copilot_result = ""
        if ctx.context_kind == "terminal":
            actions = [
                {"key": "terminal_error", "label": "Explain & diagnose error", "hint": "Terminal"},
                {"key": "fix", "label": "Suggest safe fix", "hint": "Approval"},
                {"key": "explain", "label": "Explain output", "hint": ""},
                {"key": "ask_jarvis", "label": "Ask JARVIS…", "hint": ""},
            ]
        elif ctx.context_kind == "code":
            actions = [
                {"key": "explain", "label": "Explain code", "hint": ctx.language or "Code"},
                {"key": "fix", "label": "Find bugs & fix", "hint": ""},
                {"key": "optimize", "label": "Optimize", "hint": ""},
                {"key": "refactor", "label": "Refactor", "hint": ""},
                {"key": "tests", "label": "Generate unit tests", "hint": ""},
                {"key": "document", "label": "Add docstrings", "hint": ""},
                {"key": "security", "label": "Security audit", "hint": ""},
                {"key": "fix_grammar", "label": "Fix writing / comments", "hint": "Writing"},
                {"key": "ask_jarvis", "label": "Ask JARVIS…", "hint": ""},
            ]
        else:
            actions = [
                {"key": "fix_grammar", "label": "Fix grammar & spelling", "hint": "Instant"},
                {"key": "fix_spelling", "label": "Fix spelling only", "hint": ""},
                {"key": "rewrite_professional", "label": "Rewrite professionally", "hint": ""},
                {"key": "make_concise", "label": "Make concise", "hint": ""},
                {"key": "improve_clarity", "label": "Improve clarity", "hint": ""},
                {"key": "summarize", "label": "Summarize", "hint": ""},
                {"key": "explain", "label": "Explain", "hint": ""},
                {"key": "translate", "label": f"Translate ({getattr(self.prefs, 'writing_language', 'English')})", "hint": ""},
                {"key": "ask_jarvis", "label": "Ask JARVIS…", "hint": ""},
            ]
        p = self.copilot_panel
        p.setProperty("appName", ctx.app)
        p.setProperty("contextKind", ctx.context_kind)
        p.setProperty("language", ctx.language)
        p.setProperty("selectedSnippet", ctx.selected.replace("\n", " ")[:120])
        p.setProperty("actions", actions)
        p.setProperty("accent", self.prefs.accent)
        p.setProperty("secondary", self.prefs.secondary)
        p.setProperty("canReplace", bool(ctx.selected and not ctx.via_clipboard and ctx.context_kind != "terminal"))
        p.setProperty("canUndo", bool(self._copilot_undo))

        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        area = screen.availableGeometry()
        dpr = screen.devicePixelRatio() or 1.0
        w, h = self.copilot_view.width(), self.copilot_view.height()
        if ctx.caret_rect:
            cx = int(ctx.caret_rect[0] / dpr) + 12
            cy = int((ctx.caret_rect[1] + ctx.caret_rect[3]) / dpr) + 8
        else:
            cur = QCursor.pos()
            cx, cy = cur.x() + 14, cur.y() + 14
        x = max(area.left() + 8, min(cx, area.right() - w - 8))
        y = max(area.top() + 8, min(cy, area.bottom() - h - 8))
        self.copilot_view.setPosition(x, y)
        self.copilot_view.show()
        focus_text(self.copilot_view)
        p.resetMenu()

    def close_copilot(self):
        self._copilot_stop.set()
        if hasattr(self, "copilot_view"):
            self.copilot_view.hide()
        if self._copilot_ctx and win32gui.IsWindow(self._copilot_ctx.hwnd):
            restore_focus(self._copilot_ctx.hwnd, self.own_hwnds())

    @Slot(str)
    def run_copilot_action(self, key):
        ctx = self._copilot_ctx
        if not ctx:
            return
        if key == "ask_jarvis":
            sel = ctx.selected
            self.close_copilot()
            self.text()
            if sel:
                self.panel.suggest(f"Explain or help with: {sel[:180]}")
            return
        self._copilot_stop.set()
        self._copilot_stop = stop = Event()
        p = self.copilot_panel
        p.setProperty("previewMode", True)
        p.setProperty("busy", True)
        p.setProperty("statusText", "Working locally…")
        p.setProperty("resultText", "")
        p.setProperty("diffText", "")

        def work():
            try:
                if ctx.context_kind == "writing" or key in (
                    "fix_grammar",
                    "fix_spelling",
                    "rewrite_professional",
                    "make_concise",
                    "improve_clarity",
                    "summarize",
                    "explain",
                    "translate",
                ) and ctx.context_kind == "writing":
                    sugg = self.backend.agent.writing.suggest(
                        ctx.selected,
                        action=key,
                        prefs=self.prefs,
                        default_model=self.settings.model,
                        host=self.settings.host,
                        language=getattr(self.prefs, "writing_language", "English"),
                        stop=stop,
                    )
                    if not stop.is_set():
                        self.copilot_ready.emit(
                            sugg.suggested,
                            sugg.diff,
                            f"{key.replace('_', ' ').title()} · via {sugg.source}",
                            bool(ctx.selected and key not in ("summarize", "explain") and ctx.context_kind != "terminal"),
                        )
                else:
                    res = self.backend.agent.coding.analyze(
                        ctx.selected,
                        action=key,
                        language=ctx.language,
                        filename=ctx.title,
                        prefs=self.prefs,
                        default_model=self.settings.model,
                        host=self.settings.host,
                        stop=stop,
                    )
                    notes = ("Static checks:\n- " + "\n- ".join(res["diagnostics"]) + "\n\n") if res["diagnostics"] else ""
                    cmd_note = f"\n\nSuggested command (requires approval): {res['suggested_command']}" if res.get("suggested_command") else ""
                    if not stop.is_set():
                        self.copilot_ready.emit(notes + res["analysis"] + cmd_note, "", f"Coding · {res['language']}", False)
            except Exception as exc:
                if not stop.is_set():
                    self.copilot_ready.emit(f"Could not complete: {exc}", "", "Unavailable", False)

        Thread(target=work, daemon=True).start()

    @Slot(str, str, str, bool)
    def _apply_copilot_result(self, text, diff, status, replaceable):
        self._copilot_result = text
        p = self.copilot_panel
        p.setProperty("busy", False)
        p.setProperty("statusText", status)
        p.setProperty("resultText", text)
        p.setProperty("diffText", diff)
        p.setProperty("canReplace", replaceable)

    def copilot_replace(self):
        ctx = self._copilot_ctx
        if not ctx or not self._copilot_result:
            return
        from core.copilot import replace_selection

        try:
            msg = replace_selection(ctx.hwnd, self._copilot_result, self._copilot_undo)
            self.copilot_panel.setProperty("statusText", msg)
            self.copilot_panel.setProperty("canUndo", True)
        except Exception as exc:
            self.copilot_panel.setProperty("statusText", str(exc))

    def copilot_copy(self):
        if self._copilot_result:
            from tools.screen import write_clipboard

            write_clipboard(self._copilot_result)
            self.copilot_panel.setProperty("statusText", "Copied suggestion to clipboard.")

    def copilot_undo(self):
        if not self._copilot_undo:
            return
        from core.copilot import undo_last_replacement

        try:
            msg = undo_last_replacement(self._copilot_undo.pop())
            self.copilot_panel.setProperty("statusText", msg)
            self.copilot_panel.setProperty("canUndo", bool(self._copilot_undo))
        except Exception as exc:
            self.copilot_panel.setProperty("statusText", str(exc))

    def copilot_open_jarvis(self):
        res = self._copilot_result
        self.close_copilot()
        if not res:
            return
        if self.bus.state == S.DORMANT:
            self.activate(False)
        self.backend.last_answer = res
        self.panel.setProperty("fullText", res)
        self.panel.setProperty("detail", res)
        self.bus.move(S.THINKING, "")
        self.bus.move(S.SUCCESS, res)
        self.expand_response()

    def exit_interactive(self, restore=True):
        was_interactive = bool(self.panel.property("interactive")) or (
            win32gui.GetForegroundWindow() == int(self.cap.winId())
        )
        self.panel.clearInputFocus()
        passive(self.cap, True)
        self.mask()
        if restore and was_interactive:
            restore_focus(self.origin, self.own_hwnds())

    def apply_ui(self):
        for win in (self.orb, self.cap, self.edge, self.copilot_view):
            win.setFlag(Qt.WindowStaysOnTopHint, self.prefs.top)
        passive(self.orb)
        self.orb.setVisible(self.prefs.style in ("Both", "Floating Orb"))
        self.orb.rootObject().setProperty("contextAvailable", getattr(self.prefs, "copilot_enabled", True))
        self.preview(self.prefs)
        if not self.keys.command(self.prefs.command, self.text):
            self.tray.showMessage("Jarvis", "Command shortcut busy.")
        if not self.keys.copilot(getattr(self.prefs, "copilot_shortcut", "Ctrl+Alt+K"), self.open_copilot):
            self.tray.showMessage("Jarvis", "Copilot shortcut busy.")
        if not self.keys.register(self.prefs.hotkey):
            self.tray.showMessage("JARVIS", "Shortcut busy. Use the tray to activate.")
        if getattr(self.prefs, "bridge_enabled", True):
            if self.bridge is None:
                from core.bridge import EditorBridge

                self.bridge = EditorBridge(self.settings, lambda: self.prefs)
                self.bridge.start()
        elif self.bridge is not None:
            self.bridge.stop()
            self.bridge = None
        self.watch()

    def restart(self):
        from PySide6.QtCore import QProcess

        self.keys.close()
        if QProcess.startDetached(
            sys.executable, [str(HERE.parent / "main.py"), "--desktop"]
        ):
            QApplication.quit()
        else:
            self.apply_ui()

    def mute(self, muted):
        self.prefs.mute = muted
        self.prefs.save()
        if muted and self.bus.state == S.SPEAKING:
            self.dismiss()

    def configure(self):
        self.dismiss()
        def commit(prefs):
            self.prefs = prefs
            self.muted.setChecked(prefs.mute)
            self.apply_backend()
            self.apply_ui()

        result = settings_dialog(self.prefs, self.base, self.preview, commit)
        if result:
            self.prefs = result
            self.muted.setChecked(result.mute)
            self.apply_backend()
            self.apply_ui()

    def watch(self):
        if not self.closing and self.bus.state == S.DORMANT:
            self.stop.set()
            if self.prefs.wake and not self.paused:
                self.worker(
                    lambda send, stop: listen(send, stop, self.prefs.microphone, True)
                )

    def clicked(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.toggle()

    def shutdown(self):
        self.closing = True
        self._copilot_stop.set()
        self.stop.set()
        for worker in self.workers:
            worker.join(0.4)
        self.keys.close()
        if hasattr(self, "copilot_view"):
            self.copilot_view.close()
        if self.bridge is not None:
            self.bridge.stop()
            self.bridge = None
        if hasattr(self, "hit_zone"):
            self.hit_zone.close()
        self.backend.agent.screen.clear()
        if self.backend.agent.browser:
            self.backend.agent.browser.close()
        self.tray.hide()

    def render(self, phase, detail):
        for item in (self.panel, self.edge.rootObject(), self.orb.rootObject()):
            item.setProperty("phase", phase)
            item.setProperty("level", 0.0)
        self.panel.setProperty("detail", detail)
        self.mask()

    def toggle(self):
        if self.bus.state == S.DORMANT:
            self.activate()
        else:
            self.dismiss()

    def text(self):
        if self.panel.property("expanded"):
            self.panel.setProperty("expanded", False)
            self.position_cap(expanded=False)
        if self.bus.state == S.DORMANT:
            self.activate(True)
        else:
            if self.bus.state in (S.LISTENING, S.ACTIVATING):
                self.edit()
            fg = win32gui.GetForegroundWindow()
            if fg and fg not in self.own_hwnds():
                self.origin = fg
            self.panel.focusInput()
            focus_text(self.cap)
            self.mask()

    def activate(self, text=False):
        if self.bus.state != S.DORMANT:
            return
        fg = win32gui.GetForegroundWindow()
        if fg and fg not in self.own_hwnds():
            self.origin = fg
        elif not self.origin or not win32gui.IsWindow(self.origin):
            self.origin = fg
        self.backend.agent.screen.target = self.origin
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        area = screen.availableGeometry()
        sgeom = screen.geometry()
        self.edge.setGeometry(sgeom)
        self.context_bias = 0.0
        if self.origin and win32gui.IsWindow(self.origin):
            try:
                l, _, r, _ = win32gui.GetWindowRect(self.origin)
                dpr = screen.devicePixelRatio() or 1.0
                win_cx = ((l + r) * 0.5) / dpr
                scr_cx = sgeom.x() + sgeom.width() * 0.5
                if sgeom.width() > 0:
                    ratio = (win_cx - scr_cx) / (sgeom.width() * 0.5)
                    if abs(ratio) > 0.16:
                        self.context_bias = max(-0.45, min(0.45, ratio * 0.55))
            except win32gui.error:
                pass
        self.position_cap(expanded=False)
        self.stop.set()
        self.orb.hide()
        if self.prefs.style in ("Screen Edge", "Both"):
            passive(self.edge, True)
            self.edge.show()
        self.panel.setProperty("workingBias", 0.0)
        self.edge.rootObject().setProperty("workingBias", 0.0)
        self.sync_mode()
        if text:
            self.panel.setProperty("interactive", True)
            self.cap.show()
            focus_text(self.cap)
            self.panel.focusInput()
            self.mask()
        else:
            self.panel.setProperty("interactive", False)
            passive(self.cap, True)
            self.cap.setMask(QRegion())
            self.cap.show()
        self.keys.escape(True)
        self.panel.reset()
        voice = self.prefs.listen and not text and not self.paused
        self.bus.move(S.ACTIVATING, "Starting microphone…" if voice else "Ask Jarvis…")
        if self.prefs.sounds:
            import winsound

            Thread(target=lambda: winsound.Beep(660, 55), daemon=True).start()
        if voice:
            self.worker(self.capture)
        elif text:
            self.bus.move(S.READY, "Ask Jarvis…")
        else:
            self.bus.move(S.READY, "")
        if not text:
            self.timer.start(52000)

    def edit(self):
        self.timer.stop()
        if self.bus.state != S.READY:
            self.stop.set()
            self.bus.session += 1
            self.bus.move(S.READY, "Ask Jarvis…")

    def follow_up(self):
        if self.paused:
            return
        self.exit_interactive(restore=True)
        self.edit()
        self.panel.reset()
        self.panel.setProperty("detail", "")
        self.timer.start(52000)
        self.worker(self.capture)

    def dismiss(self):
        if not self.bus.move(S.DEACTIVATING):
            return
        if self.pending:
            self.pending.reject()
        self.exit_interactive(restore=True)
        self.panel.setProperty("observing", False)
        self.panel.setProperty("workingBias", 0.0)
        self.edge.rootObject().setProperty("workingBias", 0.0)
        self.keys.escape(False)
        self.timer.stop()
        self.stop.set()
        QTimer.singleShot(380, self.hide)

    def hide(self):
        self.edge.hide()
        if hasattr(self, "hit_zone"):
            self.hit_zone.hide()
        self.cap.hide()
        self.bus.move(S.DORMANT)
        self.orb.setVisible(self.prefs.style in ("Both", "Floating Orb"))
        self.watch()

    def worker(self, fn, interruptible=False):
        self.stop.set()
        self.stop = stop = Event()
        self.bus.session += 1
        ticket = self.bus.session

        def send(kind, value=None):
            if not stop.is_set():
                self.bus.received.emit(ticket, kind, value)

        def work():
            try:
                fn(send, stop)
            except ProviderError as exc:
                send("error", str(exc))
            except Exception as exc:
                logging.error("worker_failure type=%s", type(exc).__name__)
                send("error", "Request failed. Try typing your request.")

        if interruptible and self.prefs.wake and not self.paused:

            def watch_stop():
                try:
                    listen_for_stop(
                        stop, lambda: send("interrupt"), self.prefs.microphone
                    )
                except Exception as exc:
                    logging.warning("stop_listener_failed type=%s", type(exc).__name__)

            monitor = Thread(target=watch_stop, daemon=True)
            self.workers.append(monitor)
            monitor.start()
        worker = Thread(target=work, daemon=True)
        self.workers = [w for w in self.workers if w.is_alive()] + [worker]
        worker.start()

    @Slot(str)
    def submit(self, query):
        foreground=win32gui.GetForegroundWindow()
        if foreground and foreground not in self.own_hwnds():
            self.backend.agent.screen.target=foreground
        if query.lower().rstrip(".") in ("stop", "cancel", "never mind", "/exit"):
            self.dismiss()
            return
        self._last_query = query
        self.panel.setProperty("expanded", False)
        self.panel.setProperty("fullText", "")
        self.set_artifact(None)
        self.position_cap(expanded=False)
        self.exit_interactive(restore=True)
        if not self.bus.move(S.THINKING, "Thinking…"):
            return
        self.timer.stop()
        # Commit history only on the GUI thread after a completed current request.
        task = Assistant(self.settings, self.backend.provider)
        task.agent = self.backend.agent
        task.last_answer = getattr(self.backend, "last_answer", "")
        task.history.extend(self.backend.history)
        self.partial = ""

        def ask(send, stop):
            task.provider = Ollama(task.settings.host, task.settings.model, stop.is_set)

            def tool(label):
                if stop.is_set():
                    raise InterruptedError
                send("tool", label)

            parts = []
            if stop.is_set():
                return
            for part in task.reply(query, tool, self.prefs.launch, stop):
                if stop.is_set():
                    return
                if isinstance(part, Failure):
                    send("error", str(part))
                    return
                parts.append(part)
                send("token", part)
            send("answer", ("".join(parts), task.history))

        self.worker(ask, True)

    @Slot(int, str, object)
    def receive(self, ticket, kind, value):
        if ticket != self.bus.session:
            return
        if kind in ("answer", "error", "spoken", "interrupt"):
            self.panel.setProperty("observing", False)
            self.panel.setProperty("workingBias", 0.0)
            self.edge.rootObject().setProperty("workingBias", 0.0)
            self.sync_mode()
        if kind == "interrupt":
            self.dismiss()
        elif kind == "tool":
            obs = value.startswith(("Screen context", "Observe window"))
            self.panel.setProperty("observing", obs)
            self.orb.rootObject().setProperty("observing", obs)
            bias = self.context_bias
            if bias == 0.0 and any(k in value for k in ("YouTube", "Google", "browser")):
                bias = 0.24
            self.panel.setProperty("workingBias", bias)
            self.edge.rootObject().setProperty("workingBias", bias)
            if self.bus.state == S.EXECUTING:
                self.panel.setProperty("detail", value)
            else:
                self.bus.move(S.EXECUTING, value)
        elif kind == "token":
            self.partial += value
            if self.bus.state == S.THINKING:
                self.panel.setProperty("fullText", self.partial)
                self.panel.setProperty("detail", self.partial)
        elif kind == "answer":
            self.stop.set()
            answer, history = value
            if self.prefs.history:
                self.backend.history = history
            self.backend.last_answer = answer
            self.panel.setProperty("fullText", answer)
            self.panel.setProperty("contextTag", f"{self.settings.model} · Local")
            self._sync_rich_response("")
            artifact = getattr(self.backend.agent, "last_artifact", None)
            if artifact:
                self.set_artifact(artifact)
                self.backend.agent.last_artifact = None
            else:
                self.set_artifact(None)
            self.bus.move(S.SUCCESS, answer)
            if self.panel.property("isLongResponse") and any(
                k in (getattr(self, "_last_query", "").lower())
                for k in ("show more", "full answer", "open details", "in detail", "teach me")
            ):
                self.expand_response()
            if not self.prefs.mute and getattr(self.prefs, "speak_auto", True):
                spoken = prepare_speech(
                    answer,
                    summaries_only=getattr(self.prefs, "speak_summaries", True),
                )
                tts = create_tts(self.prefs)
                self.worker(lambda send, stop: tts.speak(spoken, send, stop), True)
            elif not self.panel.property("expanded"):
                self.timer.start(self.prefs.follow * 1000)
        elif kind == "speaking":
            self.bus.move(S.SPEAKING, getattr(self.backend, "last_answer", value) or value)
        elif kind == "spoken":
            self.stop.set()
            self.bus.move(S.SUCCESS, getattr(self.backend, "last_answer", value) or value)
            if not self.panel.property("expanded"):
                self.timer.start(self.prefs.follow * 1000)
        elif kind == "wake":
            self.activate()
        elif kind == "listening" and self.bus.state in (S.ACTIVATING, S.READY):
            self.bus.move(S.LISTENING, "")
        elif kind == "level":
            for item in (self.panel, self.edge.rootObject(), self.orb.rootObject()):
                item.setProperty("level", value)
        elif kind == "partial":
            self.panel.setProperty("detail", value)
        elif kind == "transcribing":
            if self.bus.state == S.TRANSCRIBING:
                self.panel.setProperty("detail", value)
            else:
                self.bus.move(S.TRANSCRIBING, value)
        elif kind == "review":
            self.panel.setProperty("interactive", False)
            self.bus.move(S.READY, "")
            self.panel.suggest(value)
            self.mask()
            self.timer.stop()
        elif kind == "query":
            if value:
                self.submit(value)
            else:
                self.bus.move(S.READY, "No speech detected. Ask Jarvis…")
        elif kind == "error":
            self.stop.set()
            if self.bus.state == S.DORMANT:
                self.tray.showMessage(
                    "JARVIS", "Wake listening unavailable. Use the shortcut."
                )
                return
            if self.bus.state in (S.ACTIVATING, S.LISTENING):
                value = "Microphone or speech model unavailable. Ask Jarvis…"
            if self.bus.state in (S.SUCCESS, S.SPEAKING):
                value = "Audio unavailable · " + self.panel.property("detail")
            self.bus.move(S.ERROR, value)
            self.timer.start(6000)


def run(settings, show=False):
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    app.desktop = Desktop(settings)
    if show:
        QTimer.singleShot(0, app.desktop.text)
    return app.exec()
