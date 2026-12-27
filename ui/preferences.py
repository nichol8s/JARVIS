import json
import logging
import sys
import winreg
from dataclasses import asdict, dataclass

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QScrollArea,
    QLineEdit,
    QMessageBox,
)

from config.settings import ROOT
from ui.hotkey import KEYS

FILE = ROOT / "data/settings/desktop.json"
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


@dataclass
class Preferences:
    hotkey: str = "Ctrl+Space"
    listen: bool = True
    mute: bool = False
    wake: bool = False
    microphone: str = ""
    voice: str = ""
    speaker: str = ""
    model: str = ""
    browser: str = ""
    style: str = "Screen Edge"
    strength: int = 84
    follow: int = 3
    top: bool = True
    history: bool = True
    launch: bool = True
    sounds: bool = False
    startup: bool = False

    version: int = 3
    screen_enabled: bool = True
    context_mode: str = "On request"
    screenshots: bool = True
    selected_access: bool = True
    clipboard_access: bool = True
    accessibility: bool = True
    browser_context: bool = True
    retention: int = 120
    engine: str = "Whisper"
    quality: str = "base.en"
    endpoint_frames: int = 9
    rate: int = 0
    volume: int = 90
    tts_provider: str = "Auto"
    openai_voice: str = "cedar"
    elevenlabs_voice: str = ""
    elevenlabs_model: str = "eleven_flash_v2_5"
    tts_speed: float = 1.0
    tts_expressiveness: int = 50
    speak_auto: bool = True
    speak_summaries: bool = True
    barge_in: bool = True
    agent: bool = True
    steps: int = 8
    automation: bool = True
    files: bool = True
    email: bool = True
    observe: bool = True
    autonomy: str = "Balanced"
    accent: str = "#64dce6"
    theme: str = "Aurora Glass"
    aurora: str = "Arctic"
    secondary: str = "#416ef8"
    halo: str = "#9572de"
    intensity: int = 66
    speed: int = 45
    grain: int = 22
    refraction: int = 30
    blur: bool = True
    override_minutes: int = 15
    override_color: str = "#f33b53"
    override_strength: int = 92
    override_sound: bool = False
    aggressive: bool = False
    response_depth: str = "Adaptive"
    overdrive_model: str = ""
    overdrive_context: int = 8192
    prewarm: bool = False
    telemetry: bool = True
    voice_mode: str = "Adaptive"
    profile: str = "Auto"
    fast_model: str = ""
    balanced_model: str = ""
    powerful_model: str = ""
    vision_model: str = ""
    agent_model: str = ""
    keep_alive: str = "Auto"
    context_size: int = 4096
    glow: int = 65
    transparency: int = 10
    position: str = "Bottom center"
    scale: str = "Default"
    motion: str = "Normal"
    reduced: bool = False
    minimal: bool = False
    command: str = "Ctrl+Alt+Space"
    copilot_enabled: bool = True
    copilot_shortcut: str = "Ctrl+Alt+K"
    writing_assist: bool = True
    writing_language: str = "English"
    inline_suggestions: bool = False
    coding_assist: bool = True
    bridge_enabled: bool = True
    memory_enabled: bool = True
    freefall_enabled: bool = True
    freefall_path: str = r"C:\collegeproject\freefall-main"
    default_interaction_mode: str = "Guide"
    screen_capture_scope: str = "Active window"
    highlight_enabled: bool = True
    ai_cursor_enabled: bool = True
    ai_cursor_speed: str = "Normal"
    ai_cursor_label: bool = True
    visual_execution: bool = True
    execution_profile: str = "Visual"
    emergency_stop_shortcut: str = "Ctrl+Alt+Escape"
    confirmation_strictness: str = "Balanced"
    freefall_max_steps: int = 8
    live_conversation: bool = True
    conversation_timeout_s: int = 25
    live_screen_awareness: bool = False
    screen_poll_ms: int = 500
    proactive_assistance: bool = False
    streaming_tts: bool = True

    @classmethod
    def read(cls):
        try:
            stored = json.loads(FILE.read_text("utf-8"))
            defaults = cls()
            prefs = cls(
                **{
                    k: v
                    for k, v in stored.items()
                    if k in vars(defaults) and type(v) is type(getattr(defaults, k))
                }
            )
            if prefs.theme in ("Dark", "Glass"):
                prefs.theme = "Aurora Glass"
            if "aurora" not in stored and prefs.accent != defaults.accent:
                prefs.aurora = "Custom"
            for k in ("secondary", "halo", "override_color"):
                if not valid_color(getattr(prefs, k)):
                    setattr(prefs, k, getattr(defaults, k))
            if "voice_mode" not in stored:
                prefs.voice_mode = "Never" if not prefs.speak_auto else "Adaptive" if prefs.speak_summaries else "Always"
            prefs.version = 3
            if not valid_color(prefs.accent):
                prefs.accent = defaults.accent
            if prefs.hotkey in KEYS:
                return prefs
        except FileNotFoundError:
            pass
        except (ValueError, TypeError, OSError):
            logging.warning("invalid_preferences")
        return cls()

    def save(self):
        FILE.parent.mkdir(exist_ok=True, parents=True)
        temp = FILE.with_suffix(".tmp")
        temp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        temp.replace(FILE)


