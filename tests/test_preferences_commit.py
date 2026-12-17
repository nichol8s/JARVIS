from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QComboBox
from ui.preferences import Preferences, settings_dialog
from config.settings import load


def test_apply_stays_open_cancel_restores_applied(tmp_path, monkeypatch):
    monkeypatch.setattr("ui.preferences.FILE", tmp_path / "prefs.json")
    monkeypatch.setattr("sounddevice.query_devices", lambda: [])
    monkeypatch.setattr("win32com.client.Dispatch", lambda *args: (_ for _ in ()).throw(OSError("Audio enumeration isolated")))
    app = QApplication.instance() or QApplication([])
    initial = Preferences()
    committed = []
    errors = []
    def exercise():
        try:
            dialog = app.activeModalWidget()
            from PySide6.QtQuickWidgets import QQuickWidget
            preview = dialog.findChild(QQuickWidget)
            assert preview.quickWindow().color().alpha() == 0
            box = dialog.findChild(QDialogButtonBox)
            apply = box.button(QDialogButtonBox.Apply)
            assert not apply.isEnabled()
            choice = next(c for c in dialog.findChildren(QComboBox) if c.findData("Solar") >= 0)
            choice.setCurrentIndex(choice.findData("Solar"))
            apply.click()
            assert dialog.isVisible()
            assert committed[-1].aurora == "Solar"
            assert not apply.isEnabled()
            choice.setCurrentIndex(choice.findData("Arctic"))
            box.button(QDialogButtonBox.Cancel).click()
        except Exception as exc:
            errors.append(exc)
            app.activeModalWidget().reject()
    QTimer.singleShot(300, exercise)
    result = settings_dialog(initial, load(), commit=committed.append)
    assert not errors, errors
    assert result.aurora == "Solar"
    assert Preferences.read().aurora == "Solar"

