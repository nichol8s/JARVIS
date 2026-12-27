import json
from time import perf_counter
from threading import Event, Thread
from socket import SHUT_RDWR
from core.metrics import elapsed, mark, current, sample, record
from providers.lifecycle import engine, check_headroom
from config.settings import FAST_MODEL, NORMAL_MODEL, VISION_MODEL
import re
from collections.abc import Iterator
from contextlib import contextmanager
from http.client import HTTPException, HTTPResponse, HTTPConnection
from urllib.parse import urlsplit

from providers.base import Message, ProviderError


def concise_request(text):
    """Short explicit summaries only. Preserve deliberation for complex prompts."""
    return (len(text) <= 220
            and re.match(r"(?i)(explain|describe|summarize|define)\b", text)
            and re.search(r"(?i)\b(briefly|in (one|two|1|2) sentences?)\b", text)
            and not re.search(r"(?i)\b(debug|analyze|prove|compare|security|design|why|risk|and|then)\b", text))


def needs_reasoning(text):
    """Reserve extended generation for tasks that need deliberation."""
    return bool(re.search(
        r"(?i)\b(debug|diagnose|derive|prove|solve|calculate|design|architecture analysis|"
        r"analy[sz]e|compare|reasoning|think carefully|step.by.step|race condition|"
        r"optimi[sz]e|implement|algorithm|security|financial|medical|legal|risk|equation|"
        r"refactor|traceback|integrate|proof|math|why|evaluate|troubleshoot)\b"
        r"|\d\s*[-+*/^=]\s*\d", text
    ))


def routine_chat(text: str) -> bool:
    """Use native direct answers only for short standalone explanations."""
    query = text.casefold().strip().rstrip("?.!")
    if len(query) > 150 or not re.fullmatch(r"[\w '’,-]+",query) or any(c.isdigit() for c in query):
        return False
    if re.search(r"\b(?:how|why|prove|should|reason|think|analyze|derive|debug|solve|calculate|design|compare|step|steps|carefully|detail|detailed|medical|legal|financial|security|dose|risk|code|algorithm|safe|best|my|this|that|it)\b",query):
        return False
    return bool(re.fullmatch(r"(?:what (?:is|are)|what's|who is|define|explain|tell me about|give me a definition of) .+",query))


