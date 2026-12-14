"""Opt-in heartbeat loaded inside the ComfyUI worker process."""
from __future__ import annotations
import os
if os.environ.get("AIMDO5060_HEARTBEAT"):
    try:
        from aimdo5060.metrics import MetricsWriter
        _writer = MetricsWriter(os.environ["AIMDO5060_HEARTBEAT"], 0.5)
        _writer.start()
    except Exception:
        _writer = None
