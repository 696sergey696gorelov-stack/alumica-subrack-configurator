"""CLI entry point: python -m solidworks_skill [--transport stdio|http] ..."""

from __future__ import annotations

import argparse
import json
import os
import sys

from .adapters.com_windows import ComWindowsAdapter
from .adapters.headless_occt import HeadlessOcctAdapter
from .adapters.mock import MockAdapter
from .contract import Contract
from .dispatcher import Dispatcher
from .mcp import McpHandler
from .server import serve_http, serve_stdio


def build_dispatcher(adapter_name: str, transport: str, root=None, enabled_packs=None) -> Dispatcher:
    contract = Contract(root, enabled_packs=enabled_packs)
    if adapter_name == "mock":
        adapter = MockAdapter()
    elif adapter_name == "com_windows":
        adapter = ComWindowsAdapter()
    elif adapter_name == "headless_occt":
        adapter = HeadlessOcctAdapter()
    else:
        raise ValueError(f"Unknown adapter: {adapter_name}")
    return Dispatcher(contract, adapter, transport=transport)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SolidWorks skill MCP server")
    parser.add_argument("--transport", choices=("stdio", "http"), default="stdio",
                        help="stdio for local agents, http for bridge-only agents")
    parser.add_argument("--adapter", choices=("com_windows", "mock", "headless_occt"), default="com_windows")
    parser.add_argument("--host", default="127.0.0.1", help="HTTP bind host (default loopback only)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--token", default=os.environ.get("SOLIDWORKS_SKILL_TOKEN"),
                        help="Bearer token for HTTP (required when host is not loopback)")
    parser.add_argument("--root", default=None, help="Override contract root directory")
    parser.add_argument("--check", action="store_true", help="Print readiness JSON and exit")
    args = parser.parse_args(argv)

    if args.transport == "http" and args.host not in ("127.0.0.1", "localhost", "::1") and not args.token:
        parser.error("--token (or SOLIDWORKS_SKILL_TOKEN) is required when binding beyond loopback")

    dispatcher = build_dispatcher(args.adapter, args.transport, args.root)
    if args.check:
        print(json.dumps(dispatcher.call("sw.session.info"), ensure_ascii=False, indent=2))
        return 0

    handler = McpHandler(dispatcher)
    if args.transport == "stdio":
        serve_stdio(handler)
    else:
        serve_http(handler, args.host, args.port, args.token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