class Ollama:
    def __init__(self, host: str, model: str, cancelled=lambda: False):
        self.host = host
        self.context_size = 4096
        self.max_predict = 1024
        self.keep_alive = "Auto"
        self.port = urlsplit(host).port
        self.model = model
        self.cancelled = cancelled
        self.progress = None

    @contextmanager
    def request(self, path: str, payload: dict | None = None) -> Iterator[HTTPResponse]:
        # Direct loopback connection. No environment proxies or redirects.
        conn = HTTPConnection("127.0.0.1", self.port, timeout=120 if payload else 3)
        finished = Event()
        try:
            body = json.dumps(payload).encode() if payload else None
            conn.request(
                "POST" if body else "GET",
                path,
                body,
                {"Content-Type": "application/json"},
            )
            # A blocked readline may otherwise hold the model lease until the
            # first token or HTTP timeout. Interrupt only this request socket.
            if path == "/api/chat" and isinstance(getattr(self.cancelled, "__self__", None), Event):
                sock = conn.sock

                def interrupt():
                    while not finished.wait(0.1):
                        if self.cancelled():
                            try:
                                sock.shutdown(SHUT_RDWR)
                            except (AttributeError, OSError):
                                pass
                            return

                Thread(target=interrupt, daemon=True).start()
            with conn.getresponse() as response:
                if response.status == 404 and payload:
                    raise self.missing_model()
                if response.status != 200:
                    detail = ""
                    if response.status == 500:
                        try:
                            raw_err = response.read(512).decode("utf-8", errors="ignore").lower()
                            if "bad_alloc" in raw_err or "out of memory" in raw_err or "cuda" in raw_err:
                                detail = " Insufficient memory/VRAM for this model. Close heavy apps or use a smaller model."
                        except Exception:
                            pass
                    raise ProviderError(
                        f"Ollama returned HTTP {response.status}.{detail or ' Check its logs.'}"
                    )
                yield response
        except TimeoutError as exc:
            raise ProviderError(
                "Ollama timed out. Check model load and retry."
            ) from exc
        except (OSError, HTTPException) as exc:
            raise ProviderError(
                "Cannot reach Ollama. Start it with ollama serve and retry."
            ) from exc
        except (ValueError, RecursionError) as exc:
            raise ProviderError(
                "Invalid response from Ollama. Check OLLAMA_HOST."
            ) from exc
        finally:
            finished.set()
            conn.close()

    def missing_model(self) -> ProviderError:
        return ProviderError(f"Model unavailable. Run ollama pull {self.model}")

    def health_check(self) -> None:
        with self.request("/api/tags") as response:
            data = json.load(response)
            if not isinstance(data, dict) or not isinstance(data.get("models"), list):
                raise ProviderError("Invalid Ollama model list.")
            names = {
                m["name"]
                for m in data["models"]
                if isinstance(m, dict) and isinstance(m.get("name"), str)
            }
            if not names.intersection({self.model, self.model + ":latest"}):
                raise self.missing_model()

    def chat_stream(self, messages: list[Message]) -> Iterator[str]:
        # Never opt plans, documents, images or follow-ups into the quick path.
        direct = (self.model == NORMAL_MODEL and len(messages)==2
                  and messages[-1]["role"]=="user" and routine_chat(messages[-1]["content"]))
        if not direct:
            yield from self.stream(messages)
            return
        # Buffer the first chunk so an incompatible template cannot leak markup.
        chunks = self.stream(messages,direct=True)
        prefix = ""
        try:
            for chunk in chunks:
                prefix+=chunk
                if prefix.strip() and not "<think>".startswith(prefix.lstrip()):
                    break
            if prefix.strip() and "<think>" not in prefix:
                yield prefix
                yield from chunks
                return
        finally:
            chunks.close()
        if not self.cancelled():
            yield from self.stream(messages)

    def stream(self, messages: list[Message], *, direct=False, schema=None) -> Iterator[str]:
        if self.cancelled():
            return
        try:
            yield from self._leased(messages, direct=direct, schema=schema)
        except (ProviderError, InterruptedError):
            if not self.cancelled():
                raise

    def _leased(self, messages, *, direct, schema):
        with engine.lease(self.model, self.cancelled) as (name, context):
            framed_fast = (name == FAST_MODEL and schema is None and messages
                           and messages[-1]["role"] == "user")
            if context or framed_fast:
                client = Ollama(self.host, name, self.cancelled)
                client.progress = self.progress
                client.context_size = context or self.context_size
                client.max_predict = max(4096, self.max_predict) if context else self.max_predict
                client.keep_alive = -1 if context else self.keep_alive
                if schema is not None:
                    yield from client._stream(messages, schema=schema)
                    return
                envelope = {"type": "object", "properties": {"final": {"type": "string"}},
                            "required": ["final"], "additionalProperties": False}
                instruction = "Return JSON with only final containing the complete answer. Never include planning or reasoning traces."
                if framed_fast:
                    instruction += " For extraction return only the requested value in final."
                prompt = [{"role": "system", "content": instruction}, *messages]
                raw = "".join(client._stream(prompt, schema=envelope))
                if self.cancelled():
                    return
                yield final_answer(raw)
            else:
                yield from self._stream(messages, direct=direct, schema=schema)

    def _stream(self, messages, *, direct=False, schema=None):
        start = perf_counter()
        first = True
        thinking_started = None
        metrics = current.get()
        if metrics is not None:
            mark(model_calls=metrics["model_calls"] + 1)
        if metrics is not None or self.progress or isinstance(getattr(self.cancelled, "__self__", None), Event):
            from providers.models import ProviderManager
            api = ProviderManager(self.host)
            try:
                loaded = api.info("/api/ps")["models"]
            except (ProviderError, KeyError, TypeError):
                mark(residency="unknown")
            else:
                resident = next((m for m in loaded if m["name"] == self.model), None)
                state = "cold" if resident is None else "warm" if resident.get("context_length") == self.context_size else "resident_context_unconfirmed"
                mark(residency=state)
                if not resident and self.keep_alive != -1:
                    engine.release_previous(api, self.model, loaded)
        if self.cancelled():
            return
        mark(model=self.model, context=self.context_size,
             route="overdrive" if self.keep_alive == -1 else "fast" if self.model == FAST_MODEL else "normal")
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "options": {"num_ctx": self.context_size, "num_predict": self.max_predict},
        }
        if schema is not None:
            payload["format"] = schema
            payload["options"]["temperature"] = 0
            if self.model in (FAST_MODEL, NORMAL_MODEL, VISION_MODEL):
                payload["think"] = False
        elif self.model in (NORMAL_MODEL, VISION_MODEL) and messages and messages[-1]["role"] == "user" and (
            direct or not needs_reasoning(messages[-1]["content"])
        ):
            payload["think"]=False
            payload["options"].update(temperature=0.3)
        elif self.model in (FAST_MODEL, NORMAL_MODEL, VISION_MODEL):
            # Thinking-only Qwen checkpoints share the output cap with the answer.
            payload["think"] = True
            payload["options"].update(num_predict=max(3072, self.max_predict + 2048), temperature=0.3)
        import psutil
        if self.keep_alive != "Auto":
            payload["keep_alive"] = self.keep_alive
        elif psutil.virtual_memory().available < 1.5 * 2**30:
            payload["keep_alive"] = "0s"
        else:
            payload["keep_alive"] = "2m"
        with self.request("/api/chat", payload) as response:
            if self.progress:
                self.progress("Generating answer")
            next_check = perf_counter() + 1
            for line in response:
                if perf_counter() >= next_check:
                    sample()
                    if self.keep_alive == -1:
                        check_headroom()
                    next_check = perf_counter() + 1
                if self.cancelled():
                    return
                if not line.strip():
                    continue
                event = json.loads(line)
                if not isinstance(event, dict) or "error" in event:
                    raise ProviderError(
                        "Ollama generation failed. Check model availability."
                    )
                message = event.get("message")
                if not isinstance(message, dict) or not isinstance(
                    message.get("content"), str
                ):
                    raise ProviderError("Malformed Ollama chat message.")
                if message.get("thinking") and thinking_started is None:
                    thinking_started = perf_counter()
                    mark(first_thinking_ms=elapsed(start))
                if message["content"]:
                    if first:
                        if thinking_started is not None:
                            mark(thinking_to_content_ms=elapsed(thinking_started))
                        mark(first_token_ms=elapsed(start))
                        first = False
                    yield message["content"]
                if event.get("done") is True:
                    for key, label in [("load_duration", "model_load_ms"), ("prompt_eval_duration", "prompt_eval_ms"), ("eval_duration", "generation_ms")]:
                        if event.get(key) is not None:
                            mark(**{label: round(event[key] / 1e6, 2)})
                    if event.get("eval_duration") and "eval_count" in event:
                        mark(tokens_per_second=round(event["eval_count"] * 1e9 / event["eval_duration"], 2))
                    for key, field in (("prompt_eval_count", "input_tokens"), ("eval_count", "output_tokens")):
                        if key in event:
                            mark(**{field: event[key]})
                    record("calls", model=self.model, duration_ms=elapsed(start), thinking=payload.get("think"))
                    if event.get("done_reason") == "length":
                        raise ProviderError(
                            "Response limit reached. Try a narrower question."
                        )
                    return
        raise ProviderError("Ollama stream ended early. Please retry.")


def final_answer(raw):
    """Fail closed on unframed output. Never strip arbitrary spans of prose."""
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    if isinstance(data, dict) and list(data) == ["final"]:
        answer = data["final"]
        if isinstance(answer, str) and answer.strip() and not re.search(
            r"(?im)<\/?think>|<\|(?:channel|message|constrain)|^\s*(?:the user asks|need (?:answer|ensure)|final only|analysis:)", answer
        ):
            return answer
    raise ProviderError("The model returned an ambiguous answer. Retry or switch models.")
