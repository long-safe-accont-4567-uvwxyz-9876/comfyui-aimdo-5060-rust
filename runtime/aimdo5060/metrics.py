from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from .diagnostics import snapshot


class MetricsWriter:
    def __init__(self, path: str | Path, interval_s: float = 0.5):
        self.path = Path(path)
        self.interval_s = interval_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._thread = threading.Thread(target=self._run, name="aimdo5060-metrics", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)

    def _run(self) -> None:
        while not self._stop.is_set():
            payload: dict[str, Any] = snapshot().to_dict()
            payload["heartbeat"] = time.time()
            temp = self.path.with_suffix(self.path.suffix + ".tmp")
            temp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            temp.replace(self.path)
            self._stop.wait(self.interval_s)
