"""Answers like generativelanguage.googleapis.com would, from this process. It follows two rules
of the real one that are easy to break: a bad key is a 400, and a tool call must come back with
its signature. It says nothing about how good a real model is.

    python tests/fake_gemini.py PORT     # to click through the app without a real key
"""

from __future__ import annotations

import base64
import json
import sys
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any

GOOD_KEY = "test-gemini-key-that-works"
SIGNATURE = base64.b64encode(b"signed by the model").decode()
Part = dict[str, Any]


def call(name: str, args: dict[str, Any]) -> Part:
    return {"functionCall": {"name": name, "args": args}, "thoughtSignature": SIGNATURE}


def simple(body: dict[str, Any]) -> list[Part]:
    """Sorts every message under "menu", searches once and then says something."""
    if "responseJsonSchema" in body["generationConfig"]:
        return [{"text": json.dumps({"skill": "menu", "language": "en", "allergen": False})}]
    if any("functionResponse" in p for p in body["contents"][-1]["parts"]):
        return [{"text": "We have something "}, {"text": "with paneer."}]
    return [call("search_menu", {"query": "paneer"})]


class FakeGemini:
    def __init__(self, port: int = 0) -> None:
        self.asked: list[tuple[str, dict[str, Any]]] = []
        self.status = 200
        self.busy: set[str] = set()  # models that answer 503
        self.finish = "STOP"
        self.answer: Callable[[dict[str, Any]], list[Part]] = simple
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _send(self, status: int, body: bytes, kind: str = "application/json") -> None:
                self.send_response(status)
                self.send_header("content-type", kind)
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _refuse(self, status: int, why: str) -> None:
                error = {"code": status, "message": why, "status": "INVALID_ARGUMENT"}
                self._send(status, json.dumps({"error": error}).encode())

            def _stopped(self) -> bool:
                if outer.status != 200:
                    self._refuse(outer.status, "told to fail")
                elif self.headers["x-goog-api-key"] != GOOD_KEY:
                    self._refuse(400, "API key not valid. Please pass a valid API key.")
                else:
                    return False
                return True

            def do_GET(self) -> None:
                if not self._stopped():
                    self._send(200, b"{}")

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                outer.asked.append((self.path, body))
                if self._stopped():
                    return
                if any(f"/{model}:" in self.path for model in outer.busy):
                    return self._refuse(503, "This model is currently experiencing high demand.")
                parts = [p for c in body["contents"] for p in c["parts"]]
                if any("functionCall" in p and not p.get("thoughtSignature") for p in parts):
                    return self._refuse(400, "Function call is missing a thought_signature")
                answer = outer.answer(body)
                chunks: list[dict[str, Any]] = [
                    {"candidates": [{"content": {"role": "model", "parts": [p]}, "index": 0}]}
                    for p in answer
                ]
                chunks[-1]["candidates"][0]["finishReason"] = outer.finish
                chunks[-1]["usageMetadata"] = {
                    "promptTokenCount": 50,
                    "candidatesTokenCount": 9,
                    "thoughtsTokenCount": 30,
                    "totalTokenCount": 89,
                }
                text = "".join(f"data: {json.dumps(c)}\r\n\r\n" for c in chunks)
                self._send(200, text.encode(), "text/event-stream")

            def log_message(self, *_: Any) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def start(self) -> None:
        Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


if __name__ == "__main__":
    FakeGemini(int(sys.argv[1])).server.serve_forever()
