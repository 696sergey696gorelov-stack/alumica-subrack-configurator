"""Deterministic in-memory adapter for contract tests and offline agent development.

Never produces or claims to produce a real SolidWorks document.
"""

from __future__ import annotations

import copy
import json
import math
import ntpath
import os
from pathlib import Path
from typing import Any

from ..errors import SkillError

EXTENSIONS = {"part": ".sldprt", "assembly": ".sldasm", "drawing": ".slddrw"}


def _is_abs(path: str) -> bool:
    """Accept POSIX and Windows absolute paths so Windows examples work on Linux mock."""
    return os.path.isabs(path) or ntpath.isabs(path)


def _entity_bounds(entity: dict[str, Any]) -> tuple[float, float, float, float]:
    kind = entity["type"]
    if kind == "line":
        xs = [entity["start"][0], entity["end"][0]]
        ys = [entity["start"][1], entity["end"][1]]
    elif kind == "circle":
        cx, cy = entity["center"]
        r = entity["radius"]
        xs, ys = [cx - r, cx + r], [cy - r, cy + r]
    elif kind == "arc":
        cx, cy = entity["center"]
        r = entity["radius"]
        xs, ys = [cx - r, cx + r], [cy - r, cy + r]
    elif kind == "rectangle":
        xs = [entity["corner1"][0], entity["corner2"][0]]
        ys = [entity["corner1"][1], entity["corner2"][1]]
    else:
        raise SkillError("BAD_ENTITY", f"Unknown entity type {kind}")
    return min(xs), min(ys), max(xs), max(ys)


