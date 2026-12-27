"""Unified screen-aware desktop agent with strict GUIDE, PREVIEW, and ACTION modes.

Lifecycle: Observe -> Understand -> Plan -> Validate -> Authorize -> Execute -> Verify.
Uses JARVIS native tools first, Freefall's compatible Python safety/change-gate/
input modules when desktop control is genuinely needed, and local Ollama vision
(`qwen3.5:9b`) only when accessibility data is insufficient.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from threading import Event
from typing import Any, Callable

from core.metrics import elapsed, mark
from providers.freefall import ActionVerdict, ExecutionResult, FreefallAdapter
from tools.registry import Refused

LOG = logging.getLogger(__name__)


class InteractionMode(StrEnum):
    GUIDE = "GUIDE"
    PREVIEW = "PREVIEW"
    ACTION = "ACTION"


@dataclass(frozen=True)
class ProposedStep:
    raw: str
    verb: str
    description: str
    verdict: ActionVerdict
    target_bounds: tuple[int, int, int, int] | None = None
    target_label: str = ""


@dataclass
class PendingPlan:
    goal: str
    mode: InteractionMode
    hwnd: int
    window_title: str
    app_name: str
    steps: list[ProposedStep] = field(default_factory=list)
    commands: list[Any] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    explanation: str = ""
    native_steps: list[dict] = field(default_factory=list)
    model_proposed: bool = False
    ticket: str = field(default_factory=lambda: uuid.uuid4().hex[:8])


@dataclass(frozen=True)
class GuideResult:
    text: str
    highlight_bounds: tuple[int, int, int, int] | None = None
    highlight_label: str = ""
    app_name: str = ""
    window_title: str = ""


@dataclass
class TaskContext:
    last_app_name: str = ""
    last_app_hwnd: int = 0
    previous_app_name: str = ""
    last_action: str = ""
    last_objective: str = ""
    last_verified_result: str = ""
    last_verified_source: str = ""
    last_selected_file: str = ""
    last_error: str = ""
    completed_actions: list[str] = field(default_factory=list)
    updated_at: float = 0.0


CONTROL_SYNONYMS = {
    "equal": "Equals",
    "equals": "Equals",
    "equals sign": "Equals",
    "equal sign": "Equals",
    "equals button": "Equals",
    "equal button": "Equals",
    "clear": "Clear",
    "clear button": "Clear",
    "address bar": "Address and search bar",
    "url bar": "Address and search bar",
    "search bar": "Address and search bar",
}
CALC_CONTROL_NAMES = frozenset({"equals", "equal", "equals sign", "equal sign", "clear", "clear entry", "plus", "minus", "multiply by", "divide by"})


def parse_mode_command(text: str) -> InteractionMode | None:
    low = re.sub(r"^(?:jarvis[ ,]+|please )+", "", text.strip(), flags=re.I).lower().rstrip(".?!")
    m = re.fullmatch(r"(?:switch|set|change)(?: mode)? to (guide|preview|action)(?: mode)?|(guide|preview|action) mode", low)
    if not m:
        return None
    name = (m[1] or m[2]).upper()
    return InteractionMode(name)


def classify_desktop_intent(text: str) -> tuple[str, str] | None:
    """Return ('guide'|'preview'|'action_confirm'|'action_cancel', query) or None."""
    clean = " ".join(text.strip().rstrip(".?!").split())
    low = clean.lower()
    if re.fullmatch(r"(?:(?:can|could) you )?help me (?:find (?:this|the) .+|use (?:this|the) (?:app|application|window))", low):
        return ("guide", clean)
    ticket = re.fullmatch(r"confirm plan ([0-9a-f]{8})", low)
    if ticket:
        return ("action_confirm", ticket[1])
    if low in ("execute plan", "run plan", "confirm plan", "approve plan", "go ahead with the plan"):
        return ("action_confirm", "")
    if low in ("cancel plan", "discard plan", "abort plan", "clear plan"):
        return ("action_cancel", "")
    if re.search(
        r"(?i)^(?:jarvis[ ,]+)?(?:please |can you |could you )?(?:show me (?:where (?:to click|is|(?:the )?.+? (?:is|are))|(?:the )?.+?(?: button| sign| bar| menu| icon| field| tab))|where is (?:the )?.+?(?:button|sign|menu|field|tab|icon|option|setting|bar)\b|guide me|highlight (?:the )?|point (?:to|at) (?:the )?|how do i .+?(?:on this screen|in this app|here)|teach me how to use (?:this|the) (?:app|software|window|interface|screen))",
        clean,
    ):
        return ("guide", clean)
    if re.search(
        r"(?i)^(?:jarvis[ ,]+)?(?:please )?(?:preview|plan how to|show (?:me )?(?:the )?plan (?:for|to))\b",
        clean,
    ):
        return ("preview", clean)
    return None


def _extract_target_query(text: str) -> str:
    """Extract the UI element name from a Guide request."""
    clean = re.sub(r"^(?:jarvis[ ,]+|please |can you |could you )+", "", text.strip(), flags=re.I).rstrip(".?!")
    patterns = (
        r"show me where (?:the )?(.+?) (?:button|sign|menu|icon|tab|field|option|link|bar) is$",
        r"show me (?:the )?(.+?) (?:button|sign|menu|icon|tab|field|option|link|bar)$",
        r"(?:show me where to click (?:for|on|to)?\s*|where is (?:the )?)(.+?)(?: button| sign| menu| icon| tab| field| option| link| bar)?$",
        r"(?:highlight|point (?:to|at)) (?:the )?(.+?)(?: button| sign| menu| icon| tab| field| option| link| bar)?$",
        r"what does (?:the )?(.+?) (?:button|icon|menu|option) do$",
    )
    for pat in patterns:
        m = re.search(pat, clean, re.I)
        if m:
            candidate = m[1].strip(" \"'?.!")
            if 1 <= len(candidate) <= 60:
                return CONTROL_SYNONYMS.get(candidate.lower(), candidate)
    low = clean.lower()
    if "address bar" in low or "url bar" in low:
        return "Address and search bar"
    if "equal" in low:
        return "Equals"
    return ""


class DesktopAgent:
    """Coordinates screen observation, Freefall safety/execution, and HighlightOverlay."""

    def __init__(self, adapter: FreefallAdapter | None = None, *, default_mode: str = "GUIDE"):
        self.adapter = adapter or FreefallAdapter()
        try:
            self.mode = InteractionMode(default_mode.upper())
        except ValueError:
            self.mode = InteractionMode.GUIDE
        self.apply_native_mode = False
        self.pending: PendingPlan | None = None
        self.checks = dict.fromkeys(("Screen capture", "Accessibility", "Planner", "Vision", "Windows execution", "Guide overlay", "Confirmation", "Cancellation", "Voice recognition"), "Not tested")
        self.last_highlight: tuple[tuple[int, int, int, int], str] | None = None
        self._last_action_fingerprint = ""
        self._repeat_failures = 0
        self.task_context = TaskContext()
        from core.computer_use import VisualCursorCoordinator

        self.cursor = VisualCursorCoordinator(profile="Visual")
        self.on_highlight: Callable[[tuple[int, int, int, int] | None, str, str], None] = lambda b, l, m: None
        self.on_cursor: Callable[[tuple[int, int, int, int] | None, str, str, bool, int], None] = lambda b, l, m, p, h: None

    def record_verified_result(self, source: str, action: str, result: str, *, app_name: str = "", hwnd: int = 0, objective: str = "", selected_file: str = "") -> None:
        prev = self.task_context
        actions = list(prev.completed_actions[-9:]) + [f"{source}:{action}"]
        self.task_context = TaskContext(
            last_app_name=app_name or source,
            last_app_hwnd=int(hwnd or prev.last_app_hwnd or 0),
            previous_app_name=prev.last_app_name if prev.last_app_name != (app_name or source) else prev.previous_app_name,
            last_action=action,
            last_objective=objective or prev.last_objective,
            last_verified_result=str(result).strip(),
            last_verified_source=source,
            last_selected_file=selected_file or prev.last_selected_file,
            last_error="",
            completed_actions=actions,
            updated_at=time.time(),
        )

    def get_verified_result(self, max_age_s: float = 600.0) -> str | None:
        ctx = self.task_context
        if not ctx.last_verified_result or (time.time() - ctx.updated_at) > max_age_s:
            return None
        return ctx.last_verified_result

    def verified_result_answer(self, text: str) -> str | None:
        """Answer 'what was the result?' directly from verified tool history (never webpage text)."""
        low = re.sub(r"^(?:jarvis[ ,]+|please )+", "", text.strip(), flags=re.I).lower().rstrip(".?!")
        if low not in (
            "what was the result",
            "what's the result",
            "what is the result",
            "what did calculator show",
            "what did it show",
            "what was the answer",
        ):
            return None
        val = self.get_verified_result()
        if val is None:
            return None
        return val if val.endswith(".") else f"{val}."

    def _resolve_guide_window(self, hwnd: int, target_query: str, screen_mgr):
        """Prefer explicit Calculator / browser windows when the requested control belongs to them."""
        import win32gui

        low_q = (target_query or "").lower()
        own = getattr(screen_mgr, "own_hwnds", ()) or ()
        if low_q in CALC_CONTROL_NAMES:
            try:
                from tools.calculator import calculator_window
                from tools.computer import ScreenObserver

                for h in ScreenObserver().windows("applicationframehost") + ScreenObserver().windows("calculatorapp"):
                    if h not in own and calculator_window(h):
                        try:
                            win32gui.ShowWindow(h, 9)  # SW_RESTORE
                            win32gui.SetForegroundWindow(h)
                        except Exception:
                            pass
                        return self._window_snapshot(h)
            except Exception:
                pass
        if low_q == "address and search bar":
            try:
                from tools.computer import ScreenObserver

                for exe in ("brave", "chrome", "msedge", "firefox"):
                    wins = [h for h in ScreenObserver().windows(exe) if h not in own]
                    if wins:
                        return self._window_snapshot(wins[0])
            except Exception:
                pass
        candidate = hwnd or screen_mgr.target
        if candidate and candidate not in own and win32gui.IsWindow(candidate):
            return self._window_snapshot(candidate)
        if self.task_context.last_app_hwnd and win32gui.IsWindow(self.task_context.last_app_hwnd):
            return self._window_snapshot(self.task_context.last_app_hwnd)
        return self._window_snapshot(candidate)

    def set_mode(self, mode: InteractionMode | str) -> InteractionMode:
        self.apply_native_mode = True
        new_mode = mode if isinstance(mode, InteractionMode) else InteractionMode(str(mode).upper())
        if self.mode != new_mode:
            self.clear_pending()
        self.mode = new_mode
        if new_mode == InteractionMode.GUIDE:
            self.pending = None
        return self.mode

    def clear_pending(self) -> None:
        self.pending = None
        self.last_highlight = None
        self.on_highlight(None, "", self.mode.value)
        self.on_cursor(None, "", self.mode.value, False, 0)

    def _window_snapshot(self, hwnd: int):
        from tools.screen import foreground

        return foreground(hwnd)

    def _verify_same_window(self, hwnd: int, expected_app: str, expected_title: str) -> None:
        import win32gui

        if not hwnd or not win32gui.IsWindow(hwnd):
            raise Refused("Target window closed before execution. Action stopped.")
        snap = self._window_snapshot(hwnd)
        if snap.app.lower() != expected_app.lower():
            raise Refused(
                f"Active app changed ({expected_app} -> {snap.app}). Aborting stale action."
            )
        if expected_title and snap.title[:80] != expected_title[:80]:
            raise Refused("Target window title changed unexpectedly. Re-observe before acting.")

    def guide(
        self,
        question: str,
        screen_mgr,
        provider,
        prefs,
        stop: Event,
        *,
        hwnd: int = 0,
    ) -> GuideResult:
        """Strictly read-only guidance. NEVER clicks, types, or presses keys."""
        if not getattr(prefs, "observe", True) or not getattr(prefs, "screen_enabled", True):
            raise Refused("Screen observation is disabled in Settings.")
        t0 = time.perf_counter()
        target_query = _extract_target_query(question)
        ctx = self._resolve_guide_window(hwnd, target_query, screen_mgr)
        if ctx.hwnd in getattr(screen_mgr, "own_hwnds", ()):
            raise Refused("Focus the application you want me to inspect first.")
        if ctx.app.lower() in {"chrome", "brave", "msedge", "firefox", "opera"} and not getattr(prefs, "browser_context", True):
            raise Refused("Browser context is disabled in Settings.")

        match = None
        if target_query and getattr(prefs, "accessibility", True):
            try:
                from tools.screen import find_element

                match = find_element(ctx.hwnd, target_query, own_hwnds=getattr(screen_mgr, "own_hwnds", ()))
            except Refused:
                match = None
            except Exception as exc:
                LOG.debug("guide_find_element_failed err=%s", exc)

        if stop.is_set():
            raise InterruptedError()

        if match and match.get("rect") and match.get("enabled", True):
            bounds = tuple(int(v) for v in match["rect"])
            label = f"{match.get('name', target_query)}"[:40]
            self.checks["Accessibility"] = "Verified working"
            self.last_highlight = (bounds, label)
            if getattr(prefs, "highlight_enabled", True):
                self.on_highlight(bounds, f"{match.get('role', 'Control')}: {label}", InteractionMode.GUIDE.value)
            if getattr(prefs, "ai_cursor_enabled", True):
                self.on_cursor(bounds, label, InteractionMode.GUIDE.value, False, ctx.hwnd)
            mark(screen_analysis_ms=elapsed(t0), desktop_mode="GUIDE")
            short_name = label.lower()
            return GuideResult(
                text=f"Here is the {short_name} button." if match.get("role") == "Button" else f"Here is {label}.",
                highlight_bounds=bounds,
                highlight_label=label,
                app_name=ctx.app,
                window_title=ctx.title,
            )

        # Fallback to accessible element summary (or vision if needed) without acting.
        if getattr(prefs, "accessibility", True):
            try:
                from tools.screen import accessible_elements

                elements = accessible_elements(ctx.hwnd, max_elements=60, own_hwnds=getattr(screen_mgr, "own_hwnds", ()))
            except Exception:
                elements = []
        else:
            elements = []

        if stop.is_set():
            raise InterruptedError()

        if elements:
            self.checks["Accessibility"] = "Verified working"
            listing = "\n".join(
                f"- {el['role']}: {el['name']}" for el in elements[:25] if el.get("name")
            )
            if listing:
                return GuideResult(
                    text=f"Viewing {ctx.title}. Specify a visible control to highlight.\n{listing}",
                    app_name=ctx.app, window_title=ctx.title,
                )

        if getattr(prefs, "screenshots", True) and provider is not None:
            from tools.screen import capture_active_window

            try:
                img = capture_active_window(ctx.hwnd)
                screen_mgr.retain(img, getattr(prefs, "retention", 120))
                answer = screen_mgr.analyze(
                    provider,
                    getattr(prefs, "vision_model", ""),
                    img,
                    f"Guide mode (do not claim to act). Help the user with: {question}",
                )
                mark(screen_analysis_ms=elapsed(t0), desktop_mode="GUIDE")
                return GuideResult(
                    text=f"Guide mode (no action taken): {answer}",
                    app_name=ctx.app,
                    window_title=ctx.title,
                )
            except Refused as exc:
                return GuideResult(
                    text=f"Guide mode (no action taken): Viewing {ctx.app} · {ctx.title}. Couldn't highlight a verified target ({exc}).",
                    app_name=ctx.app,
                    window_title=ctx.title,
                )

        return GuideResult(
            text=f"Guide mode (no action taken): Viewing {ctx.app} · {ctx.title}. No verified element matched '{target_query or question}'.",
            app_name=ctx.app,
            window_title=ctx.title,
        )

    def preview(
        self,
        goal: str,
        lines: list[str],
        screen_mgr,
        prefs,
        *,
        hwnd: int = 0,
        explanation: str = "",
    ) -> PendingPlan:
        """Build and safety-check a proposed desktop plan WITHOUT executing anything."""
        ctx = self._window_snapshot(hwnd or screen_mgr.target)
        limit = max(1, min(8, int(getattr(prefs, "freefall_max_steps", 8))))
        if len(lines) > limit:
            raise Refused(f"Proposed plan exceeds step limit ({limit}).")
        commands, verdicts = self.adapter.validate_plan(
            lines, mode="PREVIEW", context=f"{ctx.app}: {goal}"
        )
        if not commands or len(commands) != len(lines):
            raise Refused("The planner could not validate every step.")
        steps: list[ProposedStep] = []
        for cmd, verdict in zip(commands, verdicts):
            steps.append(
                ProposedStep(
                    raw=cmd.raw,
                    verb=cmd.verb,
                    description=f"[{verdict.action.upper()}] {cmd.raw}" + (f" — {verdict.reason}" if verdict.reason else ""),
                    verdict=verdict,
                )
            )
        plan = PendingPlan(
            goal=goal,
            mode=InteractionMode.PREVIEW,
            hwnd=ctx.hwnd,
            window_title=ctx.title,
            app_name=ctx.app,
            steps=steps,
            commands=commands,
            explanation=explanation,
        )
        self.pending = plan
        self.checks["Planner"] = "Verified working"
        return plan

    def preview_native(self, goal, steps, registry, hwnd, proposed):
        ctx = self._window_snapshot(hwnd)
        plan = PendingPlan(goal, InteractionMode.PREVIEW, ctx.hwnd, ctx.title, ctx.app, native_steps=steps, model_proposed=proposed)
        for item in steps:
            tool = registry[item["tool"]]
            description = tool.description + " " + ", ".join(str(v) for v in item["arguments"].values())
            plan.steps.append(ProposedStep(description, tool.name, description, ActionVerdict("confirm", "Review plan")))
        self.pending = plan
        self.checks["Planner"] = "Verified working"
        return plan

    def format_preview(self, plan: PendingPlan) -> str:
        lines = [
            f"Preview mode (nothing executed) for {plan.app_name} · {plan.window_title[:60]}:",
        ]
        for i, st in enumerate(plan.steps, start=1):
            lines.append(f"{i}. {st.description}")
        if any(s.verdict.action == "deny" for s in plan.steps):
            lines.append("One or more steps were blocked by the safety gate.")
        else:
            lines.append(f'Say "confirm plan {plan.ticket}" to authorize this plan, or "cancel plan" to discard.')
        return "\n".join(lines)

    def execute_pending(
        self,
        screen_mgr,
        prefs,
        stop: Event,
        ask: Callable[[str, bool], str] = lambda text, scopes=False: "deny",
    ) -> ExecutionResult:
        """Execute an authorized PendingPlan with window revalidation and verification."""
        plan = self.pending
        if plan is None:
            return ExecutionResult(False, "There is no pending desktop plan to execute.", error="no_plan")
        if self.mode == InteractionMode.GUIDE:
            return ExecutionResult(False, "Blocked: GUIDE mode never executes actions.", error="guide_mode")
        if any(s.verdict.action == "deny" for s in plan.steps):
            self.pending = None
            return ExecutionResult(False, "Plan rejected by safety gate; nothing executed.", error="denied")
        t0 = time.perf_counter()
        self.pending = None
        if not self.adapter.enabled or not all(getattr(prefs, key, True) for key in ("automation", "screen_enabled", "observe", "agent")):
            return ExecutionResult(False, "Agent actions are disabled in Settings.", error="disabled")

        if time.time() - plan.created_at > 120:
            return ExecutionResult(False, "Preview expired. Request a new plan.", error="expired")

        try:
            self._verify_same_window(plan.hwnd, plan.app_name, plan.window_title)
        except Refused as exc:
            return ExecutionResult(False, str(exc), error="stale_window")

        # Require explicit authorization for any step flagged confirm or Strict mode.
        strict = getattr(prefs, "confirmation_strictness", "Balanced") == "Strict"
        for st in plan.steps:
            if stop.is_set():
                return ExecutionResult(False, "Cancelled before execution.", error="cancelled")
            if strict or (st.verdict.action == "confirm" and self.mode != InteractionMode.PREVIEW):
                decision = ask(f"Authorize desktop action in {plan.app_name}: {st.raw}", False)
                if decision not in ("once", "task", "session"):
                    return ExecutionResult(False, "Action declined by user; remaining steps cancelled.", error="denied")

        # Optional double-Esc listen-only monitor during active desktop execution.
        killed = Event()
        monitor = self.adapter.start_interrupt_monitor(lambda: (killed.set(), stop.set()))
        executed: list[str] = []
        before_img = None
        try:
            if getattr(prefs, "screenshots", True):
                try:
                    from tools.screen import capture_active_window

                    before_img = capture_active_window(plan.hwnd)
                    self.checks["Screen capture"] = "Verified working"
                    self.adapter.reset_change_gate()
                    self.adapter.check_screen_change(before_img, time.monotonic())
                except Exception:
                    before_img = None

            import win32gui

            bounds = win32gui.GetWindowRect(plan.hwnd) if win32gui.IsWindow(plan.hwnd) else None
            outcomes = []
            scroll_unverifiable = False
            for cmd, st in zip(plan.commands, plan.steps):
                if stop.is_set() or killed.is_set():
                    raise InterruptedError("Emergency stop or cancellation triggered.")
                self._verify_same_window(plan.hwnd, plan.app_name, plan.window_title)
                if win32gui.GetForegroundWindow() != plan.hwnd:
                    # Brief settle wait after restoring focus from Preview dialog/capsule.
                    deadline_focus = time.monotonic() + 0.45
                    while time.monotonic() < deadline_focus and win32gui.GetForegroundWindow() != plan.hwnd:
                        if stop.wait(0.05):
                            raise InterruptedError()
                if win32gui.GetForegroundWindow() != plan.hwnd:
                    raise Refused("Target lost focus. Re-select it and request a new plan.")
                fp = f"{plan.hwnd}:{cmd.raw}"
                if fp == self._last_action_fingerprint and self._repeat_failures >= 2:
                    raise Refused("Stopped repeated failing action to prevent clicking loop.")
                try:
                    if cmd.verb == "type":
                        from tools.computer import insert_empty_note
                        insert_empty_note(plan.hwnd, cmd.args["text"], stop)
                        outcomes.append("Text verified in Notepad.")
                    elif cmd.verb == "scroll":
                        from tools.screen import browser_scroll_position
                        before = browser_scroll_position(plan.hwnd)
                        x, y = cmd.args["x"], cmd.args["y"]
                        hit = win32gui.WindowFromPoint((int(x), int(y)))
                        if win32gui.GetAncestor(hit, 2) != plan.hwnd or win32gui.GetForegroundWindow() != plan.hwnd:
                            raise Refused("Scroll target is covered or lost focus.")
                        self.adapter.execute_command(cmd, stop=stop, screen_bounds=bounds)
                        moved = False
                        for _ in range(8):
                            if stop.wait(0.1):
                                raise InterruptedError()
                            after = browser_scroll_position(plan.hwnd)
                            if before is None or after is None:
                                scroll_unverifiable = True
                                break
                            if (after - before) * cmd.args["dy"] < 0:
                                outcomes.append("Page scroll verified.")
                                moved = True
                                break
                        if not moved and not scroll_unverifiable:
                            outcomes.append("Scroll dispatched; document reached edge or did not move.")
                    else:
                        self.adapter.execute_command(cmd, stop=stop, screen_bounds=bounds)
                        outcomes.append(f"{cmd.verb} dispatched.")
                    self.checks["Windows execution"] = "Dispatched"
                    executed.append(cmd.raw)
                    self._last_action_fingerprint = ""
                    self._repeat_failures = 0
                except InterruptedError:
                    raise
                except Exception as exc:
                    self._last_action_fingerprint = fp
                    self._repeat_failures += 1
                    raise Refused(f"Step failed ({cmd.verb}): {exc}") from exc

            changed = None
            if before_img is not None and not stop.is_set():
                try:
                    from tools.screen import capture_active_window

                    time.sleep(0.18)
                    after_img = capture_active_window(plan.hwnd)
                    _, changed, _, _ = self.adapter.check_screen_change(after_img, time.monotonic())
                except Exception:
                    changed = None
            ms = elapsed(t0)
            mark(tool_exec_ms=ms, desktop_mode="ACTION", desktop_changed=changed)
            if scroll_unverifiable and changed:
                outcomes.append("Page scroll verified visually.")
            verified = len(outcomes) == len(plan.commands)
            if verified:
                self.checks["Windows execution"] = "Verified working"
            ver = " " + " ".join(outcomes) if outcomes else (
                " The screen changed." if changed else " No visible change verified."
            )
            return ExecutionResult(
                ok=verified,
                summary=f"Executed {len(executed)} authorized step(s) in {plan.app_name}.{ver}",
                executed=executed,
                verdicts=[s.verdict for s in plan.steps],
                screen_changed=changed,
                duration_ms=ms,
            )
        except InterruptedError:
            return ExecutionResult(False, "Cancelled during execution.", executed=executed, error="cancelled", duration_ms=elapsed(t0))
        except Refused as exc:
            return ExecutionResult(False, str(exc), executed=executed, error="refused", duration_ms=elapsed(t0))
        finally:
            self.adapter.stop_interrupt_monitor(monitor)

    def execute_instant(self, text: str, hwnd: int, prefs, stop: Event, ask) -> str | None:
        """Try Freefall instant zero-LLM Windows command (scroll/tab/zoom) safely."""
        if not self.adapter.available():
            return None
        try:
            ctx = self._window_snapshot(hwnd)
        except Exception:
            return None
        displays = self.adapter.list_displays()
        w, h = (displays[0].width, displays[0].height) if displays else (1920, 1080)
        lines = self.adapter.match_instant(text, app=ctx.app, width=w, height=h)
        if not lines:
            return None
        # Never hijack open/type commands that JARVIS native tools already handle cleanly.
        if any(line.startswith(("open ", "type ")) for line in lines):
            return None
        if self.mode == InteractionMode.GUIDE:
            return f"Guide mode (no action taken): You can run '{text}' ({', '.join(lines)})."
        plan = self.preview(text, lines, type("_S", (), {"target": ctx.hwnd})(), prefs, hwnd=ctx.hwnd)
        if self.mode == InteractionMode.PREVIEW:
            return self.format_preview(plan)
        result = self.execute_pending(type("_S", (), {"target": ctx.hwnd})(), prefs, stop, ask)
        return result.summary
