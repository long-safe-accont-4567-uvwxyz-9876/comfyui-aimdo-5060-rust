from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .config import RuntimeProfile, load_profile
from .diagnostics import snapshot

LOGGER = logging.getLogger("aimdo5060.control")
MAX_BODY_BYTES = 1 << 20
ALLOWED_ORIGINS = {
    ("http", "localhost"),
    ("http", "127.0.0.1"),
    ("tauri", "localhost"),
    ("app", None),
}


class ControlState:
    """In-process state bridge for browser, desktop, and agent UIs."""

    def __init__(self, profile: RuntimeProfile):
        self.profile = profile
        self.profile_root = profile.path.parent.resolve()
        self.cancel_requested = False
        self.jobs: dict[str, dict[str, Any]] = {}
        self.lock = threading.RLock()

    def job_list(self) -> list[dict[str, Any]]:
        with self.lock:
            return [dict(job) for job in self.jobs.values()]

    def create_job(self, payload: dict[str, Any]) -> dict[str, Any]:
        job_id = str(payload.get("id") or uuid.uuid4().hex)
        now = time.time()
        job: dict[str, Any] = {"id": job_id, "status": "queued", "created_at": now, "updated_at": now}
        for key in ("prompt", "workflow", "profile", "metadata"):
            if key in payload:
                job[key] = payload[key]
        with self.lock:
            self.jobs[job_id] = job
        return dict(job)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self.lock:
            job = self.jobs.get(job_id)
            return dict(job) if job else None

    def cancel_job(self, job_id: str) -> dict[str, Any] | None:
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                return None
            job["status"] = "cancel_requested"
            job["updated_at"] = time.time()
            self.cancel_requested = True
            return dict(job)

    def switch_profile(self, requested: str) -> RuntimeProfile:
        candidate = Path(requested).expanduser()
        if not candidate.is_absolute():
            candidate = self.profile_root / candidate
        candidate = candidate.resolve()
        if candidate.parent != self.profile_root or candidate.suffix.lower() != ".toml":
            raise ValueError("profile must be a TOML file in the configured profiles directory")
        profile = load_profile(candidate)
        with self.lock:
            self.profile = profile
        return profile


class _Handler(BaseHTTPRequestHandler):
    server_version = "aimdo5060/0.2"

    @property
    def service(self) -> "ControlServer":
        return self.server.service  # type: ignore[attr-defined]

    def _cors(self) -> None:
        origin = self.headers.get("Origin", "")
        parsed = urlsplit(origin)
        if (parsed.scheme.lower(), parsed.hostname) in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict[str, Any]:
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("invalid Content-Length") from exc
        if size > MAX_BODY_BYTES:
            raise ValueError("request body is too large")
        raw = self.rfile.read(size) if size else b"{}"
        value = json.loads(raw.decode("utf-8"))
        if not isinstance(value, dict):
            raise ValueError("JSON object required")
        return value

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(HTTPStatus.NO_CONTENT)
        self._cors()
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        service = self.service
        parsed = urlsplit(self.path)
        path = parsed.path.rstrip("/") or "/"
        if path == "/v1/health":
            self._json(HTTPStatus.OK, {"ok": True, "service": "aimdo5060", "api_version": "v1", "metrics": snapshot().to_dict()})
        elif path == "/v1/metrics":
            self._json(HTTPStatus.OK, snapshot().to_dict())
        elif path == "/v1/config":
            self._json(HTTPStatus.OK, service.state.profile.values)
        elif path == "/v1/version":
            self._json(HTTPStatus.OK, {"service": "aimdo5060", "api_version": "v1", "runtime": "0.2"})
        elif path == "/v1/jobs":
            self._json(HTTPStatus.OK, {"jobs": service.state.job_list()})
        elif path.startswith("/v1/jobs/"):
            job_id = path.removeprefix("/v1/jobs/")
            job = service.state.get_job(job_id)
            self._json(HTTPStatus.OK if job else HTTPStatus.NOT_FOUND, job or {"error": "job_not_found"})
        elif path == "/v1/events":
            self._events(parse_qs(parsed.query))
        else:
            self._json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

    def _events(self, query: dict[str, list[str]]) -> None:
        once = query.get("once", ["0"])[0] == "1"
        chunks: list[str] = []
        for index in range(1 if once else 5):
            payload = {"type": "state", "metrics": snapshot().to_dict(), "jobs": self.service.state.job_list()}
            chunks.append("event: state\ndata: " + json.dumps(payload, ensure_ascii=False) + "\n\n")
            if not once and index < 4:
                time.sleep(1)
        body = "".join(chunks).encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802
        service = self.service
        path = urlsplit(self.path).path.rstrip("/") or "/"
        try:
            payload = self._body()
        except (ValueError, json.JSONDecodeError) as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        if path == "/v1/cancel":
            service.state.cancel_requested = True
            service.cancel_requested = True
            self._json(HTTPStatus.OK, {"ok": True, "cancel_requested": True})
        elif path == "/v1/jobs":
            self._json(HTTPStatus.ACCEPTED, service.state.create_job(payload))
        elif path.startswith("/v1/jobs/") and path.endswith("/cancel"):
            job_id = path.removeprefix("/v1/jobs/").removesuffix("/cancel")
            job = service.state.cancel_job(job_id)
            self._json(HTTPStatus.OK if job else HTTPStatus.NOT_FOUND, job or {"error": "job_not_found"})
        elif path == "/v1/profile":
            try:
                profile = service.state.switch_profile(str(payload.get("path", "")))
            except (ValueError, OSError) as exc:
                self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            else:
                self._json(HTTPStatus.OK, {"ok": True, "path": str(profile.path), "config": profile.values})
        else:
            self._json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

    def log_message(self, fmt: str, *args: Any) -> None:
        LOGGER.info("%s - %s", self.address_string(), fmt % args)


class ControlServer(ThreadingHTTPServer):
    def __init__(self, address: tuple[str, int], profile: RuntimeProfile):
        super().__init__(address, _Handler)
        self.state = ControlState(profile)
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
