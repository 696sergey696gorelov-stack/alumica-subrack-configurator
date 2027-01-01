"""Windows diagnostic: verify SolidWorks COM readiness before connecting agents.

Run: python tools\com_probe.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from solidworks_skill.adapters.com_windows import DEFAULT_TEMPLATE_PREF  # noqa: E402


def probe() -> dict:
    out: dict = {"platform": sys.platform}
    if sys.platform != "win32":
        out["ok"] = False
        out["reason"] = "Windows required"
        return out
    try:
        import pythoncom
        import win32com.client
    except ImportError:
        out["ok"] = False
        out["reason"] = "pywin32 not installed; run: python -m pip install pywin32"
        return out

    pythoncom.CoInitialize()
    try:
        sw = win32com.client.Dispatch("SldWorks.Application")
    except Exception as exc:
        out["ok"] = False
        out["reason"] = f"Cannot attach to SolidWorks COM: {exc}"
        out["hint"] = "Launch licensed SolidWorks 2026 in an interactive Windows session."
        return out

    out["ok"] = True
    for attr in ("RevisionGet",):
        fn = getattr(sw, attr, None)
        if callable(fn):
            try:
                out["revision"] = str(fn())
            except Exception:
                pass
    templates = {}
    for kind, pref in DEFAULT_TEMPLATE_PREF.items():
        override = os.environ.get(f"SOLIDWORKS_TEMPLATE_{kind.upper()}")
        value = override
        source = "env" if override else "preference"
        if not value:
            try:
                value = str(sw.GetUserPreferenceStringValue(pref) or "")
            except Exception as exc:
                templates[kind] = {"error": str(exc)}
                continue
        templates[kind] = {"path": value, "exists": bool(value and Path(value).is_file()), "source": source}
    out["templates"] = templates
    out["templates_ready"] = all(t.get("exists") for t in templates.values())
    return out


if __name__ == "__main__":
    result = probe()
    print(json.dumps(result, indent=2, ensure_ascii=False))
    raise SystemExit(0 if result.get("ok") and result.get("templates_ready") else 1)
