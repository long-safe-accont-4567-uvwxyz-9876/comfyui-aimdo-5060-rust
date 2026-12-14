from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import os
import tomllib
from typing import Any


@dataclass(frozen=True)
class RuntimeProfile:
    path: Path
    values: dict[str, Any]

    def get(self, section: str, key: str, default: Any = None) -> Any:
        value = self.values.get(section, {})
        if isinstance(value, dict):
            return value.get(key, default)
        return default

    @property
    def hard_limit_mib(self) -> int:
        return int(self.get("vram", "hard_limit_mib", 7168))

    @property
    def emergency_reserve_mib(self) -> int:
        return int(self.get("vram", "emergency_reserve_mib", 768))

    @property
    def headroom_mib(self) -> int:
        return int(self.get("vram", "headroom_mib", 896))

    @property
    def max_rss_gib(self) -> float:
        return float(self.get("ram", "max_rss_gib", 34))

    def comfy_args(self) -> list[str]:
        args: list[str] = []
        reserve = self.get("comfy", "reserve_vram_gib", None)
        if reserve is not None:
            args += ["--reserve-vram", str(reserve)]
        extra = self.get("comfy", "vram_headroom_gib", None)
        if extra is not None:
            args += ["--vram-headroom", str(extra)]
        if self.get("comfy", "cpu_vae", True):
            args.append("--cpu-vae")
        if self.get("comfy", "force_fp16", True):
            args.append("--force-fp16")
        if self.get("comfy", "cache_ram", True):
            args += ["--cache-ram", str(self.get("ram", "active_cache_gib", 6)), str(self.get("ram", "inactive_cache_gib", 12))]
        return args


def load_profile(path: str | os.PathLike[str]) -> RuntimeProfile:
    profile_path = Path(path).expanduser().resolve()
    with profile_path.open("rb") as handle:
        values = tomllib.load(handle)
    return RuntimeProfile(profile_path, values)
