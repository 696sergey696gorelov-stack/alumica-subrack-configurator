"""Canonical verb dispatcher: validates, checks capability level, routes to adapter."""

from __future__ import annotations

from typing import Any

from .adapters.base import Adapter
from .contract import Contract
from .errors import SkillError


class Dispatcher:
    def __init__(self, contract: Contract, adapter: Adapter, transport: str = "stdio"):
        self.contract = contract
        self.adapter = adapter
        self.transport = transport

    def call(self, verb: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        args = args or {}
        try:
            data = self._execute(verb, args)
            return {
                "ok": True,
                "verb": verb,
                "adapter": self.adapter.name,
                "contract_version": self.contract.version,
                "level": self.contract.level_for(verb, self.adapter.name),
                "data": data,
            }
        except SkillError as exc:
            return {
                "ok": False,
                "verb": verb,
                "adapter": self.adapter.name,
                "contract_version": self.contract.version,
                "error": exc.as_dict(),
            }
        except Exception as exc:  # unexpected failure still yields a structured contract response
            return {
                "ok": False,
                "verb": verb,
                "adapter": self.adapter.name,
                "contract_version": self.contract.version,
                "error": {"code": "INTERNAL_ERROR", "message": str(exc)},
            }

    def _execute(self, verb: str, args: dict[str, Any]) -> dict[str, Any]:
        self.contract.validate_input(verb, args)
        level = self.contract.level_for(verb, self.adapter.name)
        if level in ("reference_only", "not_implemented"):
            raise SkillError("VERB_UNAVAILABLE",
                             f"{verb} is '{level}' on adapter '{self.adapter.name}'",
                             "Check sw.session.info for supported verbs, or use --adapter com_windows.")

        if verb == "sw.session.info":
            return {
                **self.adapter.readiness(),
                "adapter": self.adapter.name,
                "transport": self.transport,
                "contract_version": self.contract.version,
                "skill_version": self.contract.capabilities.get("skill_version"),
                "transports_available": list(self.contract.capabilities.get("transports", {})),
                "limits": self.contract.capabilities.get("limits", {}),
                "verb_levels": {v: self.contract.level_for(v, self.adapter.name) for v in sorted(self.contract.tools)},
            }

        if verb == "sw.job.run":
            return self._run_job(args)

        return self.adapter.execute(verb, args)

    def _run_job(self, args: dict[str, Any]) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        stop_on_error = args.get("stop_on_error", True)
        for i, step in enumerate(args["steps"]):
            verb = step["verb"]
            if verb == "sw.job.run":
                raise SkillError("NESTED_JOB", "sw.job.run cannot be nested",
                                 "Flatten the steps into a single ordered list.")
            response = self.call(verb, step.get("args", {}))
            results.append({"index": i, "label": step.get("label"), "verb": verb, "response": response})
            if not response["ok"] and stop_on_error:
                return {"steps": results, "completed": i + 1, "failed": True}
        return {"steps": results, "completed": len(results), "failed": any(not r["response"]["ok"] for r in results)}
