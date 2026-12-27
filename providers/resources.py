"""Optional read-only NVIDIA measurements for the first adapter on Windows."""

import ctypes as c
import os
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def _device():
    if os.name != "nt":
        return None
    try:
        dll = c.WinDLL(str(Path(os.environ["SystemRoot"]) / "System32" / "nvml.dll"))
        handle = c.c_void_p()
        if not dll.nvmlInit_v2() and not dll.nvmlDeviceGetHandleByIndex_v2(
            0, c.byref(handle)
        ):
            return dll, handle
    except (OSError, AttributeError, KeyError):
        return None
    return None


def gpu_sample():
    device = _device()
    if not device:
        return {}
    dll, handle = device
    memory = (c.c_ulonglong * 3)()
    utilization = (c.c_uint * 2)()
    result = {}
    if not dll.nvmlDeviceGetMemoryInfo(handle, c.byref(memory)):
        result.update(
            free_vram_mib=memory[1] // 2**20, used_vram_mib=memory[2] // 2**20
        )
    if not dll.nvmlDeviceGetUtilizationRates(handle, c.byref(utilization)):
        result["gpu_percent"] = utilization[0]
    return result
