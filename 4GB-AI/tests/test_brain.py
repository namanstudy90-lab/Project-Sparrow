"""Tests for the Brain client against a mock OpenAI-compatible server."""

import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sparrow.brain import Brain, BrainError  # noqa: E402
from sparrow.config import BrainConfig  # noqa: E402


class _MockHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers["Content-Length"])
        body = json.loads(self.rfile.read(length))
        if self.path.endswith("/chat/completions"):
            response = {
                "model": body.get("model", "mock"),
                "choices": [{"message": {"content": "mock reply"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 3},
            }
        else:
            response = {"error": "not found"}
        data = json.dumps(response).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        data = json.dumps({"models": []}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class TestBrain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _MockHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def _brain(self) -> Brain:
        return Brain(BrainConfig(endpoint=f"http://127.0.0.1:{self.port}/v1",
                                 timeout=10.0))

    def test_ping(self):
        self.assertTrue(self._brain().ping())

    def test_chat(self):
        result = self._brain().chat([{"role": "user", "content": "hi"}])
        self.assertEqual(result.text, "mock reply")
        self.assertEqual(result.completion_tokens, 3)
        self.assertGreater(result.seconds, 0)

    def test_brain_error_when_server_down(self):
        brain = Brain(BrainConfig(endpoint="http://127.0.0.1:1/v1", timeout=2.0))
        with self.assertRaises(BrainError):
            brain.chat([{"role": "user", "content": "hi"}])

    def test_brain_error_on_malformed(self):
        class _BrokenHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                data = b"this is not json"
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        broken = ThreadingHTTPServer(("127.0.0.1", 0), _BrokenHandler)
        thread = threading.Thread(target=broken.serve_forever, daemon=True)
        thread.start()
        try:
            brain = Brain(BrainConfig(
                endpoint=f"http://127.0.0.1:{broken.server_address[1]}/v1",
                timeout=5.0))
            with self.assertRaises(BrainError):
                brain.chat([{"role": "user", "content": "x"}])
        finally:
            broken.shutdown()
            broken.server_close()


if __name__ == "__main__":
    unittest.main()