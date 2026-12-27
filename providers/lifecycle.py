"""One process-wide lease for all Ollama streams, including editor and vision."""

import logging
import time
from contextlib import contextmanager
from threading import Event, Lock

import psutil

from config.settings import DEEP_MODEL, FAST_MODEL, NORMAL_MODEL, VISION_MODEL
from providers.base import ProviderError


def check_headroom():
    if psutil.virtual_memory().available < 768 * 2**20:
        raise ProviderError(
            "Insufficient RAM after loading. Exit other memory-heavy apps."
        )


class Lifecycle:
    def __init__(self):
        self.lock = Lock()
        self.guard = Lock()
        self.cancel = Event()
        self.state = "OFF"
        self.model = DEEP_MODEL
        self.context = 8192
        self.used = set()
        self.owned = False
        self.recovery = None
        self.error = ""

    @contextmanager
    def lease(self, name, cancelled):
        with self.guard:
            state = self.state
            if state not in ("OFF", "READY", "ERROR"):
                raise ProviderError("Model switching in progress. Retry when ready.")
        while not self.lock.acquire(timeout=0.1):
            if cancelled():
                raise InterruptedError
        try:
            if self.state != state or (self.owned and state != "READY"):
                raise ProviderError(
                    "Model changed or cleanup pending. Retry after switching."
                )
            if cancelled():
                raise InterruptedError
            if state == "READY":
                try:
                    check_headroom()
                    yield self.model, self.context
                except ProviderError:
                    if not cancelled() and self.state == "READY" and self.recovery:
                        self.state = "STOPPING"
                        self.recovery()
                    raise
            else:
                if "inkling" in name.lower() or name == self.model:
                    raise ProviderError("Activate OVERDRIVE from the tray first.")
                self.used.add(name)
                yield name, None
        finally:
            self.lock.release()

    def release_previous(self, api, target, loaded):
        """Called only within a generation lease. Leave unrelated servers/models alone."""
        # Reclaim cached Whisper CPU memory under tight RAM or before loading vision/large models.
        if target == VISION_MODEL or psutil.virtual_memory().available < 2.5 * 2**30:
            try:
                from providers.speech import release_speech_caches

                release_speech_caches()
            except Exception:
                pass
        for item in loaded:
            name = item.get("name")
            if not name or name == target or item.get("size", 0) < 2**31:
                continue
            if name not in self.used:
                if item["size"] > 4 * 2**30 and target != FAST_MODEL:
                    raise ProviderError("Another large model is resident. Check ollama ps before switching.")
                continue
            api.info("/api/generate", {"model": name, "stream": False, "keep_alive": 0})
            for _ in range(20):
                if all(m.get("name") != name for m in api.info("/api/ps")["models"]):
                    break
                time.sleep(.2)
            else:
                raise ProviderError("The previous model is still unloading. Retry shortly.")

    def begin(self):
        with self.guard:
            if self.state not in ("OFF", "READY", "ERROR"):
                self.cancel.set()
                return False
            self.cancel.clear()
            self.state = "STOPPING" if self.owned else "INITIALIZING"
            return True

    def switch(self, api, prefs, normal, notify=lambda state: None):
        """Call begin synchronously, then switch on a worker."""

        def phase(value):
            self.state = value
            notify(value)

        def resident():
            return {m["name"]: m for m in api.info("/api/ps")["models"]}

        def unload(name):
            api.info("/api/generate", {"model": name, "keep_alive": 0, "stream": False})
            for _ in range(60):
                if name not in resident():
                    return
                time.sleep(0.25)
            raise ProviderError("Model still resident")

        def restore():
            if self.owned:
                unload(self.model)
                self.owned = False
            if (
                (
                    getattr(prefs, "prewarm", False)
                    and not resident()
                    and psutil.virtual_memory().available > 5 * 2**30
                )
                and "inkling" not in normal.lower()
                and normal != self.model
            ):
                api.info(
                    "/api/generate",
                    {
                        "model": normal,
                        "stream": False,
                        "options": {"num_ctx": prefs.context_size},
                        "keep_alive": "2m",
                    },
                )

        def failed():
            logging.getLogger(__name__).error("overdrive failed phase=%s", self.state)
            try:
                restore()
            except Exception as cleanup:
                logging.getLogger(__name__).error(
                    "overdrive cleanup=%s", type(cleanup).__name__
                )
            if self.owned:
                self.error = "Cleanup incomplete. Retry from the tray before using another model."
            phase("ERROR")

        with self.lock:
            self.error = ""
            try:
                if self.owned:
                    restore()
                    phase("OFF")
                    return
                self.model = prefs.overdrive_model or DEEP_MODEL
                self.context = prefs.overdrive_context
                if self.context not in (4096, 8192, 16384, 32768):
                    raise ProviderError("Invalid context")
                info = api.info("/api/show", {"model": self.model})
                if (
                    info.get("remote_host")
                    or info.get("remote_model")
                    or "cloud" in self.model.lower()
                ):
                    raise ProviderError("Local model required")
                phase("UNLOADING")
                for name in resident():
                    if name in self.used | {normal, NORMAL_MODEL, FAST_MODEL, VISION_MODEL}:
                        unload(name)
                if self.cancel.is_set():
                    phase("OFF")
                    return
                available = psutil.virtual_memory().available
                logging.getLogger(__name__).info(
                    "overdrive available_ram_mib=%d context=%d",
                    available // 2**20,
                    self.context,
                )
                if resident():
                    raise ProviderError("Another Ollama model is resident.")
                # This 4 GiB GPU held only ~18% of the measured 13 GB allocation.
                # Reserve a GiB for Windows beyond the expected CPU allocation.
                floor = 11 * 2**30 if self.model == DEEP_MODEL else 4 * 2**30
                if available < floor:
                    raise ProviderError(
                        f"Free {floor / 2**30:g} GiB RAM before activation."
                    )
                phase("WARMING")
                self.owned = True
                result = api.info(
                    "/api/generate",
                    {
                        "model": self.model,
                        "stream": False,
                        "options": {"num_ctx": self.context},
                        "keep_alive": -1,
                    },
                )
                active = resident()
                if not result.get("done") or set(active) != {self.model}:
                    raise ProviderError("Warmup failed")
                if (
                    active[self.model].get("context_length", self.context)
                    != self.context
                ):
                    raise ProviderError("Ollama loaded a different context.")
                check_headroom()
                if self.cancel.is_set():
                    restore()
                    phase("OFF")
                else:
                    self.recovery = failed
                    phase("READY")
            except Exception as exc:
                self.error = (
                    str(exc)
                    if isinstance(exc, ProviderError)
                    else "Model initialization failed."
                )
                failed()


engine = Lifecycle()
