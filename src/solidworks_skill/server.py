"""Transports for the SolidWorks skill MCP server: stdio and Streamable HTTP."""

from __future__ import annotations

import hmac
import json
import sys
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .mcp import McpHandler


def serve_stdio(handler: McpHandler) -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        for response in handler.handle_text(line):
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()


def make_http_server(handler: McpHandler, host: str, port: int, token: str | None = None) -> ThreadingHTTPServer:
    state = {"session": None}

    class HTTPHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            sys.stderr.write("[solidworks-skill] " + (fmt % args) + "\n")

        def _authorized(self) -> bool:
            if not token:
                return True
            auth = self.headers.get("Authorization", "")
            return hmac.compare_digest(auth, f"Bearer {token}")

        def _send(self, status: int, body: bytes, content_type: str = "application/json; charset=utf-8",
                  extra_headers: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            for key, value in (extra_headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path == "/health":
                self._send(200, json.dumps({"status": "ok", "transport": "http",
                                            "contract_version": handler.dispatcher.contract.version}).encode())
            else:
                self._send(404, json.dumps({"error": "not_found"}).encode())

        def do_POST(self) -> None:
            if self.path not in ("/mcp", "/"):
                self._send(404, json.dumps({"error": "not_found"}).encode())
                return
            if not self._authorized():
                self._send(401, json.dumps({"error": "unauthorized"}).encode())
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send(400, json.dumps({"error": "bad_content_length"}).encode())
                return
            raw = self.rfile.read(length)
            responses = handler.handle_text(raw.decode("utf-8", errors="replace"))
            extra: dict[str, str] = {}
            if state["session"] and self.headers.get("Mcp-Session-Id") is None:
                extra["Mcp-Session-Id"] = state["session"]
            if not responses:
                self._send(202, b"", extra_headers=extra)
                return
            payload = responses[0] if len(responses) == 1 else responses
            if isinstance(payload, dict) and isinstance(payload.get("result"), dict):
                if "protocolVersion" in payload["result"]:
                    state["session"] = uuid.uuid4().hex
                    extra = {**extra, "Mcp-Session-Id": state["session"]}
            self._send(200, json.dumps(payload, ensure_ascii=False).encode("utf-8"), extra_headers=extra)

        def do_DELETE(self) -> None:
            self._send(204, b"")

    return ThreadingHTTPServer((host, port), HTTPHandler)


def serve_http(handler: McpHandler, host: str, port: int, token: str | None = None) -> None:
    server = make_http_server(handler, host, port, token)
    sys.stderr.write(f"[solidworks-skill] MCP Streamable HTTP listening on http://{host}:{port}/mcp\n")
    sys.stderr.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
