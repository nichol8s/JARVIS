"""Independent luminous JARVIS virtual agent cursor overlay for Windows.

Transparent, non-activating, click-through PySide6 overlay that visually shows
verified agent target positions without moving or fighting the user's normal
Windows hardware pointer.
"""

from __future__ import annotations

import math
import sys
import time
from collections import deque

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import QApplication, QWidget

SPEED_MS = {"Fast": 0, "Visual": 260, "Normal": 320, "Slow": 520, "Teaching": 520}


def map_physical_to_logical(px: float, py: float) -> tuple[float, float, float]:
    """Map physical desktop coordinates (incl. negative multi-monitor coords) to Qt logical coords."""
    if sys.platform == "win32":
        try:
            import win32api

            info = win32api.GetMonitorInfo(win32api.MonitorFromPoint((int(px), int(py)), 2))
            screen = next((s for s in QApplication.screens() if s.name() == info["Device"]), None)
            if screen is not None:
                dpr = float(screen.devicePixelRatio() or 1.0)
                gx = screen.geometry().x() + (px - info["Monitor"][0]) / dpr
                gy = screen.geometry().y() + (py - info["Monitor"][1]) / dpr
                return gx, gy, dpr
        except Exception:
            pass
    screen = QApplication.primaryScreen()
    dpr = float((screen.devicePixelRatio() if screen else 1.0) or 1.0)
    return px / dpr, py / dpr, dpr


def ease_in_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 4 * t * t * t if t < 0.5 else 1 - math.pow(-2 * t + 2, 3) / 2


