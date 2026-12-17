import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from http.client import HTTPException, HTTPResponse, HTTPConnection
from urllib.parse import urlsplit

from providers.base import Message, ProviderError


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

    @contextmanager
    def request(self, path: str, payload: dict | None = None) -> Iterator[HTTPResponse]:
        # Direct loopback connection. No environment proxies or redirects.
        conn = HTTPConnection("127.0.0.1", self.port, timeout=120 if payload else 3)
        try:
            body = json.dumps(payload).encode() if payload else None
            conn.request(
                "POST" if body else "GET",
                path,
                body,
                {"Content-Type": "application/json"},
            )
            with conn.getresponse() as response:
                if response.status == 404 and payload:
                    raise self.missing_model()
                if response.status != 200:
                    raise ProviderError(
                        f"Ollama returned HTTP {response.status}. Check its logs."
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
        direct = (self.model == "qwen3:8b" and len(messages)==2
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
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "options": {"num_ctx": self.context_size, "num_predict": self.max_predict},
        }
        if schema is not None:
            payload["format"] = schema
            payload["options"]["temperature"] = 0
            if self.model.startswith(("qwen3:", "qwen3.5:")):
                payload["think"] = False
        elif self.model=="qwen3:8b" and direct:
            payload["think"]=False
            payload["options"].update(temperature=0.3)
        elif self.model.startswith(("qwen3:", "qwen3.5:")):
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
            for line in response:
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
                if message["content"]:
                    yield message["content"]
                if event.get("done") is True:
                    if event.get("done_reason") == "length":
                        raise ProviderError(
                            "Response limit reached. Try a narrower question."
                        )
                    return
        raise ProviderError("Ollama stream ended early. Please retry.")
