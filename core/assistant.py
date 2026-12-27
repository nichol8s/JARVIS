import logging
from time import perf_counter
from core.metrics import mark, elapsed
import re
from collections import deque
from collections.abc import Iterator

from config.settings import Settings
from core.agent import Agent, Task, audit, Failure
from providers.base import Message, Provider, ProviderError
from tools.local import route


DEPTH_PROMPTS = {
    "concise": " Give a concise 1 to 3 sentence answer.",
    "moderate": " Give a clear, well-structured explanation in one or two concise paragraphs with key points.",
    "detailed": " Give a thorough, well-structured Markdown explanation with clear headings, sections, mechanisms, and concrete examples. Do not truncate.",
    "teaching": " Teach step by step using structured Markdown sections: Intuition, How It Works, Concrete Example, and Key Takeaways.",
    "beginner": " Explain in clear, beginner-friendly terms using intuitive analogies and minimal jargon.",
}


def response_depth(text: str) -> str:
    low = text.casefold().strip()
    if match := re.search(r"\b(\d[\d,]*)\s*(?:words|word)\b", low):
        return "detailed" if int(match[1].replace(",", "")) > 250 else "concise"
    if re.search(r"\b(?:briefly|in (?:one|two|three|1|2|3) sentences?)\b", low):
        return "concise"
    if re.search(r"\b(?:like i(?:'m| am) a beginner|for beginners|eli5|simple terms)\b", low):
        return "beginner"
    if re.search(r"\b(?:teach me|walk me through|step by step)\b", low):
        return "teaching"
    if re.search(
        r"\b(?:in detail|detailed|deep dive|thorough|comprehensive|go deeper|explain further|full answer|elaborate)\b",
        low,
    ):
        return "detailed"
    if re.match(r"^(?:explain|describe|how do(?:es)?|why do(?:es)?)\b", low):
        return "moderate"
    if re.match(r"^(?:what is|what's|what are|define|who is)\b", low):
        return "concise"
    return "default"


