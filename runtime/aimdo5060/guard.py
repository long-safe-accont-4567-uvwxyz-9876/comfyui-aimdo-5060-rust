from __future__ import annotations

from dataclasses import dataclass
import gc
import logging
import math
import time
from typing import Callable, TypeVar

from .config import RuntimeProfile
from .diagnostics import DeviceSnapshot, snapshot

LOGGER = logging.getLogger("aimdo5060.guard")
T = TypeVar("T")


@dataclass(frozen=True)
class RetryPlan:
    attempt: int
    tile_size: int
    temporal_chunk: int
    reason: str


class MemoryGuard:
    """Admission checks and bounded OOM recovery around a single generation job.

    It deliberately does not catch arbitrary CUDA exceptions as recoverable. An illegal
    access can poison a CUDA context, so the Rust supervisor must restart the worker.
    """

    def __init__(self, profile: RuntimeProfile):
        self.profile = profile
        self.last_snapshot: DeviceSnapshot | None = None
        self.retry_count = 0

    def sample(self) -> DeviceSnapshot:
        self.last_snapshot = snapshot()
        return self.last_snapshot

    def admission_ok(self) -> tuple[bool, str]:
        current = self.sample()
        if current.free_vram_mib is not None and current.free_vram_mib < self.profile.emergency_reserve_mib:
            return False, f"free VRAM below emergency reserve ({current.free_vram_mib} MiB)"
        if current.process_rss_mib is not None and current.process_rss_mib > self.profile.max_rss_gib * 1024:
            return False, f"process RSS above profile cap ({current.process_rss_mib} MiB)"
        return True, "ok"

    def prepare_run(self) -> DeviceSnapshot:
        # Flush only the PyTorch caching allocator. aimdo VBAR pages are managed by aimdo.
        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.synchronize()
                torch.cuda.empty_cache()
        except Exception as exc:
            LOGGER.debug("allocator flush skipped: %s", exc)
        return self.sample()

    def retry_plan(self, attempt: int, tile_size: int, temporal_chunk: int, reason: str) -> RetryPlan:
        factor = float(self.profile.get("recovery", "reduce_tile_factor", 0.75))
        chunk_factor = float(self.profile.get("recovery", "reduce_chunk_factor", 0.75))
        return RetryPlan(
            attempt=attempt,
            tile_size=max(64, int(math.floor(tile_size * (factor**attempt) / 8) * 8)),
            temporal_chunk=max(1, int(math.floor(temporal_chunk * (chunk_factor**attempt)))),
            reason=reason,
        )

    def run_with_oom_retry(self, operation: Callable[[RetryPlan], T], *, tile_size: int, temporal_chunk: int) -> T:
        max_retries = int(self.profile.get("recovery", "max_retries", 3))
        for attempt in range(max_retries + 1):
            plan = self.retry_plan(attempt, tile_size, temporal_chunk, "initial" if attempt == 0 else "cuda_oom")
            try:
                ok, reason = self.admission_ok()
                if not ok:
                    raise RuntimeError(reason)
                self.retry_count = attempt
                return operation(plan)
            except RuntimeError as exc:
                if "out of memory" not in str(exc).lower() and "cuda oom" not in str(exc).lower():
                    raise
                LOGGER.warning("CUDA OOM on attempt %d, retrying with tile=%d chunk=%d", attempt, plan.tile_size, plan.temporal_chunk)
                self.prepare_run()
                if attempt >= max_retries:
                    raise
                time.sleep(float(self.profile.get("recovery", "retry_backoff_ms", 250)) / 1000)
        raise AssertionError("unreachable")
