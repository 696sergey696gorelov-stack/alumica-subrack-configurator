"""Minimal MCP (JSON-RPC 2.0) protocol handler, stdlib only.

Implements initialize, ping, tools/list and tools/call. Works identically over
stdio and Streamable HTTP so agents can swap transports without changing the
canonical tool contract.
"""

from __future__ import annotations

import json
from typing import Any

from .dispatcher import Dispatcher

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "solidworks-skill", "version": "0.1.0"}


class McpHandler:
    def __init__(self, dispatcher: Dispatcher):
        self.dispatcher = dispatcher

    def handle_message(self, message: Any) -> dict[str, Any] | None:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return self.error(None, -32600, "Invalid JSON-RPC 2.0 request")
        msg_id = message.get("id")
        method = message.get("method")
        params = message.get("params") or {}
        if not isinstance(method, str):
            return self.error(msg_id, -32600, "Missing method")
        if msg_id is None:
            # Notification (e.g. notifications/initialized): no response.
            return None
        try:
            if method == "initialize":
                requested = params.get("protocolVersion")
                version = requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
                result: dict[str, Any] = {
                    "protocolVersion": version,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": SERVER_INFO,
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": self.dispatcher.contract.mcp_tools}
            elif method == "tools/call":
                name = params.get("name")
                arguments = params.get("arguments") or {}
                if not isinstance(name, str) or not isinstance(arguments, dict):
                    return self.error(msg_id, -32602, "tools/call requires name and object arguments")
                response = self.dispatcher.call(name, arguments)
                result = {
                    "content": [{"type": "text", "text": json.dumps(response, ensure_ascii=False, indent=2)}],
                    "structuredContent": response,
                    "isError": not response["ok"],
                }
            else:
                return self.error(msg_id, -32601, f"Method not found: {method}")
            return {"jsonrpc": "2.0", "id": msg_id, "result": result}
        except Exception as exc:
            return self.error(msg_id, -32603, f"Internal error: {exc}")

    def handle_text(self, text: str) -> list[dict[str, Any]]:
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            return [self.error(None, -32700, f"Parse error: {exc}")]
        items = payload if isinstance(payload, list) else [payload]
        return [r for item in items if (r := self.handle_message(item)) is not None]

    @staticmethod
    def error(msg_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}