def startup(enabled):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as key:
        if enabled:
            exe = ROOT / ".venv/Scripts/pythonw.exe"
            cmd = f'"{exe}" "{ROOT / "main.py"}" --desktop'
            winreg.SetValueEx(key, "JarvisDesktop3", 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, "JarvisDesktop3")
            except FileNotFoundError:
                pass


import os
import re

from PySide6.QtCore import QProcess, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

PRESETS = dict(
    Cyan="#64dce6",
    Blue="#699eff",
    Violet="#ae91ff",
    Emerald="#55dfac",
    Crimson="#ff6c86",
    Amber="#ffbc66",
    Ice="#beebff",
    Monochrome="#d3d5da",
)


def valid_color(value):
    return bool(re.fullmatch("#[0-9a-fA-F]{6}", value))


AURORA = {
    "Arctic": ("#64dce6", "#416ef8", "#9572de"),
    "Violet": ("#ae91ff", "#7543d5", "#d0acff"),
    "Nebula": ("#ba90ff", "#6144dd", "#5595ef"),
    "Emerald": ("#55dfac", "#128664", "#32d4da"),
    "Solar": ("#ffc266", "#f87932", "#bd4451"),
    "Crimson": ("#ff6c86", "#a20f36", "#733c83"),
    "Monochrome": ("#d3d5da", "#a9adb3", "#595e66"),
}


def tokens(p, override=False):
    surface = QColor(
        {
            "Aurora Glass": "#0d111a",
            "Smoked Glass": "#0b0d12",
            "Liquid Glass": "#111724",
            "Minimal Acrylic": "#111319",
            "Glass": "#111724",
            "Deep black": "#050507",
            "System": "#1a1d24",
        }.get(p.theme, "#0d111a")
    )
    if p.theme == "System":
        from PySide6.QtGui import QGuiApplication

        surface = QGuiApplication.palette().window().color()
        if surface.lightness() > 135:
            surface = surface.darker(420)
    alpha_delta = {
        "Aurora Glass": 0.02,
        "Smoked Glass": 0.00,
        "Liquid Glass": 0.06,
        "Minimal Acrylic": 0.01,
        "Glass": 0.06,
    }.get(p.theme, 0.0)
    surface.setAlphaF(max(0.86, 1 - p.transparency * 0.004 - alpha_delta))
    if override:
        surface = QColor("#f310080e")
    intensity = {
        "Smoked Glass": 0.16,
        "Minimal Acrylic": 0.05,
        "Liquid Glass": 1.25,
    }.get(p.theme, 1.0)
    return {
        "accent": QColor(p.override_color if override else p.accent),
        "secondary": QColor("#b60629" if override else p.secondary),
        "halo": QColor("#ffded7" if override else p.halo),
        "overdrive": override,
        "aurora": p.intensity / 100 * intensity,
        "grain": p.grain / 100,
        "refraction": p.refraction / 100,
        "speed": (0.25 + p.speed / 60)
        * (2 if override and p.aggressive else 1.35 if override else 1),
        "surface": surface,
        "glow": p.glow / 100,
        "strength": (p.override_strength if override else p.strength) / 100
        if p.style in ("Screen Edge", "Both")
        else 0,
        "motion": 0.0 if p.reduced else {"Low": 0.48, "High": 1.35}.get(p.motion, 1.0),
        "minimal": p.minimal,
    }


