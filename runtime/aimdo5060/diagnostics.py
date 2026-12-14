from __future__ import annotations

from dataclasses import asdict, dataclass
import os
import platform
import time
from typing import Any


@dataclass(frozen=True)
class DeviceSnapshot:
    timestamp: float
    platform: str
    cuda_available: bool
    device_name: str | None
    total_vram_mib: int | None
    free_vram_mib: int | None
    torch_allocated_mib: int | None
    torch_reserved_mib: int | None
    process_rss_mib: int | None
    system_available_ram_mib: int | None
    nvml_used_mib: int | None
    nvml_supported: bool
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _mib(value: int | float | None) -> int | None:
    return None if value is None else int(value / (1024 * 1024))


def snapshot() -> DeviceSnapshot:
    error = None
    cuda_available = False
    device_name = None
    total_vram = free_vram = allocated = reserved = None
    nvml_used = None
    nvml_supported = False
    try:
        import torch

        cuda_available = bool(torch.cuda.is_available())
        if cuda_available:
            index = torch.cuda.current_device()
            props = torch.cuda.get_device_properties(index)
            device_name = str(props.name)
            total_vram = _mib(props.total_memory)
            free, total = torch.cuda.mem_get_info(index)
            free_vram = _mib(free)
            total_vram = _mib(total)
            allocated = _mib(torch.cuda.memory_allocated(index))
            reserved = _mib(torch.cuda.memory_reserved(index))
    except Exception as exc:
        error = f"torch probe failed: {exc}"

    try:
        import psutil

        process_rss = _mib(psutil.Process(os.getpid()).memory_info().rss)
        system_available = _mib(psutil.virtual_memory().available)
    except Exception as exc:
        process_rss = system_available = None
        error = error or f"ram probe failed: {exc}"

    try:
        import pynvml

        pynvml.nvmlInit()
        handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        nvml_used = _mib(pynvml.nvmlDeviceGetMemoryInfo(handle).used)
        nvml_supported = True
    except Exception:
        pass

    return DeviceSnapshot(
        timestamp=time.time(),
        platform=platform.platform(),
        cuda_available=cuda_available,
        device_name=device_name,
        total_vram_mib=total_vram,
        free_vram_mib=free_vram,
        torch_allocated_mib=allocated,
        torch_reserved_mib=reserved,
        process_rss_mib=process_rss,
        system_available_ram_mib=system_available,
        nvml_used_mib=nvml_used,
        nvml_supported=nvml_supported,
        error=error,
    )
