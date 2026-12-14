from __future__ import annotations

import json
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path

from aimdo5060.config import load_profile
from aimdo5060.control_server import ControlServer
from aimdo5060.guard import MemoryGuard


ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "profiles" / "rtx5060_8gb_h3_1k.toml"


class RuntimeTests(unittest.TestCase):
    def test_profile_and_comfy_args(self) -> None:
        profile = load_profile(PROFILE)
        self.assertEqual(profile.hard_limit_mib, 7168)
        self.assertIn("--reserve-vram", profile.comfy_args())
        self.assertNotIn("--cpu-clip", profile.comfy_args())

    def test_retry_plan_is_bounded(self) -> None:
        profile = load_profile(PROFILE)
        guard = MemoryGuard(profile)
        plan = guard.retry_plan(3, 256, 4, "test")
        self.assertGreaterEqual(plan.tile_size, 64)
        self.assertGreaterEqual(plan.temporal_chunk, 1)

    def test_control_endpoints(self) -> None:
        profile = load_profile(PROFILE)
        server = ControlServer(("127.0.0.1", 0), profile)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            connection.request("GET", "/v1/config")
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            payload = json.loads(response.read())
            self.assertEqual(payload["vram"]["hard_limit_mib"], 7168)
            connection.request("POST", "/v1/cancel")
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            self.assertTrue(server.cancel_requested)
            connection.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_ui_job_events_and_cors(self) -> None:
        profile = load_profile(PROFILE)
        server = ControlServer(("127.0.0.1", 0), profile)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            connection.request("OPTIONS", "/v1/jobs", headers={"Origin": "http://localhost:3000"})
            response = connection.getresponse()
            self.assertEqual(response.status, 204)
            self.assertEqual(response.getheader("Access-Control-Allow-Origin"), "http://localhost:3000")
            response.read()
            connection.request("OPTIONS", "/v1/jobs", headers={"Origin": "http://localhost.evil"})
            response = connection.getresponse()
            self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
            response.read()

            body = json.dumps({"prompt": "test"})
            connection.request("POST", "/v1/jobs", body=body, headers={"Content-Type": "application/json"})
            response = connection.getresponse()
            self.assertEqual(response.status, 202)
            job = json.loads(response.read())
            self.assertEqual(job["status"], "queued")

            connection.request("GET", "/v1/events?once=1")
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            self.assertIn("event: state", response.read().decode())
            connection.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
