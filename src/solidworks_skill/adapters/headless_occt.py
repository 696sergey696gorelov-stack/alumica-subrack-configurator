"""Reserved headless adapter (not implemented).

Kept in the registry to make the adapter boundary explicit: a headless OCCT
writer can emit STEP/DXF, but must never present its output as a SolidWorks
native model. Use com_windows for SLDPRT/SLDASM/SLDDRW.
"""

from __future__ import annotations

from typing import Any

from ..errors import SkillError


class HeadlessOcctAdapter:
    name = "headless_occt"

    def readiness(self) -> dict[str, Any]:
        return {"available": False, "level": "not_implemented", "solidworks_version": None,
                "note": "Headless adapter is reserved; use com_windows or mock."}

    def execute(self, verb: str, args: dict[str, Any]) -> dict[str, Any]:
        raise SkillError("ADAPTER_NOT_IMPLEMENTED",
                         f"headless_occt does not implement {verb}",
                         "Use --adapter com_windows on licensed Windows, or --adapter mock for contract tests.")
