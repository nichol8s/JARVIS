import logging
from providers.models import choose
import sys
import win32gui
import win32con
from dataclasses import replace
from pathlib import Path
from threading import Thread, Event

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Slot
from PySide6.QtGui import QCursor, QIcon, QRegion, QSurfaceFormat
from PySide6.QtQuick import QQuickView
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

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


class Desktop(QObject):
    approval = Signal(object)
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
        self.panel.copyRequested.connect(self.copy_response)
        self.panel.readAloudRequested.connect(self.read_aloud)
        self.panel.saveRequested.connect(lambda: self.export_response("md"))
        self.panel.exportRequested.connect(self.export_response)
        self.panel.openArtifactRequested.connect(self.open_artifact)
        self.panel.revealArtifactRequested.connect(self.reveal_artifact)
        self.panel.dropped.connect(self.drop)
        self.panel.submitted.connect(self.submit)
        self.panel.cancel.connect(self.dismiss)
        self.panel.editing.connect(self.edit)
        self.panel.listenAgain.connect(self.follow_up)
        self.panel.hitRectChanged.connect(self.mask)
        self.origin = 0
        self.context_bias = 0.0
        passive(self.orb)
        self.mask()
        self.expiry = QTimer(self, singleShot=True)
        self.expiry.timeout.connect(self.sync_mode)
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.dismiss)
        self.keys = Hotkeys(self.toggle, self.dismiss)
        QApplication.instance().installNativeEventFilter(self.keys)
        self.tray = QSystemTrayIcon(QIcon(str(HERE / "icon.svg")), self)
        self.tray.setToolTip("JARVIS 3.2")
        self.menu = QMenu()
        self.menu.addAction("Activate JARVIS", self.toggle)
        self.menu.addAction("Text command", self.text)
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

    def expand_response(self):
        self.timer.stop()
        self.position_cap(expanded=True)
        self.panel.setProperty("expanded", True)
        self.mask()

    def collapse_response(self):
        self.panel.setProperty("expanded", False)
        self.position_cap(expanded=False)
        self.mask()
        self.timer.start(self.prefs.follow * 1000)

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
            from tools.artifacts import ArtifactEngine

            info = ArtifactEngine().create(fmt, "Jarvis Note", text, folder="Desktop")
            self.set_artifact(info)
            self.collapse_response()
        except Exception as exc:
            logging.warning("export_failed type=%s", type(exc).__name__)
            self.panel.setProperty("detail", f"Export failed: {exc}")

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
        if self.bus.state == S.DORMANT:
            return
        rect = self.panel.property("hitRect").toRect()
        if rect.isEmpty():
            self.cap.setMask(QRegion())
            passive(self.cap, True)
            return
        from PySide6.QtGui import QPainterPath

        outline = QPainterPath()
        radius = min(27, max(8, rect.height() // 2))
        outline.addRoundedRect(rect, radius, radius)
        self.cap.setMask(QRegion(outline.toFillPolygon().toPolygon()))
        if self.panel.property("interactive"):
            focus_text(self.cap)
        else:
            passive(self.cap, False)

    def own_hwnds(self):
        return {int(self.cap.winId()), int(self.edge.winId()), int(self.orb.winId())}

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
        for win in (self.orb, self.cap, self.edge):
            win.setFlag(Qt.WindowStaysOnTopHint, self.prefs.top)
        passive(self.orb)
        self.orb.setVisible(self.prefs.style in ("Both", "Floating Orb"))
        self.preview(self.prefs)
        if not self.keys.command(self.prefs.command, self.text):
            self.tray.showMessage("Jarvis", "Command shortcut busy.")
        if not self.keys.register(self.prefs.hotkey):
            self.tray.showMessage("JARVIS", "Shortcut busy. Use the tray to activate.")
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
        self.stop.set()
        for worker in self.workers:
            worker.join(0.4)
        self.keys.close()
        self.backend.agent.screen.clear()
        if self.backend.agent.browser:
            self.backend.agent.browser.close()
        self.tray.hide()

    def render(self, phase, detail):
        for item in (self.panel, self.edge.rootObject()):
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
            self.panel.setProperty(
                "observing", value.startswith(("Screen context", "Observe window"))
            )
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
            for item in (self.panel, self.edge.rootObject()):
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
