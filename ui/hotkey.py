import ctypes
from ctypes.wintypes import MSG
from PySide6.QtCore import QAbstractNativeEventFilter, QTimer

user = ctypes.windll.user32
KEYS = {
    "Ctrl+Space": (2, 32),
    "Alt+Space": (1, 32),
    "Ctrl+Alt+J": (3, 74),
    "Ctrl+Shift+Space": (6, 32),
}


class Hotkeys(QAbstractNativeEventFilter):
    def __init__(self, toggle, dismiss):
        super().__init__()
        self.handlers = {81: toggle, 82: dismiss}

    def register(self, name):
        user.UnregisterHotKey(None, 81)
        mods, key = KEYS[name]
        return bool(user.RegisterHotKey(None, 81, 0x4000 | mods, key))

    def escape(self, active):
        user.UnregisterHotKey(None, 82)
        if active:
            user.RegisterHotKey(None, 82, 0x4000, 27)

    def command(self, name, callback):
        user.UnregisterHotKey(None, 83)
        self.handlers[83] = callback
        return name == "Off" or bool(
            user.RegisterHotKey(
                None,
                83,
                0x4000 | (3 if name == "Ctrl+Alt+Space" else 6),
                32 if name == "Ctrl+Alt+Space" else 74,
            )
        )

    def copilot(self, name, callback):
        user.UnregisterHotKey(None, 84)
        self.handlers[84] = callback
        if name == "Off":
            return True
        mods, vk = (6, 65) if name == "Ctrl+Shift+A" else (3, 75)  # Ctrl+Alt+K default
        return bool(user.RegisterHotKey(None, 84, 0x4000 | mods, vk))

    def close(self):
        user.UnregisterHotKey(None, 84)
        user.UnregisterHotKey(None, 83)
        self.escape(False)
        user.UnregisterHotKey(None, 81)

    def nativeEventFilter(self, event_type, message):
        msg = MSG.from_address(int(message))
        if msg.message == 0x312 and msg.wParam in self.handlers:
            QTimer.singleShot(0, self.handlers[msg.wParam])
            return True, 0
        return False, 0
