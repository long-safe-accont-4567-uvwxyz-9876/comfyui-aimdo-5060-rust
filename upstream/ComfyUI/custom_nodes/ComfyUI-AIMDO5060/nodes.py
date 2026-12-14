from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# The node lives at <kit>/upstream/ComfyUI/custom_nodes/... . Keep the
# integration outside ComfyUI's core and resolve the kit root explicitly.
_ROOT = Path(__file__).resolve().parents[4]
_RUNTIME = _ROOT / "runtime"
if _RUNTIME.is_dir() and str(_RUNTIME) not in sys.path:
    sys.path.insert(0, str(_RUNTIME))
try:
    from aimdo5060.config import load_profile
    from aimdo5060.diagnostics import snapshot
except Exception:
    load_profile = None
    snapshot = None


def _profile_path() -> Path:
    return Path(os.environ.get("AIMDO5060_PROFILE", str(_ROOT / "profiles" / "rtx5060_8gb_h3_stream_safe.toml")))


def _profile():
    if load_profile is None:
        return None
    path = _profile_path()
    return load_profile(path) if path.is_file() else None


def _metrics():
    return snapshot().to_dict() if snapshot is not None else {"error": "aimdo5060 runtime unavailable"}


def _register_routes():
    try:
        from aiohttp import web
        from server import PromptServer
    except Exception:
        return
    routes = PromptServer.instance.routes

    @routes.get("/aimdo5060/metrics")
    async def metrics(request):
        return web.json_response(_metrics())

    @routes.get("/aimdo5060/config")
    async def config(request):
        profile = _profile()
        return web.json_response(profile.values if profile else {"error": "profile_not_found"})


_register_routes()


class AIMDO5060MemoryStatus:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"refresh": ("INT", {"default": 0, "min": 0, "max": 1000000})}}

    RETURN_TYPES = ("STRING", "INT", "INT", "BOOLEAN")
    RETURN_NAMES = ("status_json", "free_vram_mib", "process_rss_mib", "safe")
    FUNCTION = "status"
    CATEGORY = "AIMDO5060/Memory"

    def status(self, refresh=0):
        values = _metrics()
        free = int(values.get("free_vram_mib") or 0)
        rss = int(values.get("process_rss_mib") or 0)
        profile = _profile()
        reserve = profile.emergency_reserve_mib if profile else 768
        max_rss = int(profile.max_rss_gib * 1024) if profile else 34816
        safe = (free == 0 or free >= reserve) and (rss == 0 or rss <= max_rss)
        return json.dumps(values, ensure_ascii=False, sort_keys=True), free, rss, safe


class AIMDO5060AdaptiveVideoPlan:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "width": ("INT", {"default": 448, "min": 64, "max": 4096, "step": 8}),
            "height": ("INT", {"default": 256, "min": 64, "max": 4096, "step": 8}),
            "frames": ("INT", {"default": 49, "min": 1, "max": 4096}),
            "tile_size": ("INT", {"default": 192, "min": 64, "max": 1024, "step": 8}),
            "temporal_chunk": ("INT", {"default": 2, "min": 1, "max": 64}),
        }}

    RETURN_TYPES = ("INT", "INT", "INT", "INT", "STRING")
    RETURN_NAMES = ("width", "height", "frames", "temporal_chunk", "plan_json")
    FUNCTION = "plan"
    CATEGORY = "AIMDO5060/Video"

    def plan(self, width, height, frames, tile_size, temporal_chunk):
        values = _metrics()
        free = int(values.get("free_vram_mib") or 0)
        profile = _profile()
        hard_limit = profile.hard_limit_mib if profile else 7168
        emergency = profile.emergency_reserve_mib if profile else 768
        scale = 1.0 if free == 0 else min(1.0, max(0.25, (free - emergency) / max(1, hard_limit - emergency)))
        planned_tile = max(64, int(tile_size * scale) // 8 * 8)
        planned_chunk = max(1, int(temporal_chunk * max(0.5, scale)))
        result = {"width": width, "height": height, "frames": frames, "tile_size": planned_tile,
                  "temporal_chunk": planned_chunk, "free_vram_mib": free, "hard_limit_mib": hard_limit}
        return width, height, frames, planned_chunk, json.dumps(result, sort_keys=True)


class AIMDO5060FlushAllocator:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"confirm": ("BOOLEAN", {"default": True})}}

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("result",)
    FUNCTION = "flush"
    CATEGORY = "AIMDO5060/Memory"

    def flush(self, confirm=True):
        if not confirm:
            return ("skipped",)
        try:
            import gc
            import torch
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.synchronize()
                torch.cuda.empty_cache()
            return ("torch allocator flushed, aimdo VMM pages unchanged",)
        except Exception as exc:
            return (f"flush failed: {exc}",)


NODE_CLASS_MAPPINGS = {
    "AIMDO5060MemoryStatus": AIMDO5060MemoryStatus,
    "AIMDO5060AdaptiveVideoPlan": AIMDO5060AdaptiveVideoPlan,
    "AIMDO5060FlushAllocator": AIMDO5060FlushAllocator,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "AIMDO5060MemoryStatus": "AIMDO5060 Memory Status",
    "AIMDO5060AdaptiveVideoPlan": "AIMDO5060 Adaptive Video Plan",
    "AIMDO5060FlushAllocator": "AIMDO5060 Flush Torch Allocator",
}
WEB_DIRECTORY = "./web"
