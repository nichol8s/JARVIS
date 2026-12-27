"""Content-free request diagnostics. Durations are monotonic milliseconds."""

import json
from datetime import datetime, timezone
import psutil
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter
from uuid import uuid4

current = ContextVar("performance", default=None)


def mark(**fields):
    row = current.get()
    if row is not None:
        row.update(fields)


def sample():
    row = current.get()
    if row is None:
        return
    mem = psutil.virtual_memory()
    gpu = {}
    if row.get("model_calls"):
        from providers.resources import gpu_sample
        gpu = gpu_sample()
    row.update(gpu)
    for key in ("used_vram_mib", "gpu_percent"):
        if key in gpu:
            row["peak_sampled_" + key] = max(row.get("peak_sampled_" + key, gpu[key]), gpu[key])
    used = (mem.total - mem.available) // 2**20
    row["peak_sampled_ram_mib"] = max(used, row.get("peak_sampled_ram_mib", used))
    row["available_mib"] = mem.available // 2**20


def record(group, **values):
    row = current.get()
    if row is not None:
        row.setdefault(group, []).append(values)


def elapsed(start):
    return round((perf_counter() - start) * 1000, 2)


@contextmanager
def trace(enabled=True, request_id=None):
    start = perf_counter()
    row = {"request_id": request_id or uuid4().hex[:12]}
    row.update(started_at=datetime.now(timezone.utc).isoformat(), model_calls=0)
    token = current.set(row if enabled else None)
    sample()
    try:
        yield row
    except Exception as exc:
        row["error"] = type(exc).__name__
        raise
    finally:
        sample()
        current.reset(token)
        if enabled:
            row["total_request_ms"] = elapsed(start)
            logging.getLogger(__name__).info("performance %s", json.dumps(row))
