import operator
import re
import time
from decimal import Decimal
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


def calculate(expression, stop):
    import pythoncom
    from pywinauto import Desktop

    left, op, right = operands(expression)
    pythoncom.CoInitialize()
    try:
        launch("calculator")
        end = time.monotonic() + 12
        while time.monotonic() < end:
            if stop.wait(0.18):
                raise InterruptedError()
            wins = Desktop(backend="uia").windows(
                title_re="^Calculator$", visible_only=True
            )
            if len(wins) == 1:
                import psutil

                if psutil.Process(wins[0].process_id()).name().lower() not in (
                    "calculatorapp.exe",
                    "applicationframehost.exe",
                    "calculator.exe",
                ):
                    continue
                controls = {
                    c.element_info.automation_id: c for c in wins[0].descendants()
                }
                if "CalculatorResults" in controls and "equalButton" in controls:
                    break
        else:
            raise Refused("Couldn't identify a unique standard Calculator window.")
        digits = lambda number: [
            "decimalSeparatorButton" if c == "." else "num" + c + "Button"
            for c in number
        ]
        sequence = [
            "clearButton",
            *digits(left),
            OPS[op][0],
            *digits(right),
            "equalButton",
        ]
        if any(key not in controls for key in sequence):
            raise Refused("Required Calculator buttons are unavailable.")
        for key in sequence:
            if stop.is_set():
                raise InterruptedError()
            controls[key].invoke()
        expected = OPS[op][1](Decimal(left), Decimal(right))
        for _ in range(15):
            if stop.wait(0.12):
                raise InterruptedError()
            match = re.search(
                r"(-?[\d,.]+)\s*$", controls["CalculatorResults"].element_info.name.replace("−", "-")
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
