from importlib.util import find_spec


def desktop_checks():
    failures = []

    def check(label, probe):
        try:
            ok = bool(probe())
        except Exception as exc:
            print(label, "WARNING", type(exc).__name__)
            failures.append(label)
            return
        print(label, "PASS" if ok else "WARNING")
        if not ok:
            failures.append(label)

    from tools.local import APPS, SITES, system_info

    check("Approved tools", lambda: APPS and SITES)
    check("System metrics", system_info)
    check("Qt Quick", lambda: find_spec("PySide6.QtQuick"))
    check("Microphone", lambda: __import__("sounddevice").query_devices(kind="input"))
    check("Speaker", lambda: __import__("sounddevice").query_devices(kind="output"))

    def tts():
        from win32com.client import Dispatch

        return Dispatch("SAPI.SpVoice").GetVoices().Count

    def stt():
        from ui.voice import model

        return model()

    def hotkey():
        from ui.hotkey import Hotkeys
        from ui.preferences import Preferences

        keys = Hotkeys(None, None)
        try:
            return keys.register(Preferences.read().hotkey)
        finally:
            keys.close()

    def whisper():
        from providers.speech import Whisper
        from ui.preferences import Preferences

        return Whisper(Preferences.read().quality)

    def browser():
        from tools.browser import executable
        from ui.preferences import Preferences

        return find_spec("playwright.sync_api") and executable(
            Preferences.read().browser or "default"
        )

    check("Whisper", whisper)
    check("Managed browser", browser)
    check("Windows automation", lambda: find_spec("win32gui"))
    check(
        "Document parsers",
        lambda: all(find_spec(k) for k in ("pypdf", "docx", "openpyxl")),
    )
    check("Vosk fallback", stt)
    check("Windows TTS", tts)
    check("Global shortcut (busy if already running)", hotkey)
    return not failures
