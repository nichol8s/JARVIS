import operator
import os
import re
import time
from decimal import Decimal
from pathlib import Path
from tools.registry import Refused
from tools.local import launch

OPS = {
    "+": ("plusButton", operator.add),
    "-": ("minusButton", operator.sub),
    "*": ("multiplyButton", operator.mul),
    "/": ("divideButton", operator.truediv),
}
WORDS = {
    "plus": "+",
    "minus": "-",
    "times": "*",
    "multiplied by": "*",
    "into": "*",
    "divided by": "/",
    "×": "*",
    "÷": "/",
}


def operands(expression):
    expr = expression.lower()
    for word, symbol in WORDS.items():
        expr = expr.replace(word, symbol)
    m = re.fullmatch(
        r"\s*(\d{1,10}(?:\.\d{1,8})?)\s*([+*/-])\s*(\d{1,10}(?:\.\d{1,8})?)\s*", expr
    )
    if not m or (m[2] == "/" and Decimal(m[3]) == 0):
        raise Refused(
            "Use two numbers and a supported operator with a nonzero divisor."
        )
    return m.groups()


def calculator_window(hwnd):
    import win32gui
    import win32process
    import psutil

    if not hwnd or win32gui.GetWindowText(hwnd) != "Calculator":
        return False
    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
    return psutil.Process(pid).name().lower() in {
        "calculatorapp.exe", "applicationframehost.exe", "calculator.exe",
    }


def open_window(path):
    import subprocess
    import win32gui

    if calculator_window(win32gui.GetForegroundWindow()):
        return
    subprocess.Popen([str(path)], shell=False)
    end = time.monotonic() + 5
    while time.monotonic() < end:
        if calculator_window(win32gui.GetForegroundWindow()):
            return
        time.sleep(0.05)
    raise Refused("Calculator launch dispatched, but its foreground window could not be verified.")


def _all_calculator_hwnds():
    import win32gui

    found = []

    def _visit(hwnd, _):
        try:
            if win32gui.IsWindowVisible(hwnd) and calculator_window(hwnd):
                found.append(hwnd)
        except Exception:
            pass

    win32gui.EnumWindows(_visit, None)
    # Prefer the foreground Calculator window if multiple exist.
    fg = win32gui.GetForegroundWindow()
    if fg in found:
        found.remove(fg)
        found.insert(0, fg)
    return found


def _find_calculator_hwnd():
    hwnds = _all_calculator_hwnds()
    return hwnds[0] if hwnds else 0


def _read_calculator_controls(hwnd):
    from pywinauto import Desktop

    try:
        window = Desktop(backend="uia").window(handle=hwnd)
        return {
            c.element_info.automation_id: c
            for c in window.descendants()
            if c.element_info.automation_id
        }
    except Exception:
        return {}


