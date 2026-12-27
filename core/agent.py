import json
import re
import sqlite3
import time
import uuid
from dataclasses import dataclass, field
from threading import Event

from config.settings import ROOT
from core.desktop_agent import DesktopAgent, classify_desktop_intent, parse_mode_command
from core.memory import MemoryStore
from providers.freefall import FreefallAdapter
from core.override import Override
from core.router import parse
from core.skills import interpret, register
from tools import local
from tools.artifacts import ArtifactEngine
from tools.browser import BrowserUnavailable
from tools.coding import CodingCopilot
from tools.documents import DocumentManager
from tools.filesystem import FileSystemController
from tools.registry import Refused, Registry
from tools.screen import COMMANDS, ScreenContextManager
from tools.writing import WritingAssistant


class Failure(str):
    """A tool result with a non-success outcome."""


DB = ROOT / "data/tasks.sqlite3"


def audit(task=None):
    DB.parent.mkdir(exist_ok=True)
    with sqlite3.connect(DB, timeout=2) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, started REAL, status TEXT, actions TEXT)"
        )
        if task:
            db.execute(
                "REPLACE INTO tasks VALUES (?,?,?,?)",
                (task.id, task.started, task.status, ", ".join(task.actions)),
            )
        else:
            return db.execute(
                "SELECT datetime(started,'unixepoch','localtime'),status,actions FROM tasks ORDER BY started DESC LIMIT 60"
            ).fetchall()


@dataclass
class Task:
    goal: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    started: float = field(default_factory=time.time)
    status: str = "Planning"
    actions: list = field(default_factory=list)
    grants: set = field(default_factory=set)
    observations: list = field(default_factory=list)


