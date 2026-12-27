"""Transparent click-through visual guidance overlay for Guide and Preview modes.

Never intercepts mouse clicks or keyboard focus. Highlights only verified
accessibility/element bounds and clears automatically on timeout or cancellation.
"""

from __future__ import annotations

import sys
from PySide6.QtCore import QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget


class HighlightOverlay(QWidget):
    """Subtle non-activating, click-through screen highlight ring + concise label."""

    def __init__(self, accent: str = "#64dce6"):
        super().__init__()
        self._accent = QColor(accent)
        self._label = ""
        self._target_rect = QRect()
        self._mode = "GUIDE"
        self.setWindowTitle("JARVIS Guidance")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setWindowFlags(
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowTransparentForInput
            | Qt.WindowDoesNotAcceptFocus
        )
        self._tracking = QTimer(self, interval=120)
        self._tracking.timeout.connect(self._check_position)
        self._window = None
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self.clear)

    def _apply_win32_click_through(self) -> None:
        if sys.platform != "win32":
            return
        try:
            import win32con
            import win32gui

            hwnd = int(self.winId())
            style = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
            desired = (
                style
                | win32con.WS_EX_LAYERED
                | win32con.WS_EX_TRANSPARENT
                | win32con.WS_EX_NOACTIVATE
                | win32con.WS_EX_TOOLWINDOW
            )
            if style != desired:
                win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, desired)
        except Exception:
            pass

    def show_target(
        self,
        bounds: tuple[int, int, int, int],
        label: str = "",
        *,
        mode: str = "GUIDE",
        accent: str | None = None,
        timeout_ms: int = 8000,
    ) -> bool:
        """Show highlight at physical screen bounds (left, top, right, bottom)."""
        left, top, right, bottom = (int(v) for v in bounds)
        if right <= left or bottom <= top:
            return False
        if accent:
            self._accent = QColor(accent)
        self._mode = mode.upper()
        self._label = label.strip()[:90]

        import win32api
        point = ((left + right) // 2, (top + bottom) // 2)
        native = win32api.GetMonitorInfo(win32api.MonitorFromPoint(point, 2))
        screen = next((s for s in QApplication.screens() if s.name() == native["Device"]), None)
        if screen is None:
            return False
        dpr = screen.devicePixelRatio() or 1.0
        ll = screen.geometry().x() + round((left - native["Monitor"][0]) / dpr)
        lt = screen.geometry().y() + round((top - native["Monitor"][1]) / dpr)
        lw = max(8, int(round((right - left) / dpr)))
        lh = max(8, int(round((bottom - top) / dpr)))

        pad = 22
        pill_extra_h = 36 if self._label else 0
        pill_w = 0
        if self._label:
            fm = QFontMetrics(QFont("Segoe UI Variable", 9, QFont.DemiBold))
            pill_w = fm.horizontalAdvance(f"{self._mode}  ·  {self._label}") + 32
        # Position pill above target if room, else below target so it doesn't obscure it.
        area = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        place_above = (lt - pill_extra_h - 6) >= area.top()
        desired_w = max(lw + pad * 2, pill_w + 16)
        win_x = max(area.left(), min(ll - pad, area.right() - desired_w))
        win_y = max(area.top(), lt - pad - (pill_extra_h if place_above else 0))
        win_w = min(area.right() - win_x, desired_w)
        win_h = min(area.bottom() - win_y, lh + pad * 2 + pill_extra_h)

        self._target_rect = QRect(ll - win_x, lt - win_y, lw, lh)
        self._place_above = place_above
        self.setGeometry(win_x, win_y, win_w, win_h)
        self.show()
        self._apply_win32_click_through()
        self.raise_()
        self.update()
        self._timer.start(max(500, int(timeout_ms)))
        return True

    def track_window(self, hwnd):
        import win32gui
        if hwnd and win32gui.IsWindow(hwnd):
            self._window = (hwnd, win32gui.GetWindowRect(hwnd))
            self._tracking.start()

    def _check_position(self):
        import win32gui
        if self._window:
            hwnd, rect = self._window
            if not win32gui.IsWindow(hwnd) or win32gui.IsIconic(hwnd) or win32gui.GetWindowRect(hwnd) != rect or win32gui.GetForegroundWindow() != hwnd:
                self.clear()

    def clear(self) -> None:
        self._tracking.stop()
        self._window = None
        self._timer.stop()
        self._target_rect = QRect()
        self._label = ""
        self.hide()

    def paintEvent(self, event) -> None:
        if self._target_rect.isEmpty():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(self._target_rect)

        # Soft outer glow ring
        glow = QColor(self._accent)
        glow.setAlpha(68)
        p.setPen(QPen(glow, 6.0))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(r.adjusted(-2, -2, 2, 2), 9, 9)

        # Subtle tinted fill + crisp border
        fill = QColor(self._accent)
        fill.setAlpha(24)
        border = QColor(self._accent)
        border.setAlpha(235)
        p.setPen(QPen(border, 2.2))
        p.setBrush(fill)
        p.drawRoundedRect(r, 8, 8)

        # Concise floating guidance pill outside the element bounds
        if self._label:
            font = QFont("Segoe UI Variable", 9, QFont.DemiBold)
            p.setFont(font)
            fm = QFontMetrics(font)
            text = f"{self._mode}  ·  {self._label}"
            tw = fm.horizontalAdvance(text) + 18
            th = 24
            px = max(4.0, min(self.width() - tw - 4.0, r.center().x() - tw / 2))
            py = (r.top() - th - 8) if getattr(self, "_place_above", True) else (r.bottom() + 8)
            py = max(2.0, min(self.height() - th - 2.0, py))
            pill_rect = QRectF(px, py, tw, th)
            path = QPainterPath()
            path.addRoundedRect(pill_rect, 12, 12)
            bg = QColor("#121722")
            bg.setAlpha(230)
            p.fillPath(path, bg)
            p.setPen(QPen(border, 1.0))
            p.drawPath(path)
            p.setPen(QColor("#f4f7fc"))
            p.drawText(pill_rect, Qt.AlignCenter, text)