class MockAdapter:
    name = "mock"

    def __init__(self) -> None:
        self.docs: dict[str, dict[str, Any]] = {}
        self._transactions: dict[str, dict[str, Any]] = {}
        self._seq = 0

    def _next_id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}-{self._seq:04d}"

    def readiness(self) -> dict[str, Any]:
        return {"available": True, "solidworks_version": None, "open_documents": len(self.docs), "simulation": True}

    def _doc(self, document_id: str) -> dict[str, Any]:
        if document_id == "active":
            if not self.docs:
                raise SkillError("DOCUMENT_NOT_FOUND", "No open document",
                                 "Call sw.document.create or sw.document.open first.")
            return self.docs[next(reversed(self.docs))]
        doc = self.docs.get(document_id)
        if doc is None:
            raise SkillError("DOCUMENT_NOT_FOUND", f"No open document with id {document_id}",
                             "Call sw.document.create or sw.document.open first, or use document_id 'active'.")
        return doc

    def _sketch(self, doc: dict[str, Any], create: bool = False) -> dict[str, Any]:
        name = doc.get("active_sketch")
        if name is None and create:
            name = f"Sketch{len(doc['sketches']) + 1}"
            doc["sketches"][name] = {
                "name": name, "plane": "Front Plane", "entities": [], "constraints": [],
                "closed": False, "entity_count": 0,
            }
            doc["active_sketch"] = name
        if name is None:
            raise SkillError("NO_ACTIVE_SKETCH", "No active sketch in the document",
                             "Call sw.sketch.open before adding entities or features.")
        return doc["sketches"][name]

    def _recompute(self, doc: dict[str, Any]) -> None:
        xs: list[float] = [0.0]
        ys: list[float] = [0.0]
        zs: list[float] = [0.0]
        for feat in doc["features"]:
            sketch = doc["sketches"].get(feat["sketch"])
            if not sketch:
                continue
            for ent in sketch["entities"]:
                x0, y0, x1, y1 = _entity_bounds(ent)
                xs.extend([x0, x1])
                ys.extend([y0, y1])
            depth = float(feat["depth"])
            zs.append(-depth if feat.get("reverse") else depth)
        doc["bbox"] = {
            "min": [min(xs), min(ys), min(zs)],
            "max": [max(xs), max(ys), max(zs)],
            "units": doc["units"],
        }

    def execute(self, verb: str, args: dict[str, Any]) -> dict[str, Any]:
        handler = getattr(self, "_" + verb.replace(".", "_"), None)
        if handler is None:
            raise SkillError("NOT_IMPLEMENTED", f"Mock adapter does not implement {verb}")
        return handler(args)

    def _sw_session_info(self, args: dict[str, Any]) -> dict[str, Any]:
        return self.readiness()

    def _sw_document_create(self, args: dict[str, Any]) -> dict[str, Any]:
        document_id = self._next_id("doc")
        name = args.get("name") or f"Part{self._seq}"
        doc = {
            "id": document_id,
            "kind": args["kind"],
            "name": name,
            "units": args.get("units", "mm"),
            "template": args.get("template"),
            "path": None,
            "sketches": {},
            "active_sketch": None,
            "features": [],
            "dimensions": {},
            "configurations": ["Default"],
            "active_configuration": "Default",
            "bbox": {"min": [0.0, 0.0, 0.0], "max": [0.0, 0.0, 0.0], "units": args.get("units", "mm")},
        }
        self.docs[document_id] = doc
        return {"document_id": document_id, "kind": doc["kind"], "name": name, "simulated": True}

    def _sw_document_open(self, args: dict[str, Any]) -> dict[str, Any]:
        path = Path(args["path"])
        if not _is_abs(args["path"]):
            raise SkillError("BAD_PATH", "path must be absolute")
        document_id = self._next_id("doc")
        kind = "part"
        ext = path.suffix.lower()
        if ext == ".sldasm":
            kind = "assembly"
        elif ext == ".slddrw":
            kind = "drawing"
        self.docs[document_id] = {
            "id": document_id, "kind": kind, "name": path.stem, "units": "mm",
            "template": None, "path": str(path), "sketches": {}, "active_sketch": None,
            "features": [], "dimensions": {}, "configurations": ["Default"],
            "active_configuration": "Default",
            "bbox": {"min": [0.0, 0.0, 0.0], "max": [0.0, 0.0, 0.0], "units": "mm"},
        }
        return {"document_id": document_id, "path": str(path), "read_only": args.get("read_only", False), "simulated": True}

    def _sw_document_close(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        if args.get("save") and doc["path"]:
            self._sw_document_save({"document_id": args["document_id"], "path": doc["path"]})
        del self.docs[args["document_id"]]
        return {"closed": True, "document_id": args["document_id"]}

    def _sw_document_save(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        path = Path(args["path"])
        if not _is_abs(args["path"]):
            raise SkillError("BAD_PATH", "path must be absolute")
        doc["path"] = str(path)
        self._maybe_write_mock_artifact(path, doc)
        return {"path": str(path), "format": args.get("format") or path.suffix.lstrip("."), "simulated": True}

    @staticmethod
    def _maybe_write_mock_artifact(path: Path, doc: dict[str, Any]) -> None:
        if os.environ.get("SOLIDWORKS_SKILL_MOCK_WRITE") != "1":
            return
        if os.name != "nt" and ntpath.isabs(str(path)):
            return  # Windows target path on a POSIX host: no sidecar to write
        sidecar = path.with_name(path.name + ".mock.json")
        sidecar.parent.mkdir(parents=True, exist_ok=True)
        sidecar.write_text(json.dumps({"simulation_only": True, "document": doc}, indent=2), encoding="utf-8")

    def _sw_sketch_open(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        if doc["active_sketch"]:
            doc["sketches"][doc["active_sketch"]]["closed"] = True
        name = args.get("name") or f"Sketch{len(doc['sketches']) + 1}"
        doc["sketches"][name] = {
            "name": name, "plane": args.get("plane", "Front Plane"),
            "face_id": args.get("face_id"), "entities": [], "constraints": [],
            "closed": False, "entity_count": 0,
        }
        doc["active_sketch"] = name
        return {"sketch": name, "plane": doc["sketches"][name]["plane"], "simulated": True}

    def _sw_sketch_add_entities(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        sketch = self._sketch(doc)
        ids = []
        for ent in args["entities"]:
            ent = copy.deepcopy(ent)
            idx = len(sketch["entities"])
            ent["id"] = idx
            _entity_bounds(ent)  # validate shape-specific fields
            sketch["entities"].append(ent)
            ids.append(idx)
        sketch["entity_count"] = len(sketch["entities"])
        return {"sketch": sketch["name"], "entity_ids": ids, "simulated": True}

    def _sw_sketch_add_constraints(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        sketch = self._sketch(doc)
        names = []
        for c in args["constraints"]:
            entry = copy.deepcopy(c)
            if c["type"] == "dimension":
                dim_name = c.get("name") or f"D{len(doc['dimensions']) + 1}@{sketch['name']}"
                entry["name"] = dim_name
                if "value" not in c:
                    raise SkillError("MISSING_DIMENSION_VALUE", "Dimension constraint requires 'value'")
                doc["dimensions"][dim_name] = float(c["value"])
                names.append(dim_name)
            sketch["constraints"].append(entry)
        return {"sketch": sketch["name"], "dimension_names": names, "simulated": True}

    def _sw_sketch_close(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        sketch = self._sketch(doc)
        sketch["closed"] = True
        doc["active_sketch"] = None
        return {"sketch": sketch["name"], "closed": True, "simulated": True}

    def _feature(self, args: dict[str, Any], cut: bool) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        sketch_name = args.get("sketch") or doc.get("active_sketch") or (
            next(reversed(doc["sketches"])) if doc["sketches"] else None
        )
        if not sketch_name:
            raise SkillError("NO_ACTIVE_SKETCH", "A sketch must be open or named", "Call sw.sketch.open first.")
        if sketch_name not in doc["sketches"]:
            raise SkillError("SKETCH_NOT_FOUND", f"No sketch named {sketch_name}")
        if not doc["sketches"][sketch_name]["entities"]:
            raise SkillError("EMPTY_SKETCH", f"Sketch {sketch_name} has no entities")
        features = doc["features"]
        name = args.get("name") or (f"{'Cut' if cut else 'Boss'}-Extrude{len(features) + 1}")
        depth = args.get("depth")
        if depth is None:
            raise SkillError("MISSING_DEPTH", "blind extrude requires 'depth'", "Provide a positive depth.")
        end_condition = args.get("end_condition", "blind")
        if end_condition != "blind":
            raise SkillError("UNSUPPORTED_END_CONDITION",
                             f"Mock adapter only supports blind extrude, not {end_condition}")
        feat = {
            "name": name, "kind": "cut_extrude" if cut else "extrude",
            "sketch": sketch_name, "depth": float(depth), "reverse": args.get("reverse", False),
            "end_condition": end_condition,
        }
        features.append(feat)
        dim_name = f"D1@{name}"
        doc["dimensions"][dim_name] = float(depth)
        doc["sketches"][sketch_name]["closed"] = True
        doc["active_sketch"] = None
        self._recompute(doc)
        return {"feature": name, "depth": feat["depth"], "dimension": dim_name, "simulated": True}

    def _sw_feature_extrude(self, args: dict[str, Any]) -> dict[str, Any]:
        return self._feature(args, cut=False)

    def _sw_feature_cut_extrude(self, args: dict[str, Any]) -> dict[str, Any]:
        return self._feature(args, cut=True)

    def _sw_dimension_set(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        name = args["name"]
        if name not in doc["dimensions"]:
            raise SkillError("DIMENSION_NOT_FOUND", f"No dimension named {name}")
        old = doc["dimensions"][name]
        doc["dimensions"][name] = float(args["value"])
        for feat in doc["features"]:
            if name == f"D1@{feat['name']}":
                feat["depth"] = float(args["value"])
        self._recompute(doc)
        return {"name": name, "old_value": old, "value": doc["dimensions"][name], "simulated": True}

    def _sw_dimension_get(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        prefix = args.get("prefix", "")
        dims = {k: v for k, v in sorted(doc["dimensions"].items()) if k.startswith(prefix)}
        return {"dimensions": dims, "configuration": args.get("configuration", doc["active_configuration"]), "simulated": True}

    def _sw_configuration_create(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        name = args["name"]
        if name in doc["configurations"]:
            raise SkillError("CONFIGURATION_EXISTS", f"Configuration {name} already exists")
        doc["configurations"].append(name)
        return {"configuration": name, "configurations": list(doc["configurations"]), "simulated": True}

    def _sw_configuration_activate(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        if args["name"] not in doc["configurations"]:
            raise SkillError("CONFIGURATION_NOT_FOUND", f"No configuration named {args['name']}")
        doc["active_configuration"] = args["name"]
        return {"configuration": args["name"], "simulated": True}

    def _sw_model_inspect(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        bbox = doc["bbox"]
        size = [round(mx - mn, 6) for mn, mx in zip(bbox["min"], bbox["max"])]
        return {
            "kind": doc["kind"],
            "feature_tree": [f["name"] for f in doc["features"]],
            "sketches": list(doc["sketches"]),
            "configurations": list(doc["configurations"]),
            "active_configuration": doc["active_configuration"],
            "body_count": 1 if doc["features"] else 0,
            "bbox": bbox,
            "size": size,
            "mass_properties": None if args.get("include_mass_properties") is False else {
                "simulated": True,
                "volume": round(math.prod(size) if size else 0.0, 6),
                "mass": None,
                "note": "Mock geometry is approximate and has no material; never use for engineering decisions.",
            },
            "simulated": True,
        }

    def _sw_export(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        path = Path(args["path"])
        if not _is_abs(args["path"]):
            raise SkillError("BAD_PATH", "path must be absolute")
        self._maybe_write_mock_artifact(path, doc)
        return {
            "path": str(path), "format": args["format"],
            "configuration": args.get("configuration", doc["active_configuration"]),
            "simulated": True,
            "note": "Mock adapter does not write real CAD files. Use com_windows on a licensed Windows machine.",
        }

    def _sw_transaction_begin(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        self._seq += 1
        tid = f"tx-{self._seq:04d}"
        self._transactions[tid] = {"label": args.get("label"), "document_id": doc["id"],
                                   "snapshot": copy.deepcopy(self.docs)}
        return {"transaction_id": tid, "document_id": doc["id"], "checkpoint": "memory", "simulated": True}

    def _sw_transaction_commit(self, args: dict[str, Any]) -> dict[str, Any]:
        tid = args["transaction_id"]
        if tid not in self._transactions:
            raise SkillError("TRANSACTION_NOT_FOUND", f"No open transaction {tid}")
        tx = self._transactions.pop(tid)
        return {"committed": True, "transaction_id": tid, "document_id": tx["document_id"], "simulated": True}

    def _sw_transaction_rollback(self, args: dict[str, Any]) -> dict[str, Any]:
        tid = args["transaction_id"]
        if tid not in self._transactions:
            raise SkillError("TRANSACTION_NOT_FOUND", f"No open transaction {tid}")
        tx = self._transactions.pop(tid)
        self.docs = tx["snapshot"]
        return {"rolled_back": True, "transaction_id": tid, "document_id": tx["document_id"], "simulated": True}
