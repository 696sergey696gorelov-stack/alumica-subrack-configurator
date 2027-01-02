"""Loads capabilities.yaml + contracts/tools.json and validates requests."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from .errors import SkillError
from .yaml_lite import loads as load_yaml

ROOT = Path(__file__).resolve().parents[2]
LEVELS = ("verified", "pilot", "reference_only", "not_implemented")


class Contract:
    def __init__(self, root: Path | None = None, enabled_packs: list[str] | None = None):
        candidates = [
            root,
            ROOT,
            Path(sys.prefix) / "solidworks_skill_contract",
        ]
        chosen = None
        for candidate in candidates:
            if candidate is None:
                continue
            if (candidate / "capabilities.yaml").is_file():
                chosen = candidate
                break
        if chosen is None:
            raise FileNotFoundError("capabilities.yaml not found in repo root or installed contract directory")
        self.root = chosen
        caps_path = chosen / "capabilities.yaml"
        tools_path = chosen / "contracts" / "tools.json"
        if not tools_path.is_file():
            tools_path = chosen / "tools.json"
        self.capabilities: dict[str, Any] = load_yaml(caps_path.read_text(encoding="utf-8"))
        self.spec: dict[str, Any] = json.loads(tools_path.read_text(encoding="utf-8"))
        self.tools: dict[str, Any] = self.spec["tools"]
        self.version: str = str(self.capabilities["contract_version"])
        self.packs: dict[str, Any] = self.capabilities.get("packs") or {}
        self.verb_packs: dict[str, str] = {}
        for pack_name, pack in self.packs.items():
            for verb in pack.get("verbs") or []:
                self.verb_packs[verb] = pack_name
        env_packs = [p.strip() for p in os.environ.get("SOLIDWORKS_SKILL_PACKS", "").split(",") if p.strip()]
        chosen = enabled_packs if enabled_packs is not None else env_packs
        self.exposed_packs = {"core", "discovery"} | {p for p in chosen if p in self.packs}
        self.registry: dict[str, Any] = {}
        self.domains: dict[str, Any] = {}
        reg_meta = self.capabilities.get("registry") or {}
        inv_path = self.root / reg_meta.get("inventory", "registry/tool_inventory.json")
        dom_path = self.root / reg_meta.get("domains", "registry/canonical_domains.json")
        if inv_path.is_file():
            self.registry = json.loads(inv_path.read_text(encoding="utf-8"))
        if dom_path.is_file():
            self.domains = json.loads(dom_path.read_text(encoding="utf-8"))
        self.validate_consistency()

    def validate_consistency(self) -> None:
        if self.version != self.spec["contract_version"]:
            raise ValueError("contract_version mismatch between capabilities.yaml and tools.json")
        verbs = set(self.capabilities.get("verbs", {}))
        schemas = set(self.tools)
        if verbs != schemas:
            raise ValueError(f"Verb/schema mismatch: only in yaml={verbs - schemas}, only in json={schemas - verbs}")
        for verb, meta in self.capabilities["verbs"].items():
            if meta.get("level") not in LEVELS:
                raise ValueError(f"Unknown level for {verb}: {meta.get('level')}")
            for adapter, level in (meta.get("adapters") or {}).items():
                if adapter not in self.capabilities["adapters"]:
                    raise ValueError(f"Unknown adapter {adapter} for {verb}")
                if level not in LEVELS:
                    raise ValueError(f"Unknown level {level} for {verb}/{adapter}")
        for pack_name, pack in self.packs.items():
            for verb in pack.get("verbs") or []:
                if verb not in schemas:
                    raise ValueError(f"Pack {pack_name} references unknown verb {verb}")

    def pack_for(self, verb: str) -> str:
        return self.verb_packs.get(verb, "core")

    def is_exposed(self, verb: str) -> bool:
        return self.pack_for(verb) in self.exposed_packs

    @property
    def mcp_tools(self) -> list[dict[str, Any]]:
        return [
            {"name": name, "description": spec["description"], "inputSchema": spec["inputSchema"]}
            for name, spec in sorted(self.tools.items())
            if self.is_exposed(name)
        ]

    def level_for(self, verb: str, adapter: str) -> str:
        meta = self.capabilities["verbs"][verb]
        return (meta.get("adapters") or {}).get(adapter, meta.get("level", "not_implemented"))

    def validate_input(self, verb: str, args: Any) -> dict[str, Any]:
        if verb not in self.tools:
            raise SkillError("UNKNOWN_VERB", f"No canonical verb named {verb}", "Call sw.session.info for the verb list.")
        schema = self.tools[verb]["inputSchema"]
        errors = _validate(args, schema, "$", self.spec.get("$defs", {}))
        if errors:
            raise SkillError("INVALID_ARGUMENT", "; ".join(errors), f"Expected input schema for {verb}")
        return args


def _resolve(ref: str, defs: dict[str, Any]) -> dict[str, Any]:
    if not ref.startswith("#/$defs/"):
        raise ValueError(f"Unsupported $ref: {ref}")
    return defs[ref[len("#/$defs/"):]]


def _matches_type(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def _validate(value: Any, schema: dict[str, Any], path: str, defs: dict[str, Any]) -> list[str]:
    if "$ref" in schema:
        return _validate(value, _resolve(schema["$ref"], defs), path, defs)
    errors: list[str] = []
    if "type" in schema and not _matches_type(value, schema["type"]):
        return [f"{path}: expected {schema['type']}, got {type(value).__name__}"]
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: must be one of {schema['enum']}")
    if isinstance(value, str) and "minLength" in schema and len(value) < schema["minLength"]:
        errors.append(f"{path}: string too short")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: must be >= {schema['minimum']}")
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            errors.append(f"{path}: must be > {schema['exclusiveMinimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: must be <= {schema['maximum']}")
    if isinstance(value, dict):
        required = schema.get("required", [])
        for key in required:
            if key not in value:
                errors.append(f"{path}: missing required property '{key}'")
        props = schema.get("properties", {})
        for key, item in value.items():
            if key in props:
                errors.extend(_validate(item, props[key], f"{path}.{key}", defs))
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}: unexpected property '{key}'")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: expected at least {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: expected at most {schema['maxItems']} items")
        if "items" in schema:
            for i, item in enumerate(value):
                errors.extend(_validate(item, schema["items"], f"{path}[{i}]", defs))
    return errors
