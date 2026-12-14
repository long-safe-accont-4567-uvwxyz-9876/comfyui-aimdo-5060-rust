from __future__ import annotations

import argparse
import logging
from pathlib import Path

from .metrics import MetricsWriter


def main() -> None:
    parser = argparse.ArgumentParser(description="Write local GPU/RAM heartbeat metrics")
    parser.add_argument("--path", default="logs/heartbeat.json")
    parser.add_argument("--interval", type=float, default=0.5)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    writer = MetricsWriter(Path(args.path), args.interval)
    writer.start()
    try:
        assert writer._thread is not None
        writer._thread.join()
    except KeyboardInterrupt:
        writer.stop()


if __name__ == "__main__":
    main()
