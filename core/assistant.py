import logging
import re
from collections import deque
from collections.abc import Iterator

from config.settings import Settings
from core.agent import Agent, Task, audit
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
        budget = 8000 - len(query["content"])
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
            hits = self.agent.memory.recall(query["content"], limit=3)
            if hits:
                notes = "; ".join(f"{h.title}: {h.content}" for h in hits)
                sys_prompt += f"\nRelevant saved user context (local memory): {notes}"
        return [
            {"role": "system", "content": sys_prompt},
            *recent,
            query,
        ]

    def reply(
        self, text: str, announce=lambda label: None, allow_launch=True, stop=None
    ) -> Iterator[str]:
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
        query = {"role": "user", "content": text}
        answer = route(text, self.settings.browser, announce, False, readonly=True)
        if answer is None:
            answer = self.agent.execute(text, self.provider, announce, stop, allow_launch)
            if answer is not None:
                self.last_answer = answer
                self.agent.last_answer_text = answer
                yield answer
                return
            if re.match(r"^(?:jarvis[ ,]+)?(?:please )?(?:open|launch|start)\s",text.strip(),re.IGNORECASE):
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
            if isinstance(provider, Ollama) and self.agent.prefs:
                from providers.models import choose

                if getattr(self.agent.prefs, "profile", "Custom") in ("Auto", "Automatic") and not self.agent.override.active:
                    name=choose(self.agent.prefs, self.settings.model,task=text)
                    provider=Ollama(provider.host,name,provider.cancelled)
                    logging.getLogger("LLM").info("auto model=%s",name)
                if self.agent.override.active:
                    provider = Ollama(
                        provider.host,
                        choose(self.agent.prefs, "qwen3:4b", True),
                        provider.cancelled,
                    )
                provider.context_size = self.agent.prefs.context_size
                provider.keep_alive = getattr(self.agent.prefs, "keep_alive", "Auto")
                if depth in ("detailed", "teaching") and not self.agent.override.active:
                    provider.max_predict = 4096
                    words = re.search(r"\b(\d[\d,]*)\s*words?\b", text, re.I)
                    if words:
                        provider.max_predict = min(16384, max(4096, int(words[1].replace(",", "")) * 3))
            stream = provider.chat_stream if isinstance(provider,Ollama) else provider.stream
            for token in stream(self.context(query, depth)):
                # Strip terminal control characters. Never route generated text.
                clean = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", token)
                parts.append(clean)
                yield clean
            answer = "".join(parts)
            if not answer.strip():
                raise ProviderError("Ollama returned no text. Please retry.")
            self.last_answer = answer
            self.agent.last_answer_text = answer
            logging.getLogger("LLM").info("stream_finished")
        self.history.append((query, {"role": "assistant", "content": answer}))