class AICursorOverlay(QWidget):
    """Lightweight floating cyan/ice-blue AI cursor with smooth easing, trail, pulse, and scan."""

    WIN_W = 190
    WIN_H = 110
    TIP_X = 28
    TIP_Y = 26

    def __init__(self, accent: str = "#64dce6", show_label: bool = True, speed: str = "Normal"):
        super().__init__()
        self._accent = QColor(accent)
        self._show_label = bool(show_label)
        self._speed = speed if speed in SPEED_MS else "Normal"
        self._label = "JARVIS"
        self._enabled = True

        self._cur_x = 0.0
        self._cur_y = 0.0
        self._start_x = 0.0
        self._start_y = 0.0
        self._end_x = 0.0
        self._end_y = 0.0
        self._anim_start = 0.0
        self._anim_dur_s = 0.26
        self._animating = False
        self._pulse_start = 0.0
        self._pulsing = False
        self._scanning = False
        self._action_kind = "guide"
        self._arrival_event = None
        self._cancel_event = None
        self._arrival_ts = 0.0
        self._scan_phase = 0.0
        self._opacity = 0.0
        self._target_opacity = 0.0
        self._has_pos = False
        self._tracked_hwnd = 0
        self._tracked_rect = None
        self._trail: deque[tuple[float, float, float]] = deque(maxlen=10)

        self.setWindowTitle("JARVIS AI Cursor")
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
        self.resize(self.WIN_W, self.WIN_H)

        self._frame_timer = QTimer(self, interval=16)
        self._frame_timer.timeout.connect(self._tick)
        self._fade_timer = QTimer(self, singleShot=True)
        self._fade_timer.timeout.connect(self.fade_out)

    @property
    def current_position(self) -> tuple[float, float]:
        return (self._cur_x, self._cur_y)

    def configure(self, *, enabled: bool = True, accent: str | None = None, show_label: bool = True, speed: str = "Normal") -> None:
        self._enabled = bool(enabled)
        if accent:
            self._accent = QColor(accent)
        self._show_label = bool(show_label)
        self._speed = speed if speed in SPEED_MS else "Normal"
        if not self._enabled:
            self.cancel()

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

    def _move_window(self) -> None:
        self.move(int(round(self._cur_x - self.TIP_X)), int(round(self._cur_y - self.TIP_Y)))

    def _start_loop(self) -> None:
        if not self._frame_timer.isActive():
            self._frame_timer.start()

    def _check_tracked_window(self) -> bool:
        if not self._tracked_hwnd or sys.platform != "win32":
            return True
        try:
            import win32gui

            if not win32gui.IsWindow(self._tracked_hwnd) or win32gui.IsIconic(self._tracked_hwnd):
                return False
            if self._tracked_rect and win32gui.GetWindowRect(self._tracked_hwnd) != self._tracked_rect:
                return False
            fg = win32gui.GetForegroundWindow()
            if fg and fg != self._tracked_hwnd and fg != int(self.winId()):
                return False
        except Exception:
            return False
        return True

    def demonstrate(
        self,
        bounds: tuple[int, int, int, int],
        label: str = "",
        *,
        mode: str = "GUIDE",
        pulse: bool = False,
        hwnd: int = 0,
        timeout_ms: int = 5000,
        duration_ms: int | None = None,
        action_kind: str = "",
        arrival_event=None,
        cancel_event=None,
    ) -> bool:
        """Smoothly glide the AI cursor to the verified center of `bounds`.

        When `arrival_event` is supplied, it is set on the EXACT frame the cursor
        finishes traveling to the target bounds so execution stays strictly ordered:
        cursor move -> arrival -> actual action -> pulse -> verify.
        """
        if not self._enabled:
            if arrival_event is not None:
                arrival_event.set()
            return False
        left, top, right, bottom = (int(v) for v in bounds)
        if right <= left or bottom <= top:
            if cancel_event is not None:
                cancel_event.set()
            return False
        cx, cy = (left + right) / 2.0, (top + bottom) / 2.0
        lx, ly, _ = map_physical_to_logical(cx, cy)

        # Cancel any prior pending arrival waiter cleanly before starting a new leg.
        self._arrival_event = arrival_event
        self._cancel_event = cancel_event
        self._action_kind = (action_kind or mode).lower()
        self._label = (label or "JARVIS").strip()[:28] if self._show_label else ""
        if not self._has_pos:
            self._cur_x = lx - 48.0
            self._cur_y = ly + 28.0
            self._has_pos = True

        self._start_x, self._start_y = self._cur_x, self._cur_y
        self._end_x, self._end_y = lx, ly
        dur_ms = SPEED_MS.get(self._speed, 260) if duration_ms is None else max(0, int(duration_ms))
        self._anim_start = time.monotonic()
        self._anim_dur_s = dur_ms / 1000.0
        self._scanning = mode.upper() == "GUIDE"
        self._pulsing = bool(pulse)
        self._pulse_start = time.monotonic() + self._anim_dur_s
        self._target_opacity = 1.0
        self._opacity = max(self._opacity, 0.35)

        self._tracked_hwnd = int(hwnd or 0)
        self._tracked_rect = None
        if self._tracked_hwnd and sys.platform == "win32":
            try:
                import win32gui

                if win32gui.IsWindow(self._tracked_hwnd):
                    self._tracked_rect = win32gui.GetWindowRect(self._tracked_hwnd)
            except Exception:
                self._tracked_hwnd = 0

        if dur_ms <= 0:
            self._cur_x, self._cur_y = lx, ly
            self._animating = False
            self._arrival_ts = time.monotonic()
            self._move_window()
            self.show()
            self._apply_win32_click_through()
            self.raise_()
            if self._arrival_event is not None:
                ev, self._arrival_event = self._arrival_event, None
                ev.set()
            self._start_loop()
            self._fade_timer.start(max(600, int(timeout_ms)))
            self.update()
            return True

        self._animating = True
        self._move_window()
        self.show()
        self._apply_win32_click_through()
        self.raise_()
        self._start_loop()
        self._fade_timer.start(max(600, int(timeout_ms)))
        self.update()
        return True

    def pulse_now(self, kind: str = "click") -> None:
        """Trigger a luminous action pulse at the current arrived position after execution."""
        if not self._enabled or not self._has_pos:
            return
        self._action_kind = kind.lower()
        self._pulsing = True
        self._pulse_start = time.monotonic()
        self._start_loop()
        self.update()

    def move_to_point(self, px: float, py: float, label: str = "", *, pulse: bool = False, hwnd: int = 0) -> bool:
        return self.demonstrate((int(px - 2), int(py - 2), int(px + 2), int(py + 2)), label, mode="ACTION", pulse=pulse, hwnd=hwnd)

    def fade_out(self) -> None:
        self._target_opacity = 0.0
        self._scanning = False
        self._start_loop()

    def cancel(self) -> None:
        self._fade_timer.stop()
        self._frame_timer.stop()
        self._animating = False
        self._pulsing = False
        self._scanning = False
        if self._cancel_event is not None:
            cev, self._cancel_event = self._cancel_event, None
            cev.set()
        if self._arrival_event is not None:
            self._arrival_event = None
        self._tracked_hwnd = 0
        self._tracked_rect = None
        self._trail.clear()
        self._opacity = 0.0
        self._target_opacity = 0.0
        self.hide()

    def _tick(self) -> None:
        now = time.monotonic()
        if not self._check_tracked_window():
            self.cancel()
            return

        if self._animating:
            raw_t = (now - self._anim_start) / max(0.05, self._anim_dur_s)
            e = ease_in_out_cubic(raw_t)
            self._cur_x = self._start_x + (self._end_x - self._start_x) * e
            self._cur_y = self._start_y + (self._end_y - self._start_y) * e
            self._trail.append((self._cur_x, self._cur_y, now))
            self._move_window()
            if raw_t >= 1.0:
                self._cur_x, self._cur_y = self._end_x, self._end_y
                self._animating = False
                self._arrival_ts = now
                self._move_window()
                if self._arrival_event is not None:
                    ev, self._arrival_event = self._arrival_event, None
                    self._cancel_event = None
                    ev.set()

        # Smooth opacity transitions
        if self._opacity < self._target_opacity:
            self._opacity = min(self._target_opacity, self._opacity + 0.14)
        elif self._opacity > self._target_opacity:
            self._opacity = max(self._target_opacity, self._opacity - 0.10)
            if self._opacity <= 0.01:
                self.cancel()
                return

        if self._scanning:
            self._scan_phase = (self._scan_phase + 0.14) % (math.pi * 2)

        pulse_active = self._pulsing and (now - self._pulse_start) < 0.75
        if not pulse_active:
            self._pulsing = False

        # Prune old trail points
        while self._trail and (now - self._trail[0][2]) > 0.28:
            self._trail.popleft()

        self.update()
        if not self._animating and not self._pulsing and not self._scanning and not self._trail and abs(self._opacity - self._target_opacity) < 0.01:
            self._frame_timer.stop()

    def paintEvent(self, event) -> None:
        if self._opacity <= 0.01:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setOpacity(self._opacity)
        now = time.monotonic()
        tx, ty = float(self.TIP_X), float(self.TIP_Y)

        # Controlled fading trail dots
        for px, py, ts in self._trail:
            age = (now - ts) / 0.28
            alpha = max(0.0, 1.0 - age) * 0.42
            dx = tx + (px - self._cur_x)
            dy = ty + (py - self._cur_y)
            c = QColor(self._accent)
            c.setAlphaF(alpha)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            r = 4.2 * (1.0 - age * 0.5)
            p.drawEllipse(QPointF(dx, dy), r, r)

        # Subtle glowing orb / halo behind pointer tip
        grad = QRadialGradient(tx, ty, 18.0)
        g0 = QColor(self._accent)
        g0.setAlpha(155)
        g1 = QColor(self._accent)
        g1.setAlpha(0)
        grad.setColorAt(0.0, g0)
        grad.setColorAt(1.0, g1)
        p.setPen(Qt.NoPen)
        p.setBrush(grad)
        p.drawEllipse(QPointF(tx, ty), 18.0, 18.0)

        # Scanning arc in GUIDE mode
        if self._scanning:
            scan_pen = QPen(QColor(self._accent), 1.8)
            scan_pen.setCapStyle(Qt.RoundCap)
            p.setPen(scan_pen)
            p.setBrush(Qt.NoBrush)
            start_deg = int(math.degrees(self._scan_phase) * 16)
            p.drawArc(QRectF(tx - 15, ty - 15, 30, 30), start_deg, 110 * 16)

        # Click pulse ring on verified ACTION
        if self._pulsing and now >= self._pulse_start:
            frac = min(1.0, (now - self._pulse_start) / 0.65)
            rad = 6.0 + frac * 22.0
            pc = QColor(self._accent)
            pc.setAlphaF((1.0 - frac) * 0.85)
            p.setPen(QPen(pc, 2.2))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(tx, ty), rad, rad)

        # Sleek futuristic cyan/ice-blue pointer arrow
        arrow = QPolygonF([
            QPointF(tx, ty),
            QPointF(tx + 4, ty + 18),
            QPointF(tx + 8.5, ty + 12),
            QPointF(tx + 15.5, ty + 10.5),
        ])
        fill = QColor("#e8fbff")
        p.setBrush(fill)
        p.setPen(QPen(self._accent, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolygon(arrow)

        # Optional compact JARVIS label pill
        if self._show_label and self._label:
            font = QFont("Segoe UI Variable", 8, QFont.DemiBold)
            p.setFont(font)
            fm = QFontMetrics(font)
            text = self._label if self._label == "JARVIS" else f"JARVIS · {self._label}"
            tw = min(int(self.WIN_W - tx - 20), fm.horizontalAdvance(text) + 16)
            th = 21
            pill = QRectF(tx + 16, ty + 16, tw, th)
            path = QPainterPath()
            path.addRoundedRect(pill, 10, 10)
            bg = QColor("#0d121c")
            bg.setAlpha(232)
            p.fillPath(path, bg)
            bc = QColor(self._accent)
            bc.setAlpha(200)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(bc, 1.1))
            p.drawPath(path)
            p.setPen(QColor("#f4f9ff"))
            p.drawText(pill, Qt.AlignCenter, fm.elidedText(text, Qt.ElideRight, int(tw - 10)))
