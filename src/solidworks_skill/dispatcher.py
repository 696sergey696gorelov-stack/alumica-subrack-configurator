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
                "exposed_packs": sorted(self.contract.exposed_packs),
                "packs": {name: {"always_exposed": bool(pack.get("always_exposed")),
                                 "description": pack.get("description"),
                                 "verb_count": len(pack.get("verbs") or [])}
                          for name, pack in self.contract.packs.items()},
                "registry": {k: v for k, v in (self.contract.capabilities.get("registry") or {}).items()
                             if k in ("source_repositories", "declared_tools", "unique_raw_names", "policy")},
                "verb_levels": {v: self.contract.level_for(v, self.adapter.name) for v in sorted(self.contract.tools)},
            }

        if verb == "sw.capabilities.query":
            return self._query_capabilities(args)

        if verb == "sw.job.run":
            return self._run_job(args)

        return self.adapter.execute(verb, args)

    def _query_capabilities(self, args: dict[str, Any]) -> dict[str, Any]:
        c = self.contract
        q = (args.get("query") or "").lower()
        domain = args.get("domain")
        pack = args.get("pack")
        level = args.get("level")
        limit = args.get("limit", 50)

        canonical = []
        for name, spec in sorted(c.tools.items()):
            verb_pack = c.pack_for(name)
            verb_level = c.level_for(name, self.adapter.name)
            if q and q not in name.lower() and q not in str(spec["description"]).lower():
                continue
            if pack and verb_pack != pack:
                continue
            if level and verb_level != level:
                continue
            if domain and domain not in str(spec["description"]).lower() and domain not in name.lower():
                continue
            canonical.append({
                "verb": name, "pack": verb_pack, "exposed": c.is_exposed(name),
                "level": verb_level, "description": spec["description"],
                "inputSchema": spec["inputSchema"],
            })

        registry_matches: list[dict[str, Any]] = []
        total_matches = 0
        if args.get("include_registry", True) and c.registry:
            tool_domains = c.domains.get("tool_domains", {})
            tool_repos = c.domains.get("tool_repos", {})
            domains = c.domains.get("domains", {})
            for repo, meta in sorted(c.registry.get("repositories", {}).items()):
                for tool in meta.get("tools", []):
                    d = tool_domains.get(tool, "other")
                    if q and q not in tool.lower() and q not in repo.lower() and q not in d:
                        continue
                    if domain and d != domain:
                        continue
                    total_matches += 1
                    if len(registry_matches) < limit:
                        registry_matches.append({
                            "repo": repo, "tool": tool, "domain": d,
                            "license": meta.get("license"),
                            "shared_with": [r for r in tool_repos.get(tool, []) if r != repo],
                        })
        return {
            "adapter": self.adapter.name,
            "exposed_packs": sorted(c.exposed_packs),
            "packs": [
                {"name": name, "always_exposed": bool(data.get("always_exposed")),
                 "description": data.get("description"), "verb_count": len(data.get("verbs") or [])}
                for name, data in c.packs.items()
            ],
            "domains": sorted(c.domains.get("domains", {})),
            "canonical": canonical[:limit],
            "canonical_match_count": len(canonical),
            "registry": {
                "total_declared": c.registry.get("total_declared", 0),
                "unique_raw_names": c.registry.get("unique_raw_names", 0),
                "match_count": total_matches,
                "matches": registry_matches,
            },
        }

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
