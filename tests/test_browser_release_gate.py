"""Release gate: real Chromium, HTTP and PHOENIX; no network vendor, no mocks."""
import hashlib
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from app.local_browser_sessions import BrowserSessions
from app.local_web_mcp import http_read, read_page
from app.phoenix_receipts import append_receipt, verify_receipts


class Fixture(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/broken":
            body = b"short"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", "40")
        elif self.path == "/missing":
            body = b"missing"
            self.send_response(404)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
        else:
            body = (b"<html><body>NEXT</body></html>" if self.path == "/next" else
                    b'<html><body>START<a href="/next">next</a>'
                    b'<a href="https://outside.invalid/">outside</a>'
                    b'<script>document.body.append(" JS-REAL")</script></body></html>')
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class ReleaseGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.dict(os.environ, {
            "MATVERSE_WEB_ORIGINS": self.url,
            "MATVERSE_ENABLE_CHROMIUM": "1",
            "MATVERSE_BROWSER_PERSISTENT": "0",
            "MATVERSE_BROWSER_HEADLESS": "1",
            "MATVERSE_PHOENIX_RECEIPTS_DIR": self.temp.name,
            "MATVERSE_PHOENIX_CAPTURE_BODY": "0",
        })
        env.start()
        self.addCleanup(env.stop)

    def test_real_chromium_lifecycle_and_snapshot_binding(self):
        self.assertIn("JS-REAL", read_page({"url": self.url})["text"])
        runtime = BrowserSessions()
        self.addCleanup(runtime.shutdown)
        opened = runtime.open({"url": self.url})
        sid = opened["session_id"]
        self.assertIn("JS-REAL", opened["text"])
        snap = runtime.snapshot({"session_id": sid})
        self.assertEqual([x["index"] for x in snap["links"]], [0])
        with self.assertRaises(ValueError):
            runtime.follow_link({"session_id": sid, "link_index": 1})
        # Modify the fixture DOM after snapshot; the observed URL must prevail.
        runtime._sessions[sid]["page"].locator("a").first.evaluate(
            "(a) => a.setAttribute('href', '/missing')"
        )
        followed = runtime.follow_link({"session_id": sid, "link_index": 0})
        self.assertIn("NEXT", followed["text"])
        self.assertTrue(runtime.navigate({"session_id": sid, "url": self.url})["status"] == 200)
        with self.assertRaises(ValueError):
            runtime.navigate({"session_id": sid, "url": self.url + "/missing"})
        self.assertTrue(runtime.close({"session_id": sid})["closed"])
        self.assertTrue(verify_receipts()["valid"])

    def test_http_truncated_body_and_status(self):
        self.assertTrue(http_read({"url": self.url})["http_ok"])
        self.assertFalse(http_read({"url": self.url + "/missing"})["http_ok"])
        with self.assertRaises(ValueError):
            http_read({"url": self.url + "/broken"})

    def test_receipt_detects_missing_or_corrupted_object(self):
        raw = b"fixture object"
        with patch.dict(os.environ, {"MATVERSE_PHOENIX_CAPTURE_BODY": "1"}):
            receipt = append_receipt({"response": {"body_sha256": hashlib.sha256(raw).hexdigest()}}, raw_body=raw)
        self.assertTrue(verify_receipts()["valid"])
        Path(receipt["object_ref"]).write_bytes(b"corrupted")
        self.assertFalse(verify_receipts()["valid"])
        with self.assertRaises(ValueError):
            append_receipt({"source": "must refuse"})

    def test_receipt_rejects_incomplete_final_line(self):
        append_receipt({"source": "fixture"})
        path = Path(self.temp.name) / "web_receipts.jsonl"
        path.write_bytes(path.read_bytes().rstrip(b"\n"))
        self.assertFalse(verify_receipts()["valid"])


if __name__ == "__main__":
    unittest.main()