def calculate(expression, stop, cursor=None):
    import pythoncom
    import subprocess
    import win32con
    import win32gui
    from pywinauto import Desktop
    from core.computer_use import StepTrace

    left, op, right = operands(expression)
    digits = lambda number: [
        "decimalSeparatorButton" if c == "." else "num" + c + "Button"
        for c in number
    ]
    base_sequence = [
        "clearButton",
        *digits(left),
        OPS[op][0],
        *digits(right),
        "equalButton",
    ]
    pythoncom.CoInitialize()
    try:
        def _pick_hydrated():
            best_hwnd = 0
            best_controls = {}
            best_seq = base_sequence
            for cand in _all_calculator_hwnds():
                ctrls = _read_calculator_controls(cand)
                if len(ctrls) > len(best_controls):
                    best_hwnd, best_controls = cand, ctrls
                seq = (
                    ["clearEntryButton", *base_sequence[1:]]
                    if "clearButton" not in ctrls and "clearEntryButton" in ctrls
                    else base_sequence
                )
                if all(key in ctrls for key in seq) and "CalculatorResults" in ctrls:
                    return cand, ctrls, seq, True
            return best_hwnd, best_controls, best_seq, False

        hwnd, controls, sequence, ready = _pick_hydrated()
        if not ready:
            # Launch calc.exe explicitly even if a zombie 7-descendant ApplicationFrameHost stub exists!
            calc_exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/calc.exe"
            if calc_exe.is_file():
                subprocess.Popen([str(calc_exe)], shell=False)
            else:
                launch("calculator")
            ready_end = time.monotonic() + 6.0
            while not ready:
                if stop.is_set():
                    raise InterruptedError()
                if stop.wait(0.2):
                    raise InterruptedError()
                hwnd, controls, sequence, ready = _pick_hydrated()
                if time.monotonic() >= ready_end and not ready:
                    if not hwnd:
                        raise Refused("Focus Calculator and try again.")
                    missing = [k for k in sequence if k not in controls]
                    raise Refused(
                        f"Required Calculator buttons are unavailable (missing: {', '.join(missing[:4])}). Switch Calculator to Standard mode and retry."
                    )
        if win32gui.GetForegroundWindow() != hwnd:
            try:
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                win32gui.SetForegroundWindow(hwnd)
                time.sleep(0.15)
            except Exception:
                pass
        if cursor is not None:
            cursor.reset_traces()
        for key in sequence:
            if stop.is_set():
                raise InterruptedError()
            ctrl = controls[key]
            c_start = c_arr = time.monotonic()
            bounds = None
            btn_label = str(ctrl.element_info.name or key)[:20]
            try:
                r = ctrl.element_info.element.CurrentBoundingRectangle
                bounds = (int(r.left), int(r.top), int(r.right), int(r.bottom))
            except Exception:
                bounds = None
            # Move independent AI cursor to the ACTUAL button & await arrival BEFORE clicking!
            if cursor is not None and bounds and bounds[2] > bounds[0] and bounds[3] > bounds[1]:
                cursor.on_status(f"Calculator: {btn_label}")
                c_start, c_arr, _ = cursor.move_and_wait(bounds, btn_label, mode="ACTION", pulse=False, hwnd=hwnd, stop=stop)
            if stop.is_set():
                raise InterruptedError()
            if win32gui.GetForegroundWindow() != hwnd:
                try:
                    win32gui.SetForegroundWindow(hwnd)
                    time.sleep(0.08)
                except Exception:
                    pass
            if win32gui.GetForegroundWindow() != hwnd:
                raise Refused("Calculator lost focus. Calculation stopped.")
            action_ts = time.monotonic()
            ctrl.invoke()
            if cursor is not None:
                cursor.on_pulse("click")
                cursor.traces.append(
                    StepTrace("calc_button", btn_label, bounds, c_start, c_arr, action_ts, time.monotonic(), True, "invoked")
                )
        expected = OPS[op][1](Decimal(left), Decimal(right))
        for _ in range(18):
            if stop.wait(0.12):
                raise InterruptedError()
            try:
                res_name = controls["CalculatorResults"].element_info.name
            except Exception:
                res_ctrl = next(
                    (c for c in Desktop(backend="uia").window(handle=hwnd).descendants() if c.element_info.automation_id == "CalculatorResults"),
                    None,
                )
                if res_ctrl is None:
                    continue
                controls["CalculatorResults"] = res_ctrl
                res_name = res_ctrl.element_info.name
            match = re.search(
                r"(-?[\d,.]+)\s*$", res_name.replace("−", "-")
            )
            if match:
                value = Decimal(match[1].replace(",", ""))
                if abs(expected - value) <= max(abs(expected), Decimal(1)) * Decimal(
                    "1e-14"
                ):
                    return f"Calculator shows {value}."
        raise Refused(
            "Calculator received the expression, but its display didn't verify the result."
        )
    finally:
        pythoncom.CoUninitialize()

def click_control(hwnd, name, stop):
    """Invoke a named Calculator control and verify a relevant UIA state change."""
    import win32gui
    import pythoncom
    from pywinauto import Desktop

    if not calculator_window(hwnd):
        raise Refused("Named button actions currently require a Calculator window.")
    if win32gui.GetForegroundWindow() != hwnd:
        end = time.monotonic() + 0.5
        while time.monotonic() < end and win32gui.GetForegroundWindow() != hwnd:
            if stop.wait(0.05):
                raise InterruptedError()
    if win32gui.GetForegroundWindow() != hwnd:
        raise Refused("Named button actions currently require a focused Calculator window.")
    allowed = {
        "equals", "clear", "clear entry", "open navigation", "open history flyout", "settings",
        "plus", "minus", "multiply by", "divide by", "decimal separator", "backspace", "percent",
        *map(str, range(10)),
    }
    if name.lower() not in allowed:
        raise Refused("Specify a supported Calculator control, such as Equals, Clear or Open Navigation.")
    pythoncom.CoInitialize()
    try:
        root = Desktop(backend="uia").window(handle=hwnd)
        def state():
            return tuple(c.element_info.name for c in root.descendants()
                         if c.is_visible() and (c.element_info.automation_id == "CalculatorResults"
                         or c.element_info.control_type in {"ListItem", "MenuItem", "Heading"}))
        candidates = [c for c in root.descendants() if c.element_info.name.lower() == name.lower()
                      and c.element_info.control_type in {"Button", "MenuItem", "ListItem"} and c.is_visible() and c.is_enabled()]
        if len(candidates) != 1:
            raise Refused("I could not identify one visible, enabled control with that name.")
        before = state()
        if stop.is_set():
            raise InterruptedError()
        if hwnd != win32gui.GetForegroundWindow():
            raise Refused("Calculator lost focus.")
        candidates[0].invoke()
        for _ in range(5):
            if stop.wait(0.08):
                raise InterruptedError()
            if state() != before:
                return f"Invoked {name}. Calculator's display or navigation items changed."
        raise Refused(f"Dispatched {name}. Calculator exposed no verifiable display or navigation change.")
    finally:
        pythoncom.CoUninitialize()
