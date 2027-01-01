"""Base interface for adapters.

Adapters implement canonical domain verbs; they never accept generated source code
or raw SolidWorks API calls from an agent.
"""

from __future__ import annotations

from typing import Any, Protocol


class Adapter(Protocol):
    name: str

    def readiness(self) -> dict[str, Any]:
        """Return runtime readiness information for sw.session.info."""
        ...

    def execute(self, verb: str, args: dict[str, Any]) -> dict[str, Any]:
        """Execute a validated canonical verb and return its data payload."""
        ...
