from __future__ import annotations

import json
import logging
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .config import RuntimeProfile, load_profile
from .diagnostics import snapshot

LOGGER = logging.getLogger("aimdo5060.control")


class _Handler(BaseHTTPRequestHandler):
    server_version = "aimdo5060/0.1"

    def _json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        service: ControlServer = self.server.service  # type: ignore[attr-defined]
        if self.path == "/v1/health":
            self._json(HTTPStatus.OK, {"ok": True, "service": "aimdo5060", "metrics": snapshot().to_dict()})
        elif self.path == "/v1/metrics":
            self._json(HTTPStatus.OK, snapshot().to_dict())
        elif self.path == "/v1/config":
            self._json(HTTPStatus.OK, service.profile.values)
        else:
            self._json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        service: ControlServer = self.server.service  # type: ignore[attr-defined]
        if self.path != "/v1/cancel":
            self._json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
            return
        service.cancel_requested = True
        self._json(HTTPStatus.OK, {"ok": True, "cancel_requested": True})

    def log_message(self, fmt: str, *args: Any) -> None:
        LOGGER.info("%s - %s", self.address_string(), fmt % args)


class ControlServer(ThreadingHTTPServer):
    def __init__(self, address: tuple[str, int], profile: RuntimeProfile):
        super().__init__(address, _Handler)
        self.profile = profile
        self.cancel_requested = False
        self.service = self


def serve(profile_path: str | Path, host: str = "127.0.0.1", port: int = 8189) -> None:
    profile = load_profile(profile_path)
    server = ControlServer((host, port), profile)
    LOGGER.info("control API listening on http://%s:%d", host, port)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Local-only aimdo5060 control API")
    parser.add_argument("--profile", required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8189)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    serve(args.profile, args.host, args.port)
