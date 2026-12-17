import json
import re
import sqlite3
import time
import uuid
from dataclasses import dataclass, field
from threading import Event

from config.settings import ROOT
from core.memory import MemoryStore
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
        if text.lower().rstrip(".?") in ("what did you do", "task history"):
            return (
                " · ".join(f"{s}: {a}" for _, s, a in audit()[:4])
                or "No task history yet."
            )
        plan = interpret(self, text) or parse(text)
        proposed = False
        if not plan and not re.search(
            r"^(?:please |can you |could you )?(?:open|launch|start|search|navigate|find|use|show|go|play|check|create|make|turn|convert|put|move|copy|rename|save|export|read|summarize)\b.*\b(?:and|then|inside|into|from)\b",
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
        deadline = time.monotonic() + (120 if profile in ("Powerful", "Maximum") else 90)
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
                try:
                    plan = json.loads(raw)
                except (ValueError, RecursionError, TypeError):
                    raise Refused("I couldn't validate a plan. Try separate commands.")
            r.validate(plan, limit, proposed)
            if proposed and not allow:
                raise Refused("Agent actions disabled.")
            direct_url = False
            replans = 0
            index = 0
            while index < len(plan):
                item = plan[index]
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
                    result = tool.handler(**args)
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
                    if proposed and replans < max_replans and not blocked_replan and isinstance(provider, Ollama):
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
                task.observations.append(result)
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