def settings_dialog(prefs, settings, preview=lambda p: None, commit=lambda p: None):
    class PreferencesDialog(QDialog):
        def reject(self):
            preview(applied)
            super().reject()

        def closeEvent(self, event):
            collect()
            if asdict(draft) != asdict(applied):
                answer = QMessageBox.question(self, "Preferences", "Save changes before closing?", QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
                if answer == QMessageBox.Cancel:
                    event.ignore()
                    return
                if answer == QMessageBox.Save:
                    if not save_pending():
                        event.ignore()
                        return
            preview(applied)
            event.accept()

    applied = Preferences(**asdict(prefs))
    saved = False
    controls = {}
    update_dirty = lambda: None
    d = PreferencesDialog()
    d.setWindowTitle("Jarvis  /  Preferences")
    d.resize(760, 610)
    layout = QVBoxLayout(d)
    row = QHBoxLayout()
    layout.addLayout(row)
    nav = QListWidget()
    nav.setFixedWidth(168)
    pages = QStackedWidget()
    row.addWidget(nav)
    row.addWidget(pages)
    nav.currentRowChanged.connect(pages.setCurrentIndex)
    draft = Preferences(**asdict(prefs))

    def refresh():
        d.setStyleSheet(
            """
            QWidget {background:#17181e;color:#eceef5;font:10pt 'Segoe UI Variable'}
            QListWidget {background:#111217;border:none;border-radius:12px;padding:8px}
            QListWidget::item {padding:12px;border-radius:7px}
            QListWidget::item:selected {color:ACCENT;background:#292c36}
            QComboBox,QLineEdit,QSpinBox,QPushButton {background:#292b35;padding:7px;border:1px solid #383944;border-radius:7px}
            QPushButton:hover,QComboBox:hover {border-color:ACCENT}
            QPushButton:pressed {background:#414551}
            QSlider::groove:horizontal {background:#333642;height:4px}
            QSlider::handle:horizontal {background:ACCENT;width:14px;margin:-5px 0;border-radius:7px}
            QCheckBox::indicator:checked {background:ACCENT;border-radius:4px}
            QLabel#heading {font:600 17pt 'Segoe UI Variable';padding-bottom:12px}
        """.replace("ACCENT", draft.accent)
        )
        preview(draft)

    def page(name):
        nav.addItem(name)
        w = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(w)
        pages.addWidget(scroll)
        f = QFormLayout(w)
        f.setContentsMargins(25, 18, 20, 12)
        f.setVerticalSpacing(13)
        title = QLabel(name)
        title.setObjectName("heading")
        f.addRow(title)
        return f

    def setval(k, v):
        setattr(draft, k, v)
        update_dirty()
        if k == "accent":
            refresh()
        else:
            preview(draft)

    def choice(k, label, items):
        b = QComboBox()
        b.setMaximumWidth(315)
        if not isinstance(items, dict):
            items = {x: x for x in items}
        for value, name in items.items():
            b.addItem(name, value)
        controls[k] = b
        b.setCurrentIndex(max(0, b.findData(getattr(draft, k))))
        b.currentIndexChanged.connect(lambda i: setval(k, b.itemData(i)))
        form.addRow(label, b)
        return b

    def check(k, label):
        b = QCheckBox(label)
        controls[k] = b
        b.setChecked(getattr(draft, k))
        b.toggled.connect(lambda v: setval(k, v))
        form.addRow(b)

    def number(k, label, lo=0, hi=100):
        b = QSlider(Qt.Horizontal)
        b.setRange(lo, hi)
        controls[k] = b
        b.setValue(getattr(draft, k))
        title = QLabel(label + "   " + str(b.value()))
        b.valueChanged.connect(
            lambda v: (setval(k, v), title.setText(label + "   " + str(v)))
        )
        form.addRow(title, b)

    def button(label, callback):
        b = QPushButton(label)
        b.setAutoDefault(False)
        b.clicked.connect(callback)
        form.addRow(b)
        return b

    form = page("General")
    choice("hotkey", "Activate", list(KEYS))
    choice("command", "Text command", ["Ctrl+Alt+Space", "Ctrl+Shift+J", "Off"])
    choice("copilot_shortcut", "Desktop Copilot", ["Ctrl+Alt+K", "Ctrl+Shift+A", "Off"])
    choice(
        "position",
        "Position",
        ["Bottom center", "Bottom left", "Bottom right", "Top center"],
    )
    number("follow", "Follow-up seconds", 1, 30)
    for k, label in [
        ("top", "Always on top"),
        ("sounds", "Activation tone"),
        ("startup", "Start with Windows"),
    ]:
        check(k, label)

    form = page("Voice")
    microphones = {"": "Windows default"}
    voices = {"": "Windows default"}
    speakers = {"": "Windows default"}
    try:
        import sounddevice as sd

        for i, dev in enumerate(sd.query_devices()):
            if dev["max_input_channels"]:
                microphones[str(i)] = str(i) + "  " + dev["name"]
        from win32com.client import Dispatch

        sapi = Dispatch("SAPI.SpVoice")
        for source, target in [
            (sapi.GetVoices(), voices),
            (sapi.GetAudioOutputs(), speakers),
        ]:
            for item in source:
                target[item.GetDescription()] = item.GetDescription()
    except Exception:
        logging.warning("audio_enumeration_failed")
    choice("microphone", "Microphone", microphones)
    choice(
        "engine",
        "Recognition",
        {"Whisper": "Faster Whisper · English", "Vosk": "Vosk · English"},
    )
    choice("endpoint_frames", "End-of-speech silence", {6: "480 ms (quick)", 9: "720 ms (default)", 12: "960 ms (long pauses)"})
    choice(
        "quality",
        "Quality",
        {
            n: l
            for n, l in [
                ("tiny.en", "Fast"),
                ("base.en", "Balanced"),
                ("small.en", "Accurate"),
            ]
            if (ROOT / "data/models" / n / "model.bin").exists()
        },
    )
    choice("speaker", "Output", speakers)
    choice("voice", "Voice", voices)
    choice(
        "tts_provider",
        "Voice provider",
        ["Auto", "Premium Online", "Offline", "ElevenLabs", "OpenAI", "Windows"],
    )
    from providers.tts import OPENAI_VOICES, provider_status

    choice("openai_voice", "Aurora / OpenAI voice", OPENAI_VOICES)
    el_voice = QLineEdit(draft.elevenlabs_voice)
    el_voice.setPlaceholderText("Default (George) or ElevenLabs voice ID")
    form.addRow("ElevenLabs voice ID", el_voice)
    pstat = provider_status()
    form.addRow(
        "Provider status",
        QLabel(f"Windows: {pstat['Windows']} · OpenAI: {pstat['OpenAI']} · ElevenLabs: {pstat['ElevenLabs']}"),
    )
    number("rate", "Speech rate", -5, 5)
    number("volume", "Volume")
    number("tts_expressiveness", "Expressiveness")
    choice("voice_mode", "Voice response", ["Adaptive", "Always", "Never"])
    check("barge_in", "Interrupt speech on command (barge-in)")
    check("listen", "Listen on activation")
    check("wake", "Listen locally for “Jarvis” while idle")
    check("mute", "Mute speech")
    from threading import Event, Thread
    from PySide6.QtCore import QObject, Signal
    class VoiceEvents(QObject):
        status = Signal(str)
    voice_events = VoiceEvents(d)
    voice_status = QLabel("Voice has not been tested")
    voice_events.status.connect(voice_status.setText)
    form.addRow("Current provider", voice_status)
    voice_stop = Event()
    d.finished.connect(lambda _: voice_stop.set())
    def test_voice():
        from providers.tts import create_tts
        draft.elevenlabs_voice = el_voice.text().strip()
        snapshot = Preferences(**asdict(draft))
        voice_stop.set()
        stop = Event()
        def speak():
            try:
                tts = create_tts(snapshot)
                selected = getattr(tts, "primary", None) or getattr(tts, "fallback", tts)
                voice_events.status.emit(type(selected).__name__)
                tts.speak("Good afternoon. JARVIS is online and ready.", lambda *args: None, stop)
            except Exception as exc:
                voice_events.status.emit("Voice test failed — " + type(exc).__name__)
        nonlocal_voice[0].set()
        nonlocal_voice[0] = stop
        Thread(target=speak, daemon=True).start()
    nonlocal_voice = [voice_stop]
    d.finished.connect(lambda _: nonlocal_voice[0].set())
    button("Test Voice", test_voice)

    form = page("Intelligence")
    form.addRow(QLabel("Local inference   /   Ollama"))
    model = QLineEdit(draft.model)
    model.setPlaceholderText(f"Default ({settings.model})")
    choice("response_depth", "Response depth", ["Adaptive", "Concise", "Balanced", "Detailed"])
    profile_box = choice("profile", "AI profile", ["Auto", "Fast", "Balanced", "Deep", "Powerful", "Maximum", "Offline", "Custom"])
    active_label = QLabel()
    form.addRow("Resolved model", active_label)
    form.addRow("Custom text model", model)

    def update_active():
        from providers.models import choose

        draft.model = model.text().strip()
        active_label.setText(choose(draft, settings.model))

    profile_box.currentIndexChanged.connect(lambda _: update_active())
    model.textChanged.connect(lambda _: update_active())
    update_active()
    agent_model = QLineEdit(draft.agent_model)
    agent_model.setPlaceholderText("Use text model")
    fast_model = QLineEdit(draft.fast_model)
    from config.settings import FAST_MODEL, DEEP_MODEL
    fast_model.setPlaceholderText(FAST_MODEL)
    balanced_model = QLineEdit(draft.balanced_model)
    balanced_model.setPlaceholderText(settings.model)
    powerful_model = QLineEdit(draft.powerful_model)
    powerful_model.setPlaceholderText("Auto from benchmark")
    vision = QLineEdit(draft.vision_model)
    vision.setPlaceholderText("Automatic local vision model")
    form.addRow("Fast model", fast_model)
    form.addRow("Normal / Balanced model", balanced_model)
    deep = QLineEdit(draft.overdrive_model)
    deep.setPlaceholderText(DEEP_MODEL)
    form.addRow("OVERDRIVE local model (next activation)", deep)
    choice("overdrive_context", "OVERDRIVE context (larger uses more RAM)", {n: str(n) for n in (4096,8192,16384,32768)})
    check("prewarm", "Prewarm normal model after OVERDRIVE if RAM allows")
    check("telemetry", "Log performance timings without prompt text")
    form.addRow("Powerful model", powerful_model)
    form.addRow("Agent model", agent_model)
    form.addRow("Vision model", vision)
    choice("keep_alive", "Model keep-alive", {"Auto": "Auto (RAM-aware)", "0s": "Unload immediately (0s)", "2m": "2 minutes", "5m": "5 minutes"})
    choice("context_size", "Context", {2048: "2048", 4096: "4096", 8192: "8192"})
    button("Model status and performance", lambda: run("scripts/model_status.py"))
    button("Benchmark installed models", lambda: run("scripts/benchmark_models.py"))
    form = page("Agents")
    check("agent", "Enable agent tools")
    number("steps", "Step limit", 1, 8)
    form.addRow(QLabel("Freefall screen-agent integration"))
    check("freefall_enabled", "Enable Freefall compatible adapter (local source)")
    freefall_path = QLineEdit(draft.freefall_path)
    freefall_path.setPlaceholderText(r"C:\collegeproject\freefall-main")
    form.addRow("Freefall source path", freefall_path)
    choice("default_interaction_mode", "Default desktop mode", ["Guide", "Preview", "Action"])
    choice("screen_capture_scope", "Screen capture scope", ["Active window", "Monitor"])
    check("highlight_enabled", "Show transparent click-through element highlights")
    check("ai_cursor_enabled", "Show independent animated JARVIS AI cursor")
    check("visual_execution", "Visual Execution (show cursor moving to real controls before acting)")
    choice("execution_profile", "Execution profile", ["Fast", "Visual", "Teaching"])
    choice("ai_cursor_speed", "AI cursor speed", ["Fast", "Normal", "Slow"])
    check("ai_cursor_label", "Show compact JARVIS label on AI cursor")
    choice("confirmation_strictness", "Confirmation behavior", ["Balanced", "Strict"])
    number("freefall_max_steps", "Desktop plan step limit", 1, 8)
    freefall_status_label = QLabel("Checking…")
    form.addRow("Adapter status", freefall_status_label)
    try:
        from providers.freefall import FreefallAdapter

        _ff = FreefallAdapter(draft.freefall_path, draft.freefall_enabled).status()
        freefall_status_label.setText(
            f"{'Available' if _ff.available else 'Unavailable'} "
            f"(v{_ff.version or 'n/a'}, {len(_ff.loaded_modules)} modules)"
        )
    except Exception:
        freefall_status_label.setText("Unavailable")

    form = page("Appearance")
    choice(
        "theme",
        "Material",
        [
            "Aurora Glass",
            "Smoked Glass",
            "Liquid Glass",
            "Minimal Acrylic",
            "Deep black",
            "System",
        ],
    )
    from PySide6.QtQuickWidgets import QQuickWidget
    from PySide6.QtCore import QUrl
    appearance_preview = QQuickWidget()
    appearance_preview.setResizeMode(QQuickWidget.SizeRootObjectToView)
    appearance_preview.setFixedHeight(145)
    appearance_preview.setClearColor(QColor(Qt.transparent))
    appearance_preview.setAttribute(Qt.WA_TranslucentBackground)
    appearance_preview.setStyleSheet("background: transparent")
    appearance_preview.setSource(QUrl.fromLocalFile(str(ROOT / "ui/Capsule.qml")))
    form.addRow(appearance_preview)
    palette = choice("aurora", "Aurora", list(AURORA) + ["Custom"])

    def select_palette():
        if draft.aurora in AURORA:
            draft.accent, draft.secondary, draft.halo = AURORA[draft.aurora]
            refresh()

    palette.currentIndexChanged.connect(select_palette)

    def pick(key):
        c = QColorDialog.getColor(QColor(getattr(draft, key)), d, "Choose color")
        if c.isValid():
            if key != "override_color":
                palette.setCurrentText("Custom")
            setval(key, c.name())

    color_fields = {}
    for key, label in (("accent", "Primary"), ("secondary", "Secondary"), ("halo", "Glow")):
        line = QLineEdit(getattr(draft, key))
        line.setMaximumWidth(150)
        controls[key] = line
        color_fields[key] = line
        swatch = QPushButton("Choose")
        swatch.setMaximumWidth(85)
        swatch.clicked.connect(lambda checked=False, key=key: (pick(key), color_fields[key].setText(getattr(draft, key))))
        def edited(key=key, line=line):
            if valid_color(line.text()):
                palette.setCurrentText("Custom")
                setval(key, line.text())
            else:
                line.setText(getattr(draft, key))
        line.editingFinished.connect(edited)
        row = QHBoxLayout()
        row.addWidget(line)
        row.addWidget(swatch)
        form.addRow(label, row)
    choice("style", "Illumination", ["Screen Edge", "Floating Orb", "Both", "Off"])
    check("minimal", "Minimal orb")
    choice("scale", "Size", ["Compact", "Default", "Large"])
    choice("motion", "Animation", ["Low", "Normal", "High"])
    check("reduced", "Reduce motion")
    form = page("Glass and light")
    number("intensity", "Aurora intensity")
    number("speed", "Aurora speed")
    check("blur", "Windows backdrop blur if supported")
    number("grain", "Grain")
    number("refraction", "Refraction")
    number("glow", "Inner glow")
    number("strength", "Edge light")
    number("transparency", "Transparency")

    form = page("Override")
    choice(
        "override_minutes",
        "Timeout",
        {
            0: "Never",
            5: "5 minutes",
            15: "15 minutes",
            30: "30 minutes",
            -1: "End of task",
        },
    )
    button("Override color", lambda: pick("override_color"))
    number("override_strength", "Edge illumination")
    check("aggressive", "Faster aurora motion")
    check("override_sound", "Activation sound")
    form = page("Screen context")
    check("screen_enabled", "Enable screen context")
    choice("context_mode", "Access", ["On request", "Agent tasks only"])
    check("screenshots", "Capture screenshots on request")
    check("selected_access", "Read selected text")
    check("clipboard_access", "Clipboard commands")
    check("accessibility", "Read accessible window text")
    check("browser_context", "Read browser context")
    number("retention", "Screenshot lifetime (s)", 15, 600)
    form = page("Automation")
    choice("browser", "Browser", ["default", "brave", "chrome", "edge"])
    check("automation", "Managed browser and media controls")
    form.addRow(QLabel("Managed browsing uses a separate browser profile."))
    form = page("Integrations")
    form.addRow(
        QLabel(
            "Managed Chromium browser · YouTube\nWindows accessibility · Classic Outlook (requires profile)"
        )
    )
    form = page("Memory")
    check("history", "Keep conversation in this session")
    check("memory_enabled", "Enable persistent local memory")
    from core.memory import MemoryStore

    mem_store = MemoryStore()
    mem_count = QLabel(f"Saved local memories: {len(mem_store.recall(limit=500))}")
    form.addRow("Storage", mem_count)

    def clear_mem():
        if QMessageBox.question(d, "Memory", "Clear all persistent saved memories?", QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
            mem_store.clear_all()
            mem_count.setText("Saved local memories: 0")

    def export_mem():
        from tools.artifacts import ArtifactEngine

        info = ArtifactEngine().create("md", "Jarvis Memory Export", mem_store.export_markdown(), folder="Desktop")
        QMessageBox.information(d, "Memory Exported", f"Saved to {info['path']}")

    button("Export memories to Desktop", export_mem)
    button("Clear persistent memory", clear_mem)
    form.addRow(QLabel("Task history and persistent memory stay local. Passwords/tokens are excluded."))

    form = page("Writing & Coding")
    check("copilot_enabled", "Enable Global Desktop Copilot (opt-in shortcut)")
    check("writing_assist", "Intelligent writing assistance (spelling, grammar, rewrite)")
    choice("writing_language", "Default writing language", ["English", "Hindi", "Malayalam"])
    check("inline_suggestions", "Experimental inline assistance cues (no global Tab override)")
    check("coding_assist", "Coding Copilot & Terminal Error Intelligence")
    check("bridge_enabled", "Enable authenticated localhost VS Code bridge")
    form.addRow(QLabel("No indiscriminate keylogging. Password/private windows are automatically excluded."))

    form = page("Performance")
    import psutil as _ps

    vm = _ps.virtual_memory()
    form.addRow("System RAM", QLabel(f"{vm.total / 2**30:.1f} GB total · {vm.available / 2**30:.1f} GB available"))
    form.addRow("CPU usage", QLabel(f"{_ps.cpu_percent(0.05):.1f}%"))
    button("Model status and telemetry", lambda: run("scripts/model_status.py"))
    button("Benchmark installed models", lambda: run("scripts/benchmark_models.py"))
    form = page("Permissions")
    choice("autonomy", "Autonomy", ["Low", "Balanced"])
    for k, label in [
        ("launch", "Open approved apps and websites"),
        ("files", "Read approved documents"),
        ("observe", "Allow window context and review monitoring requests"),
        ("email", "Prepare email and access configured inbox"),
    ]:
        check(k, label)
    form.addRow(
        QLabel(
            "Email sending requires review. Calendar, deletion\nand security prompt approval are unavailable."
        )
    )

    def run(script):
        dlg = QDialog(d)
        dlg.setWindowTitle("System status")
        out = QPlainTextEdit()
        out.setReadOnly(True)
        QVBoxLayout(dlg).addWidget(out)
        proc = QProcess(dlg)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.readyReadStandardOutput.connect(
            lambda: out.appendPlainText(
                bytes(proc.readAllStandardOutput()).decode(errors="replace")
            )
        )
        proc.start(sys.executable, ["-u", str(ROOT / script)])
        dlg.resize(510, 390)
        dlg.exec()
        proc.kill()
        proc.waitForFinished(1000)

    form = page("Capabilities")
    cap_rows = [
        ("Computer", "App launch, discovery, Calculator, Notepad, window placement"),
        ("Screen", "On-request window text, selection, capture, vision escalation"),
        ("Files", "Folder navigation, Explorer control, PDF/DOCX/XLSX/PPTX creation"),
        ("Documents", "Local PDF, Word, Excel, CSV, Markdown, code reading"),
        ("Browser", "Managed Chromium/YouTube search, foreground tab closing"),
        ("Voice", "Whisper/Vosk local STT, Windows SAPI, optional ElevenLabs & OpenAI"),
        ("Agents", "Schema-validated structured plans, policy checks, replanning"),
        ("System", "CPU, RAM, disk, battery, network, volume, uptime"),
    ]
    for cat, desc in cap_rows:
        form.addRow(cat, QLabel(desc))

    form = page("Privacy")
    form.addRow(
        QLabel(
            "Speech recognition and model inference run locally.\nWeb searches send your query to the selected website.\nWake mode keeps the microphone active."
        )
    )
    button("Run system checks", lambda: run("scripts/doctor.py"))
    form = page("Advanced")
    button("Open logs", lambda: os.startfile(ROOT / "data/logs"))
    button("Open configuration", lambda: os.startfile(FILE.parent))
    button("Run doctor", lambda: run("scripts/doctor.py"))
    form = page("About")
    form.addRow(QLabel("JARVIS Desktop AI Companion — Local-First Architecture"))
    form.addRow(QLabel("Shortcuts: Ctrl+Space (Voice) · Ctrl+Alt+Space (Text) · Ctrl+Alt+K (Copilot)"))
    form.addRow(QLabel("Privacy: Local Ollama, Whisper/Vosk, SQLite Memory, Loopback Bridge"))
    fields = {"overdrive_model": deep, "model": model, "fast_model": fast_model, "balanced_model": balanced_model,
              "powerful_model": powerful_model, "agent_model": agent_model,
              "vision_model": vision, "elevenlabs_voice": el_voice,
              "freefall_path": freefall_path}
    controls.update(fields)
    buttons = QDialogButtonBox(QDialogButtonBox.Apply | QDialogButtonBox.Cancel | QDialogButtonBox.RestoreDefaults)
    apply_button = buttons.button(QDialogButtonBox.Apply)

    def collect():
        draft.speak_auto = draft.voice_mode != "Never"
        draft.speak_summaries = draft.voice_mode == "Adaptive"
        for key, widget in fields.items():
            setattr(draft, key, widget.text().strip())

    def dirty():
        collect()
        for key, field in color_fields.items():
            if not field.hasFocus():
                field.setText(getattr(draft, key))
        root = appearance_preview.rootObject()
        if root:
            for key, value in tokens(draft).items():
                if root.property(key) is not None:
                    root.setProperty(key, value)
            root.setProperty("scaleFactor", {"Compact": 0.85, "Default": 1.0, "Large": 1.2}.get(draft.scale, 1.0))
            root.setProperty("phase", "listening")
            root.setProperty("detail", "")
        apply_button.setEnabled(asdict(draft) != asdict(applied))

    def save_pending():
        nonlocal applied, saved
        collect()
        if draft.startup != applied.startup:
            try:
                startup(draft.startup)
            except OSError:
                QMessageBox.warning(d, "Preferences", "Startup setting could not be changed.")
                return
        try:
            draft.save()
        except OSError as exc:
            QMessageBox.warning(d, "Preferences", str(exc))
            return
        applied = Preferences(**asdict(draft))
        saved = True
        commit(applied)
        preview(applied)
        dirty()
        return True

    def reset_defaults():
        defaults = Preferences()
        for key, value in asdict(defaults).items():
            setattr(draft, key, value)
        for key, widget in controls.items():
            value = getattr(defaults, key)
            widget.blockSignals(True)
            if isinstance(widget, QComboBox):
                widget.setCurrentIndex(max(0, widget.findData(value)))
            elif isinstance(widget, QCheckBox):
                widget.setChecked(value)
            elif isinstance(widget, QLineEdit):
                widget.setText(str(value))
            else:
                widget.setValue(value)
            widget.blockSignals(False)
        refresh()
        dirty()

    update_dirty = dirty
    apply_button.clicked.connect(save_pending)
    buttons.button(QDialogButtonBox.RestoreDefaults).clicked.connect(reset_defaults)
    buttons.rejected.connect(d.reject)
    layout.addWidget(buttons)
    from PySide6.QtCore import QTimer
    poll = QTimer(d)
    poll.timeout.connect(dirty)
    poll.start(100)
    nav.setCurrentRow(0)
    refresh()
    dirty()
    d.exec()
    preview(applied)
    return applied if saved else None