class Assistant:
    def __init__(self, settings: Settings, provider: Provider):
        self.settings = settings
        self.provider = provider
        self.agent = Agent(settings)
        self.history: deque[tuple[Message, Message]] = deque(maxlen=settings.history)
        self.last_answer: str = ""

    def context(self, query: Message, depth: str = "default") -> list[Message]:
        recent: list[Message] = []
        context = getattr(self.agent.prefs, "context_size", 4096)
        budget = min(8000, max(0, context - 1024) * 3) - len(query["content"])
        if depth in ("detailed", "teaching"):
            budget = min(budget, max(0, context * 3 - 8000 - len(query["content"])))
        for pair in reversed(self.history):
            budget -= sum(len(m["content"]) for m in pair)
            if budget < 0:
                break
            recent[0:0] = pair
        sys_prompt = self.agent.override.prompt(self.settings.prompt)
        if not self.agent.override.active and depth in DEPTH_PROMPTS:
            if depth in ("detailed", "teaching"):
                sys_prompt = sys_prompt.replace("concise ", "thorough ")
            sys_prompt += DEPTH_PROMPTS[depth]
        if getattr(self.agent.prefs, "memory_enabled", True) and hasattr(self.agent, "memory"):
            hits = self.agent.memory.recall(query["content"], limit=3) if re.search(r"\w{2}", query["content"]) else []
            if hits:
                notes = "; ".join(dict.fromkeys(f"{h.title}: {h.content}"[:500] for h in hits))
                sys_prompt += f"\nRelevant saved user context (local memory): {notes}"
        return [
            {"role": "system", "content": sys_prompt},
            *recent,
            query,
        ]

    def reply(
        self, text: str, announce=lambda label: None, allow_launch=True, stop=None
    ) -> Iterator[str]:
        self.started = perf_counter()
        mark(route="direct", reason="local")
        self.agent.last_artifact = None
        self.export_error = ""
        mode = self.agent.override
        result = mode.command(text, getattr(self.agent.prefs, "override_minutes", 15))
        if result:
            yield result
            return
        try:
            yield from self.respond(text, announce, allow_launch, stop)
        finally:
            mode.finish()

    def respond(self, text, announce, allow_launch, stop):
        if len(text) > 4000:
            yield "Please shorten your request to 4,000 characters."
            return
        if re.fullmatch(r"(?:hello|hi|hey)(?:,? jarvis)[.!]?",text.strip(),re.IGNORECASE):
            yield "Ready." if self.agent.override.active else "Hello. How can I help?"
            return
        norm_cmd = re.sub(r"^(?:jarvis[ ,]+|please )+", "", text.strip(), flags=re.IGNORECASE).lower().rstrip(".?!")
        from tools.local import SHELL_BLOCKLIST
        app_request = re.fullmatch(r"(?:open|launch|start) (.+)", norm_cmd)
        if app_request and app_request[1] in SHELL_BLOCKLIST:
            yield "That isn't an approved application."
            return

        if norm_cmd in ("show more", "give me the full answer", "open details", "expand") and self.last_answer:
            yield self.last_answer
            return
        if norm_cmd in ("what can you do", "what can you do now", "list capabilities", "capabilities", "/capabilities") and hasattr(self.agent, "capabilities_summary"):
            yield self.agent.capabilities_summary()
            return
        override_cmd = norm_cmd
        if self.agent.override.active and override_cmd in (
            "cpu status",
            "system status",
            "cpu usage",
            "what's my cpu usage",
        ):
            import psutil

            announce("Checking CPU")
            yield f"CPU {psutil.cpu_percent(0.2):g}%. RAM {psutil.virtual_memory().percent:g}%."
            audit(Task(text, status="Completed", actions=["system info"]))
            return
        # Only an explicit, bounded export suffix can add a filesystem action.
        export = re.fullmatch(
            r"((?:please )?(?:explain|describe|summarize|write about) [^\n]+?),?\s+and "
            r"(?:create|make|generate) (?:a )?pdf(?: containing (?:the )?(?:complete )?(?:answer|explanation))?"
            r"(?:\.? save it to (?:my |the )?desktop(?: and show me the file)?)?[.!]?",
            text.strip(), re.I,
        )
        if export:
            if not allow_launch or not getattr(self.agent.prefs, "files", True) or not getattr(self.agent.prefs, "agent", True):
                yield Failure("File export is disabled in Settings.")
                return
            text = export[1]
        query = {"role": "user", "content": text}
        verified_ans = None
        if hasattr(self.agent, "desktop_agent"):
            verified_ans = self.agent.desktop_agent.verified_result_answer(text)
        if verified_ans is not None:
            self.last_answer = verified_ans
            self.agent.last_answer_text = verified_ans
            self.history.append((query, {"role": "assistant", "content": verified_ans}))
            yield verified_ans
            return
        answer = route(text, self.settings.browser, announce, False, readonly=True)
        if answer is None and not export:
            answer = self.agent.execute(text, self.provider, announce, stop, allow_launch)
            if answer is not None:
                if not isinstance(answer, Failure) and not re.match(r"(?i)^(save|export) (this|the|the previous|previous) (answer|explanation|response)", norm_cmd):
                    self.last_answer = answer
                    self.agent.last_answer_text = answer
                    self.history.append((query, {"role": "assistant", "content": str(answer)}))
                yield answer
                return
            if re.match(r"^(?:jarvis[ ,]+)?(?:please |can you |could you )?(?:open|launch|start)\s", text.strip(), re.IGNORECASE):
                stripped = re.sub(r"^(?:jarvis[ ,]+|please |can you |could you )+", "", text.strip(), flags=re.IGNORECASE).rstrip(".?!")
                has_shell_or_uri = bool(re.search(r"[;&|`$<>]|file://|https?://", stripped, re.I))
                is_compound = bool(re.search(r",|\b(?:and|then)\b", stripped, re.I)) and not has_shell_or_uri
                if is_compound:
                    yield Failure("I couldn't map that multi-step request to safe desktop actions yet. Try splitting it or phrasing it slightly differently.")
                    return
                yield "That isn't an approved app or site. Type /help for the list."
                return
        if answer is not None:
            if not answer.startswith(("That isn't", "Launching apps")):
                action = "time" if answer.startswith("It's ") else "system info"
                audit(Task(text, status="Completed", actions=[action]))
            self.last_answer = answer
            self.agent.last_answer_text = answer
            yield answer
        else:
            logging.getLogger("LLM").info("stream_started")
            parts = []
            provider = self.provider
            from providers.ollama import Ollama

            depth = response_depth(text)
            preference = getattr(self.agent.prefs, "response_depth", "Adaptive")
            if depth == "default":
                depth = {"Concise": "concise", "Balanced": "moderate", "Detailed": "detailed"}.get(preference, "default")
            if isinstance(provider, Ollama) and not self.agent.prefs:
                from providers.models import ModelRouter
                if ModelRouter.light(text):
                    from config.settings import FAST_MODEL
                    provider = Ollama(provider.host, FAST_MODEL, provider.cancelled)
            if isinstance(provider, Ollama) and self.agent.prefs:
                from providers.models import choose

                if getattr(self.agent.prefs, "profile", "Custom") in ("Auto", "Automatic") and not self.agent.override.active:
                    from providers.models import ModelRouter
                    import psutil
                    from providers.resources import gpu_sample
                    from providers.models import ProviderManager
                    resident = ()
                    try:
                        if ModelRouter.light(text):
                            resident = tuple(m["name"] for m in ProviderManager(provider.host).info("/api/ps")["models"])
                    except (ProviderError, KeyError, TypeError):
                        mark(residency_error=True)
                    decision = ModelRouter.route(
                        self.agent.prefs, self.settings.model, text, resident=resident,
                        history=bool(self.history), available=psutil.virtual_memory().available // 2**20,
                        vram=gpu_sample().get("free_vram_mib"),
                    )
                    mark(reason=decision.reason, task_class=decision.task_class)
                    name = decision.selected_model
                    provider=Ollama(provider.host,name,provider.cancelled)
                    logging.getLogger("LLM").info("auto model=%s",name)
                if self.agent.override.active:
                    provider = Ollama(
                        provider.host,
                        choose(self.agent.prefs, self.settings.model, True),
                        provider.cancelled,
                    )
                provider.context_size = self.agent.prefs.context_size
                provider.keep_alive = getattr(self.agent.prefs, "keep_alive", "Auto")
                if depth in ("detailed", "teaching") and not self.agent.override.active:
                    provider.max_predict = 4096
                    words = re.search(r"\b(\d[\d,]*)\s*words?\b", text, re.I)
                    if words:
                        provider.max_predict = min(16384, max(4096, int(words[1].replace(",", "")) * 3))
            mark(routing_ms=elapsed(self.started))
            if isinstance(provider, Ollama):
                announce("Preparing model")
                provider.progress = announce
            stream = provider.chat_stream if isinstance(provider,Ollama) else provider.stream
            messages = self.context(query, depth)
            for token in stream(messages):
                # Strip terminal control characters. Never route generated text.
                clean = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", token)
                parts.append(clean)
                yield clean
            answer = "".join(parts)
            if stop and stop.is_set():
                return
            if not answer.strip():
                raise ProviderError("Ollama returned no text. Please retry.")
            self.last_answer = answer
            self.agent.last_answer_text = answer
            logging.getLogger("LLM").info("stream_finished")
        self.history.append((query, {"role": "assistant", "content": answer}))
        if export and not (stop and stop.is_set()):
            try:
                result = self.agent.execute("Save this answer as a PDF.", self.provider, announce, stop, allow_launch)
            except OSError:
                result = Failure("Check the destination and file permissions.")
            if stop and stop.is_set():
                return
            if isinstance(result, Failure) or not result:
                mark(error="export_failed")
                self.export_error = "PDF export failed. " + str(result or "No artifact returned.")
                yield "\n\n" + self.export_error
            else:
                yield "\n\n" + result