class Agent:
    def __init__(self, settings, prefs=None):
        self.settings = settings
        self.override = Override()
        self.prefs = prefs
        self.browser = None
        self.session = set()
        self.docs = DocumentManager()
        self.screen = ScreenContextManager()
        self.fs = FileSystemController()
        self.artifacts = ArtifactEngine()
        self.memory = MemoryStore()
        self.writing = WritingAssistant()
        self.coding = CodingCopilot()
        self.freefall = FreefallAdapter(
            source_path=getattr(prefs, "freefall_path", "") if prefs else "",
            enabled=getattr(prefs, "freefall_enabled", True) if prefs else True,
        )
        self.desktop_agent = DesktopAgent(
            self.freefall,
            default_mode=getattr(prefs, "default_interaction_mode", "GUIDE") if prefs else "GUIDE",
        )
        from core.autonomous_loop import AutonomousAgent

        self.autonomous = AutonomousAgent(self.desktop_agent.cursor)
        self.screen.checks = self.desktop_agent.checks
        self.draft = self.selected = self.monitor = None
        self.last_app_hwnd = 0
        self.last_app_name = ""
        self.last_artifact = None
        self.last_answer_text = ""
        self.ask = lambda text, scopes=False: "deny"

    def capabilities_summary(self) -> str:
        p = self.prefs
        caps = ["system metrics"]
        disabled = []
        if getattr(p, "launch", True):
            caps.append("Windows app launching and window control")
        else:
            disabled.append("launch")
        if getattr(p, "screen_enabled", True) and getattr(p, "observe", True):
            caps.append("on-request screen context, screenshots, and local vision")
        else:
            disabled.append("screen")
        if hasattr(self, "freefall") and getattr(p, "freefall_enabled", True):
            ff = self.freefall.status()
            if ff.available:
                caps.append(f"Freefall v{ff.version} screen-agent adapter ({self.desktop_agent.mode.value} mode)")
            else:
                disabled.append("freefall (source unavailable)")
        if getattr(p, "automation", True) and getattr(p, "launch", True):
            caps.append("managed browser search and media controls")
        else:
            disabled.append("automation")
        if getattr(p, "files", True):
            caps.append("file and folder management, PDF/document reading, and creating PDF/Word/Excel/PowerPoint files")
        else:
            disabled.append("files")
        if getattr(p, "email", True):
            caps.append("email drafting and Outlook integration")
        else:
            disabled.append("email")
        if getattr(p, "copilot_enabled", True) and getattr(p, "writing_assist", True):
            caps.append("contextual writing assistance")
        if getattr(p, "copilot_enabled", True) and getattr(p, "coding_assist", True):
            caps.append("coding and terminal error assistance")
        if getattr(p, "memory_enabled", True):
            caps.append("local searchable memory")
        if getattr(p, "listen", True) or getattr(p, "speak_auto", True):
            caps.append("voice interaction and speech output")
        else:
            disabled.append("voice")
        msg = "I can currently use " + ", ".join(caps[:-1]) + (", and " + caps[-1] if len(caps) > 1 else caps[0]) + "."
        if disabled:
            msg += f" Disabled categories: {', '.join(disabled)}."
        return msg

    def registry(self, stop, provider):
        from tools.browser import BrowserManager

        if self.browser is None:
            self.browser = BrowserManager(self.settings.browser)
        r = Registry()

        def launch(name):
            result = (
                local.launch(name)
                if name in local.APPS
                else local.launch(self.settings.browser, local.SITES[name])
            )
            if result.startswith("I couldn't"):
                raise Refused(result)
            if name in local.APPS:
                self.last_app_name = name
            return result

        r.add(
            "open_application",
            "Opening application",
            {"application": tuple(local.APPS)},
            lambda application: launch(application),
            "launch",
        )
        r.add(
            "open_website",
            "Opening website",
            {"site": tuple(local.SITES)},
            lambda site: launch(site),
            "launch",
        )
        r.add("system", "Checking system", {}, local.system_info, "metrics")
        for name, label, schema in [
            ("browser", "Opening browser", {"name": ("brave", "chrome", "edge")}),
            ("youtube_open", "Opening YouTube", {}),
            ("youtube_search", "Searching YouTube", {"query": str}),
            ("web_search", "Searching Google", {"query": str}),
            ("play_result", "Opening video", {"index": range(1, 11)}),
            (
                "media",
                "Controlling playback",
                {"action": ("pause", "resume", "mute", "unmute")},
            ),
            ("seek", "Seeking", {"seconds": range(-300, 301)}),
            ("volume", "Setting video volume", {"percent": range(101)}),
            (
                "navigation",
                "Navigating",
                {
                    "action": (
                        "go back",
                        "go forward",
                        "refresh",
                        "page title",
                        "scroll up",
                        "scroll down",
                        "close tab",
                        "new tab",
                    )
                },
            ),
        ]:

            def handler(*, _name=name, **args):
                return self.browser.run(_name, args, stop)

            r.add(name, label, schema, handler, "automation")
        r.add(
            "resume_search",
            "Rechecking Google",
            {},
            lambda: self.browser.run("resume_search", {}, stop),
            "automation",
            model=False,
        )
        r.add(
            "screen",
            "Screen context active",
            {"action": tuple(set(COMMANDS.values()))},
            lambda action: (
                setattr(self.screen, "last_question", getattr(self, "_current_text", "")),
                self.screen.execute(action, self.prefs, provider, stop),
            )[1],
            "observe",
            "medium",
            False,
            True,
        )
        register(self, r, provider, stop)
        return r

    def authorize(self, task, tool, args, proposed):
        category = tool.category
        pref_map = {
            "memory": "memory_enabled",
            "writing": "writing_assist",
            "coding": "coding_assist",
        }
        pref_key = pref_map.get(category, category)
        if not getattr(self.prefs, pref_key, True) or (
            category == "automation" and not getattr(self.prefs, "launch", True)
        ):
            raise Refused("That permission is disabled in Settings.")
        if tool.name in ("monitor", "screen", "send_selection") and not getattr(
            self.prefs, "screen_enabled", True
        ):
            raise Refused("Screen context is disabled in Settings.")
        if tool.name == "monitor" and not getattr(self.prefs, "accessibility", True):
            raise Refused("Accessibility access is disabled.")
        if tool.name == "screen" and args["action"] == "clipboard":
            if self.ask("Read clipboard text aloud or display it?") != "once":
                raise Refused("Clipboard access declined.")
        required = (
            proposed
            or tool.confirm
            or getattr(self.prefs, "autonomy", "Balanced") == "Low"
        )
        if not required or (
            not proposed and not tool.confirm and category in task.grants | self.session
        ):
            return
        task.status = "Waiting for approval"
        audit(task)
        scope = self.ask(
            tool.description + " · " + str(args), not proposed and not tool.confirm
        )
        if scope not in {"once", "task", "session"}:
            raise Refused("Permission denied.")
        if scope == "task" and not proposed and not tool.confirm:
            task.grants.add(category)
        if scope == "session" and not proposed and not tool.confirm:
            self.session.add(category)

    def execute(self, text, provider, announce, stop=None, allow=True):
        stop = stop or Event()
        self._current_text = text
        self.screen.progress = announce
        low_clean = text.strip().lower().rstrip(".?!")
        if low_clean in ("what did you do", "task history"):
            return (
                " · ".join(f"{s}: {a}" for _, s, a in audit()[:4])
                or "No task history yet."
            )
        native_approved = None
        model_proposed = False
        if low_clean in ("freefall status", "screen agent status", "/freefall"):
            st = self.freefall.status()
            return (
                f"Freefall adapter: {'available' if st.available else 'unavailable'} "
                f"(v{st.version or 'n/a'}, mode={self.desktop_agent.mode.value}, "
                f"{len(st.loaded_modules)} compatible modules loaded). "
                + "\n" + "\n".join(f"{name}: {value}" for name,value in self.desktop_agent.checks.items())
            )
        if low_clean == "freefall demo":
            res = self.freefall.run_offline_demo()
            return res.summary
        new_mode = parse_mode_command(text)
        if new_mode is not None:
            self.desktop_agent.set_mode(new_mode)
            return f"Switched desktop interaction mode to {new_mode.value}."
        # Sync Freefall preference flags lazily without reloading when unchanged.
        if self.prefs is not None:
            self.freefall.enabled = bool(getattr(self.prefs, "freefall_enabled", True))
        desktop_intent = classify_desktop_intent(text)
        if desktop_intent is not None:
            kind, d_query = desktop_intent
            if kind == "action_cancel":
                self.desktop_agent.clear_pending()
                return "Pending desktop plan cancelled."
            if kind == "action_confirm":
                pending = self.desktop_agent.pending
                if not pending or pending.ticket != d_query:
                    return Failure("Confirm using the ID displayed with the current preview.")
                if not allow:
                    return Failure("Agent actions are disabled in Settings.")
                self.desktop_agent.checks["Confirmation"] = "Verified working"
                if pending.native_steps:
                    import win32gui
                    self.desktop_agent.clear_pending()
                    if self.desktop_agent.mode.value != "PREVIEW" or time.time() - pending.created_at > 120:
                        return Failure("Preview expired. Request a new plan.")
                    fg_now = win32gui.GetForegroundWindow()
                    if fg_now != pending.hwnd and fg_now not in getattr(self.screen, "own_hwnds", ()):
                        return Failure("Target lost focus. Request a new preview.")
                    if self.screen.target != pending.hwnd and fg_now != pending.hwnd:
                        return Failure("Target changed. Request a new preview.")
                    try:
                        self.desktop_agent._verify_same_window(pending.hwnd, pending.app_name, pending.window_title)
                    except Refused as exc:
                        return Failure(str(exc))
                    model_proposed = pending.model_proposed
                    native_approved = pending.native_steps
                    text = pending.goal
                else:
                    announce("Executing approved plan")
                    res = self.desktop_agent.execute_pending(self.screen, self.prefs, stop, self.ask)
                    return res.summary if res.ok else Failure(res.summary)
            if kind == "guide":
                if not getattr(self.prefs, "screen_enabled", True) or not getattr(self.prefs, "observe", True):
                    return Failure("Screen observation is disabled in Settings.")
                announce("Analyzing interface")
                try:
                    res = self.desktop_agent.guide(d_query, self.screen, provider, self.prefs, stop)
                    return res.text
                except InterruptedError:
                    return "Cancelled."
                except Refused as exc:
                    return Failure(str(exc))
            if kind == "preview":
                announce("Planning")
                text = re.sub(r"(?i)^(?:jarvis[ ,]+)?(?:please )?(?:preview|plan how to|show (?:me )?(?:the )?plan (?:for|to))\s+", "", d_query)
                if not re.match(r"(?i)^(?:type |scroll (?:up|down)\b)", text):
                    return "I can preview a scroll on a browser page or text in an empty Notepad editor."
                self.desktop_agent.set_mode("PREVIEW")
        typing = re.fullmatch(r"(?:please )?type (.+)", text.strip(), re.I)
        scroll = re.fullmatch(r"(?:please )?scroll (down|up)[.!]?", text.strip(), re.I)
        if typing or scroll:
            from tools.screen import foreground
            desktop = self.desktop_agent
            if desktop.mode.value == "GUIDE":
                return "Guide mode. Choose Preview to review the steps or Action to perform them."
            if not allow or not all(getattr(self.prefs, key, True) for key in ("automation", "agent", "observe", "screen_enabled")):
                return Failure("Desktop actions are disabled in Settings.")
            try:
                ctx = foreground(self.screen.target)
                if typing:
                    value = typing[1].strip('"')
                    if len(value) > 1000 or any(ord(c) < 32 or c == '"' for c in value):
                        return Failure("Use one line of up to 1,000 characters without embedded quotes.")
                    if ctx.app.lower() != "notepad":
                        return Failure("Focus an empty Notepad window before requesting typing.")
                    lines = [f'type "{value}"']
                else:
                    import win32gui
                    if ctx.app.lower() not in {"chrome", "msedge", "brave", "firefox"} or not getattr(self.prefs, "browser_context", True):
                        return Failure("Focus an authorized browser page before requesting a scroll.")
                    left, top, right, bottom = win32gui.GetWindowRect(ctx.hwnd)
                    delta = -4 if scroll[1].lower() == "down" else 4
                    lines = [f"scroll {(left + right)//2} {(top + bottom)//2} 0 {delta}"]
                announce("Planning")
                plan = desktop.preview(text, lines, self.screen, self.prefs)
                if desktop.mode.value == "PREVIEW":
                    return desktop.format_preview(plan)
                announce("Executing")
                result = desktop.execute_pending(self.screen, self.prefs, stop, self.ask)
                return result.summary if result.ok else Failure(result.summary)
            except Refused as exc:
                return Failure(str(exc))
        from core.metrics import mark, elapsed, record, current
        from time import perf_counter
        started = perf_counter()
        plan = native_approved or interpret(self, text) or parse(text)
        mark(intent_ms=elapsed(started))
        if plan and not (current.get() or {}).get("model_calls"):
            mark(route="direct", reason="known_command", routing_ms=elapsed(started))
        if not plan:
            from core.autonomous_loop import classify_autonomous_intent

            auto_goal = classify_autonomous_intent(text)
            if auto_goal is not None:
                if not allow or not getattr(self.prefs, "agent", True):
                    return Failure("Agent actions are disabled in Settings.")
                from config.settings import FAST_MODEL
                from providers.ollama import Ollama

                self.autonomous.max_steps = max(1, min(12, int(getattr(self.prefs, "freefall_max_steps", 8))))
                planner_provider = provider
                explicit_agent_model = getattr(self.prefs, "agent_model", "") if self.prefs else ""
                if explicit_agent_model:
                    planner_provider = Ollama(self.settings.host, explicit_agent_model, stop.is_set)
                elif isinstance(provider, Ollama) and self.prefs and getattr(self.prefs, "profile", "Auto") == "Auto":
                    fast_model = getattr(self.prefs, "fast_model", "") or FAST_MODEL
                    planner_provider = Ollama(provider.host, fast_model, stop.is_set)
                    planner_provider.context_size = self.prefs.context_size
                    planner_provider.keep_alive = getattr(self.prefs, "keep_alive", "Auto")
                guide_only = self.desktop_agent.apply_native_mode and self.desktop_agent.mode.value == "GUIDE"
                mark(route="desktop_agent", reason="autonomous_loop", routing_ms=elapsed(started))
                auto_res = self.autonomous.run(
                    auto_goal,
                    planner_provider,
                    hwnd=getattr(self.screen, "target", 0),
                    stop=stop,
                    guide_only=guide_only,
                    ask=self.ask,
                    own_hwnds=getattr(self.screen, "own_hwnds", ()),
                    announce=announce,
                )
                if auto_res.ok:
                    self.desktop_agent.record_verified_result("AutonomousAgent", "workflow", auto_res.summary, app_name="Desktop")
                    return auto_res.summary
                return Failure(auto_res.summary)
        proposed = model_proposed
        if not plan and not re.search(
            r"^(?:jarvis[ ,]+)?(?:please |can you |could you )?(?:open|launch|start|search|navigate|find|use|show|go|play|check|create|make|turn|convert|put|move|copy|rename|save|export|read|summarize)\b.*\b(?:and|then|inside|into|from)\b",
            text,
            re.IGNORECASE,
        ):
            return None
        if (
            not allow
            and plan
            and any(
                i["tool"]
                not in (
                    "document",
                    "screen",
                    "draft",
                    "send_selection",
                    "attach",
                    "send_draft",
                    "inbox",
                    "mail_search",
                    "monitor",
                )
                for i in plan
            )
        ) or not getattr(self.prefs, "agent", True):
            return Failure("Agent actions are disabled in Settings.")
        from providers.ollama import Ollama

        explicit_model = getattr(self.prefs, "agent_model", "") if not plan else ""
        if explicit_model:
            provider = Ollama(self.settings.host, explicit_model, stop.is_set)
        if isinstance(provider, Ollama) and self.prefs:
            from providers.models import choose

            model = provider.model
            if not explicit_model and self.prefs.profile == "Auto" and (
                not plan or any(item["tool"] in {"document", "compare", "screen_note"} for item in plan)
            ):
                model = choose(self.prefs, self.settings.model, task="Plan " + text)
            if model != provider.model:
                provider = Ollama(provider.host, model, stop.is_set)
            provider.context_size = self.prefs.context_size
            provider.keep_alive = getattr(self.prefs, "keep_alive", "Auto")
        task = Task(text)
        limit = getattr(self.prefs, "steps", 8)
        profile = getattr(self.prefs, "profile", "Auto")
        from providers.lifecycle import engine
        deadline = time.monotonic() + (600 if engine.state == "READY" else 120 if profile in ("Powerful", "Maximum") else 90)
        max_replans = 2 if profile in ("Powerful", "Maximum") else 1
        try:
            r = self.registry(stop, provider)
            if not plan:
                announce("Planning")
                proposed = True
                prompt = (
                    "Return ONLY JSON array of up to 8 objects with keys tool and arguments. "
                    "Only use these names and argument schemas. Return [] if unsupported. "
                    + json.dumps(r.catalog())
                )
                options = {}
                if isinstance(provider, Ollama):
                    options["schema"] = {
                        "type": "array",
                        "maxItems": min(8, limit),
                        "items": {
                            "type": "object",
                            "properties": {
                                "tool": {"type": "string", "enum": list(r.catalog())},
                                "arguments": {"type": "object", "additionalProperties": True},
                            },
                            "required": ["tool", "arguments"],
                            "additionalProperties": False,
                        },
                    }
                raw = "".join(
                    provider.stream(
                        [
                            {"role": "system", "content": prompt},
                            {"role": "user", "content": text},
                        ],
                        **options,
                    )
                )
                # Strip any leaked thinking tags or markdown fences before JSON parsing.
                cleaned_raw = re.sub(r"<think>[\s\S]*?</think>", "", raw, flags=re.I).strip()
                fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned_raw, re.I)
                if fence:
                    cleaned_raw = fence.group(1).strip()
                try:
                    plan = json.loads(cleaned_raw)
                except (ValueError, RecursionError, TypeError):
                    raise Refused("I couldn't build a safe action plan for that request. Try phrasing it as 'open Calculator' or 'open Notepad and type ...'.")
                if type(plan) is list and not plan:
                    raise Refused("I couldn't map that request to supported desktop actions. Try a more direct command.")
                if type(plan) is list and len(plan) > min(8, limit):
                    raise Refused(f"That task needs {len(plan)} steps, above the limit ({min(8, limit)}). Try splitting it into smaller commands.")
            r.validate(plan, limit, proposed)
            if proposed and not allow:
                raise Refused("Agent actions disabled.")
            if self.desktop_agent.apply_native_mode and any(r[item["tool"]].category in ("automation", "launch") for item in plan):
                desktop = self.desktop_agent
                if desktop.mode.value == "GUIDE":
                    return "Guide mode. Choose Preview to review this desktop task or Action to perform it."
                if desktop.mode.value == "PREVIEW" and native_approved is None:
                    return desktop.format_preview(desktop.preview_native(text, plan, r, self.screen.target, proposed))
            direct_url = False
            replans = 0
            index = 0
            attempts = 0
            completed = set()
            while index < len(plan):
                item = plan[index]
                attempts += 1
                if attempts > limit:
                    raise Refused("Task step budget exhausted.")
                fingerprint = json.dumps(item, sort_keys=True)
                if proposed and replans and fingerprint in completed:
                    raise Refused("The revised plan repeats a completed action.")
                tool, args = r[item["tool"]], item["arguments"]
                if stop.is_set():
                    raise InterruptedError()
                if tool.name == "send_draft":
                    task.status = "Waiting for approval"
                    audit(task)
                self.authorize(task, tool, args, proposed)
                if stop.is_set():
                    raise InterruptedError()
                if time.monotonic() > deadline:
                    raise Refused("Task timed out.")
                task.status = (
                    "Running" if tool.name != "send_draft" else "Waiting for approval"
                )
                task.actions.append(tool.name)
                audit(task)
                announce(
                    tool.description
                    + (
                        " · " + str(next(iter(args.values())))[:75]
                        if args and tool.category in ("launch", "automation")
                        else ""
                    )
                )
                try:
                    if direct_url:
                        raise BrowserUnavailable("Use direct navigation.")
                    started = perf_counter()
                    mark(tool=tool.name)
                    try:
                        result = tool.handler(**args)
                    finally:
                        duration = elapsed(started)
                        mark(tool_execution_ms=duration)
                        record("tools", tool=tool.name, duration_ms=duration)
                except (BrowserUnavailable, ImportError, OSError):
                    if stop.is_set():
                        raise InterruptedError()
                    if (
                        tool.name == "youtube_open"
                        and index + 1 < len(plan)
                        and plan[index + 1]["tool"] == "youtube_search"
                    ):
                        direct_url = True
                        index += 1
                        continue
                    if tool.name != "youtube_search":
                        raise
                    from tools.browser import fallback_search

                    task.status = "Partial"
                    self.browser.results = None
                    return fallback_search(self.settings.browser, args["query"])
                except Refused as exc:
                    msg = str(exc)
                    blocked_replan = any(w in msg.lower() for w in ("denied", "declined", "disabled", "cancelled", "continue", "which "))
                    if proposed and (not self.desktop_agent.apply_native_mode or self.desktop_agent.mode.value == "ACTION") and replans < max_replans and not blocked_replan and isinstance(provider, Ollama):
                        replans += 1
                        announce("Replanning")
                        replan_prompt = (
                            "Previous step failed. Observe state and return ONLY JSON array of remaining registered steps, or [] if impossible. "
                            + json.dumps(r.catalog())
                        )
                        replan_raw = "".join(
                            provider.stream(
                                [
                                    {"role": "system", "content": replan_prompt},
                                    {
                                        "role": "user",
                                        "content": f"Goal: {text}\nCompleted: {task.observations}\nFailed step: {item}\nError: {msg}",
                                    },
                                ],
                                **options,
                            )
                        )
                        try:
                            new_plan = json.loads(replan_raw)
                            r.validate(new_plan, limit, True)
                            plan = new_plan
                            index = 0
                            continue
                        except Exception:
                            raise exc
                    raise
                completed.add(fingerprint)
                task.observations.append(result)
                # Record verified tool results & animate independent AI cursor on real opened windows.
                if tool.name == "calculator" and isinstance(result, str):
                    m_res = re.search(r"Calculator shows (-?[\d,.]+)", result)
                    if m_res:
                        self.desktop_agent.record_verified_result("Calculator", "calculate", m_res[1], app_name="Calculator")
                elif tool.name == "open_application" and args.get("application") == "calculator":
                    try:
                        import win32gui
                        from tools.calculator import calculator_window

                        fg = win32gui.GetForegroundWindow()
                        if calculator_window(fg):
                            rect = win32gui.GetWindowRect(fg)
                            self.desktop_agent.record_verified_result("Calculator", "open", "Calculator is open.", app_name="Calculator", hwnd=fg)
                            if getattr(self.prefs, "ai_cursor_enabled", True):
                                self.desktop_agent.on_cursor(rect, "Calculator", "ACTION", True, fg)
                    except Exception:
                        pass
                index += 1
            task.status = "Completed"
            return task.observations[-1]
        except InterruptedError:
            task.status = "Cancelled"
            return "Cancelled."
        except Refused as exc:
            task.status = (
                "Waiting for user"
                if "Continue" in str(exc)
                else ("Partial" if task.observations else "Failed")
            )
            return Failure(
                (task.observations[-1] + " " if task.observations else "") + str(exc)
            )
        except Exception:
            task.status = "Failed"
            raise
        finally:
            if stop.is_set():
                task.status = "Cancelled"
            elif task.status in ("Running", "Planning"):
                task.status = "Failed"
            audit(task)
