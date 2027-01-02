"""Windows COM adapter for a live, licensed SolidWorks 2026 instance.

Uses late binding via pywin32 so it is not tied to a specific PIA version.
All canonical lengths are millimetres; SOLIDWORKS API always uses metres.
Status: pilot — must be accepted on the Windows machine (see tools/com_probe.py).
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from ..errors import SkillError
from ..locking import com_lock

if sys.platform == "win32":
    try:
        import pythoncom
        import win32com.client
    except ImportError:  # pragma: no cover - only on Windows without pywin32
        pythoncom = None
        win32com = None
else:  # pragma: no cover - allows importing the module on Linux for static checks
    pythoncom = None
    win32com = None

MM = 0.001
DEFAULT_TEMPLATE_PREF = {"part": 8, "assembly": 9, "drawing": 10}
END_CONDITIONS = {
    "blind": 0,
    "through_all": 1,
    "mid_plane": 6,
    "up_to_next": 11,
    "up_to_surface": 4,
}
RELATION_CONSTRAINTS = {
    "coincident": "sgCOINCIDENT",
    "horizontal": "sgHORIZONTAL2D",
    "vertical": "sgVERTICAL2D",
    "tangent": "sgTANGENT",
    "concentric": "sgCONCENTRIC",
}


class ComWindowsAdapter:
    name = "com_windows"

    def __init__(self, lock_timeout: float = 120.0):
        self.lock_timeout = lock_timeout
        self._sw: Any = None
        self._docs: dict[str, Any] = {}
        self._last_document: str | None = None
        self._last_sketch: dict[str, str] = {}
        self._transactions: dict[str, dict[str, str]] = {}
        self._seq = 0

    # ------------------------------------------------------------------ runtime
    def _require_windows(self) -> None:
        if sys.platform != "win32":
            raise SkillError("WRONG_OS", "com_windows adapter requires Windows (SolidWorks COM)",
                             "Use --adapter mock on Linux, or run this server on the Windows machine.")
        if win32com is None or pythoncom is None:
            raise SkillError("MISSING_DEPENDENCY", "pywin32 is required for the COM adapter",
                             "Run: python -m pip install pywin32")

    def _connect(self) -> Any:
        self._require_windows()
        if self._sw is None:
            pythoncom.CoInitialize()
            try:
                self._sw = win32com.client.Dispatch("SldWorks.Application")
            except Exception as exc:
                raise SkillError("COM_CONNECT_FAILED", f"Cannot attach to SolidWorks: {exc}",
                                 "Launch SolidWorks 2026 with a valid license in an interactive Windows session.") from exc
            try:
                self._sw.Visible = True
                self._sw.UserControl = True
            except Exception:
                pass
        return self._sw

    def readiness(self) -> dict[str, Any]:
        try:
            sw = self._connect()
            version = None
            for attr in ("RevisionGet",):
                fn = getattr(sw, attr, None)
                if callable(fn):
                    try:
                        version = str(fn())
                    except Exception:
                        pass
            return {"available": True, "solidworks_version": version, "open_documents": len(self._docs)}
        except SkillError as exc:
            return {"available": False, "solidworks_version": None, "reason": exc.message, "hint": exc.hint}

    def execute(self, verb: str, args: dict[str, Any]) -> dict[str, Any]:
        with com_lock(timeout=self.lock_timeout):
            handler = getattr(self, "_" + verb.replace(".", "_"), None)
            if handler is None:
                raise SkillError("NOT_IMPLEMENTED", f"COM adapter does not implement {verb}")
            return handler(args)

    # ------------------------------------------------------------------- helpers
    def _doc(self, document_id: str) -> Any:
        if document_id == "active":
            document_id = self._last_document or ""
        doc = self._docs.get(document_id)
        if doc is None:
            raise SkillError("DOCUMENT_NOT_FOUND", f"No tracked document with id {document_id}",
                             "Create or open a document first, or use document_id 'active'; ids do not survive server restart.")
        return doc

    def _register(self, doc: Any, kind: str, path: str | None = None) -> str:
        self._seq += 1
        document_id = f"sw-{kind}-{self._seq:04d}"
        self._docs[document_id] = doc
        self._last_document = document_id
        return document_id

    def _template(self, kind: str, explicit: str | None) -> str:
        if explicit:
            if not Path(explicit).is_file():
                raise SkillError("TEMPLATE_NOT_FOUND", f"Template not found: {explicit}")
            return explicit
        env_key = f"SOLIDWORKS_TEMPLATE_{kind.upper()}"
        env_path = os.environ.get(env_key)
        if env_path and Path(env_path).is_file():
            return env_path
        sw = self._connect()
        pref = DEFAULT_TEMPLATE_PREF.get(kind)
        if pref is not None:
            try:
                value = str(sw.GetUserPreferenceStringValue(pref) or "")
                if value and Path(value).is_file():
                    return value
            except Exception:
                pass
        raise SkillError("TEMPLATE_NOT_FOUND",
                         f"No {kind} template configured in SolidWorks and no {env_key} override",
                         "Set a default template in SolidWorks options or pass 'template' / set the env var.")

    def _save(self, doc: Any, path: str) -> bool:
        path_obj = Path(path)
        if not path_obj.is_absolute():
            raise SkillError("BAD_PATH", "path must be absolute")
        path_obj.parent.mkdir(parents=True, exist_ok=True)
        errors = 0
        warnings = 0
        ok = bool(doc.Extension.SaveAs(path, 0, 1, None, errors, warnings))
        if not ok:
            raise SkillError("SAVE_FAILED", f"SolidWorks failed to save {path}",
                             "Check that the file is not open elsewhere and the target format is supported.")
        return ok

    @staticmethod
    def _wrap(exc: Exception, verb: str, hint: str | None = None) -> SkillError:
        code = getattr(exc, "hresult", None)
        detail = f"COM error (hresult={code}) in {verb}: {exc}" if code else f"COM error in {verb}: {exc}"
        return SkillError("COM_ERROR", detail, hint or "Verify SolidWorks is running, licensed and not showing a modal dialog.")

    # -------------------------------------------------------------------- verbs
    def _sw_session_info(self, args: dict[str, Any]) -> dict[str, Any]:
        return self.readiness()

    def _sw_document_create(self, args: dict[str, Any]) -> dict[str, Any]:
        sw = self._connect()
        template = self._template(args["kind"], args.get("template"))
        try:
            doc = sw.NewDocument(template, 0, 0, 0)
        except Exception as exc:
            raise self._wrap(exc, "sw.document.create", "Check template compatibility and SolidWorks dialogs.") from exc
        if doc is None:
            raise SkillError("CREATE_FAILED", "SolidWorks NewDocument returned no document")
        return {"document_id": self._register(doc, args["kind"]), "kind": args["kind"],
                "name": args.get("name") or str(doc.GetTitle()), "template": template}

    def _sw_document_open(self, args: dict[str, Any]) -> dict[str, Any]:
        sw = self._connect()
        path = Path(args["path"])
        if not path.is_absolute() or not path.is_file():
            raise SkillError("BAD_PATH", f"Document not found: {args['path']}")
        opts = 1 if args.get("read_only") else 0
        try:
            doc = sw.OpenDoc6(str(path), 1, opts, "", 0, 0)
        except Exception as exc:
            raise self._wrap(exc, "sw.document.open") from exc
        if doc is None:
            raise SkillError("OPEN_FAILED", f"SolidWorks could not open {path}")
        kind = {1: "part", 2: "assembly", 3: "drawing"}.get(int(doc.GetType()), "part")
        return {"document_id": self._register(doc, kind, str(path)), "path": str(path), "kind": kind}

    def _sw_document_close(self, args: dict[str, Any]) -> dict[str, Any]:
        sw = self._connect()
        doc = self._doc(args["document_id"])
        if args.get("save"):
            try:
                doc.Save3(1, 0, 0)
            except Exception as exc:
                raise self._wrap(exc, "sw.document.close (save)") from exc
        title = str(doc.GetTitle())
        self._docs.pop(args["document_id"], None)
        self._last_sketch.pop(args["document_id"], None)
        if self._last_document == args["document_id"]:
            self._last_document = next(reversed(self._docs)) if self._docs else None
        sw.CloseDoc(title)
        return {"closed": True, "document_id": args["document_id"]}

    def _sw_document_save(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        self._save(doc, args["path"])
        return {"path": args["path"], "format": args.get("format") or Path(args["path"]).suffix.lstrip(".")}

    def _sw_sketch_open(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        target = args.get("face_id") or args.get("plane", "Front Plane")
        sel_type = "FACE" if args.get("face_id") else "PLANE"
        doc.ClearSelection2(True)
        selected = bool(doc.Extension.SelectByID2(target, sel_type, 0, 0, 0, False, 0, None, 0))
        if not selected:
            raise SkillError("PLANE_NOT_FOUND", f"Cannot select {sel_type} '{target}'",
                             "Use an exact reference plane name such as 'Front Plane', 'Top Plane' or 'Right Plane'.")
        doc.SketchManager.InsertSketch(True)
        sketch = doc.SketchManager.ActiveSketch
        name = args.get("name") or (str(sketch.GetFeature().Name) if sketch else "Sketch")
        self._last_sketch[args["document_id"]] = name
        return {"sketch": name, "plane": args.get("plane", "Front Plane"), "target": target}

    def _sw_sketch_add_entities(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        mgr = doc.SketchManager
        if mgr.ActiveSketch is None:
            raise SkillError("NO_ACTIVE_SKETCH", "No active sketch", "Call sw.sketch.open first.")
        import math
        ids: list[str] = []
        try:
            for ent in args["entities"]:
                kind = ent["type"]
                if kind == "line":
                    seg = mgr.CreateLine(ent["start"][0] * MM, ent["start"][1] * MM, 0,
                                         ent["end"][0] * MM, ent["end"][1] * MM, 0)
                elif kind == "circle":
                    seg = mgr.CreateCircleByRadius(ent["center"][0] * MM, ent["center"][1] * MM, 0,
                                                   ent["radius"] * MM)
                elif kind == "rectangle":
                    seg = mgr.CreateCornerRectangle(ent["corner1"][0] * MM, ent["corner1"][1] * MM, 0,
                                                    ent["corner2"][0] * MM, ent["corner2"][1] * MM, 0)
                elif kind == "arc":
                    cx, cy = ent["center"][0] * MM, ent["center"][1] * MM
                    r = ent["radius"] * MM
                    a0, a1 = math.radians(ent["start_angle"]), math.radians(ent["end_angle"])
                    seg = mgr.CreateArc(cx, cy, 0, cx + r * math.cos(a0), cy + r * math.sin(a0), 0,
                                        cx + r * math.cos(a1), cy + r * math.sin(a1), 0, 1)
                else:
                    raise SkillError("BAD_ENTITY", f"Unknown entity type {kind}")
                ids.append(str(getattr(seg, "GetID", lambda: "?")()))
        except SkillError:
            raise
        except Exception as exc:
            raise self._wrap(exc, "sw.sketch.add_entities",
                             "Check coordinates (millimetres) and that the sketch is still open.") from exc
        return {"sketch": str(mgr.ActiveSketch.GetFeature().Name), "entity_ids": ids}

    def _sw_sketch_add_constraints(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        sketch = doc.SketchManager.ActiveSketch
        if sketch is None:
            raise SkillError("NO_ACTIVE_SKETCH", "No active sketch", "Call sw.sketch.open first.")
        segments = list(sketch.GetSketchSegments() or [])
        dims: list[str] = []
        for constraint in args["constraints"]:
            kind = constraint["type"]
            indices = constraint.get("entity_ids", [])
            if kind == "dimension":
                if len(indices) != 1 or indices[0] >= len(segments):
                    raise SkillError("BAD_CONSTRAINT", "Dimension constraint needs one valid entity_id",
                                     "Select the segment index returned by sw.sketch.add_entities or omit relations and use sw.dimension.set.")
                doc.ClearSelection2(True)
                segments[indices[0]].Select4(False, None)
                disp = doc.AddDimension2(0.01, 0.01, 0)
                if disp is None:
                    raise SkillError("DIMENSION_FAILED", "SolidWorks could not create the driving dimension")
                dim = disp.GetDimension2(0)
                dim.SystemValue = float(constraint["value"]) * MM
                if constraint.get("name"):
                    try:
                        dim.Name = constraint["name"]
                    except Exception:
                        pass
                dims.append(str(dim.FullName))
            else:
                sw_name = RELATION_CONSTRAINTS.get(kind)
                if sw_name is None:
                    raise SkillError("BAD_CONSTRAINT", f"Unknown constraint {kind}")
                doc.ClearSelection2(True)
                for idx in indices:
                    if idx >= len(segments):
                        raise SkillError("BAD_CONSTRAINT", f"entity_id {idx} out of range")
                    segments[idx].Select4(bool(idx != indices[0]), None)
                doc.SketchAddConstraints(sw_name)
        doc.ClearSelection2(True)
        return {"dimension_names": dims}

    def _sw_sketch_close(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        if doc.SketchManager.ActiveSketch is None:
            raise SkillError("NO_ACTIVE_SKETCH", "No active sketch to close")
        name = str(doc.SketchManager.ActiveSketch.GetFeature().Name)
        doc.SketchManager.InsertSketch(True)
        self._last_sketch[args["document_id"]] = name
        return {"sketch": name, "closed": True}

    def _extrude(self, args: dict[str, Any], cut: bool) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        sketch = args.get("sketch") or self._last_sketch.get(args["document_id"])
        if sketch:
            doc.ClearSelection2(True)
            ok = bool(doc.Extension.SelectByID2(sketch, "SKETCH", 0, 0, 0, False, 0, None, 0))
            if not ok:
                raise SkillError("SKETCH_NOT_FOUND", f"Cannot select sketch '{sketch}'")
        condition = END_CONDITIONS[args.get("end_condition", "blind")]
        depth = float(args.get("depth") or 0.01) * MM
        reverse = bool(args.get("reverse", False))
        try:
            if cut:
                feature = doc.FeatureManager.FeatureCut4(
                    True, False, reverse, condition, 0, depth, depth,
                    False, False, False, False, 0, 0, False, False, False, False,
                    False, True, True, True, True, False, 0, 0, False, False)
            else:
                feature = doc.FeatureManager.FeatureExtrusion2(
                    True, False, reverse, condition, 0, depth, depth,
                    False, False, False, False, 0, 0, False, False, False, False,
                    True, True, True, 0, 0, False)
        except Exception as exc:
            raise self._wrap(exc, "sw.feature.cut_extrude" if cut else "sw.feature.extrude",
                             "Ensure a closed sketch exists and is selected.") from exc
        if feature is None:
            raise SkillError("FEATURE_FAILED", "SolidWorks did not create the extrude feature")
        if args.get("name"):
            feature.Name = args["name"]
        doc.EditRebuild3()
        return {"feature": str(feature.Name), "depth_mm": args.get("depth"), "kind": "cut" if cut else "boss"}

    def _sw_feature_extrude(self, args: dict[str, Any]) -> dict[str, Any]:
        return self._extrude(args, cut=False)

    def _sw_feature_cut_extrude(self, args: dict[str, Any]) -> dict[str, Any]:
        return self._extrude(args, cut=True)

    def _sw_dimension_set(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        dim = doc.Parameter(args["name"])
        if dim is None:
            raise SkillError("DIMENSION_NOT_FOUND", f"No dimension named {args['name']}",
                             "Use sw.dimension.get to list exact dimension names.")
        old = float(dim.SystemValue) / MM
        dim.SystemValue = float(args["value"]) * MM
        doc.EditRebuild3()
        return {"name": args["name"], "old_value": old, "value": args["value"]}

    def _sw_dimension_get(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        prefix = args.get("prefix", "")
        result: dict[str, float] = {}
        feat = doc.FirstFeature()
        while feat is not None:
            disp = feat.GetFirstDisplayDimension()
            while disp is not None:
                dim = disp.GetDimension2(0)
                if dim is not None:
                    full = str(dim.FullName)
                    if full.startswith(prefix):
                        result[full] = round(float(dim.SystemValue) / MM, 6)
                disp = feat.GetNextDisplayDimension(disp)
            feat = feat.GetNextFeature()
        return {"dimensions": result, "configuration": args.get("configuration") or str(doc.ConfigurationManager.ActiveConfiguration.Name)}

    def _sw_configuration_create(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        parent = args.get("parent") or ""
        cfg = doc.AddConfiguration3(args["name"], "", "", 0, parent)
        if cfg is None:
            raise SkillError("CONFIGURATION_FAILED", f"Could not create configuration '{args['name']}'")
        return {"configuration": str(cfg.Name), "configurations": list(doc.GetConfigurationNames() or [])}

    def _sw_configuration_activate(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        if not doc.ShowConfiguration2(args["name"]):
            raise SkillError("CONFIGURATION_NOT_FOUND", f"Cannot activate configuration '{args['name']}'")
        return {"configuration": args["name"]}

    def _sw_model_inspect(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        features: list[str] = []
        feat = doc.FirstFeature()
        while feat is not None:
            features.append(str(feat.Name))
            feat = feat.GetNextFeature()
        bbox = None
        try:
            box = doc.GetPartBox(True)
            if box and len(box) == 6:
                bbox = {"min": [round(v / MM, 4) for v in box[:3]],
                        "max": [round(v / MM, 4) for v in box[3:]], "units": "mm"}
        except Exception:
            pass
        mass = None
        if args.get("include_mass_properties", True):
            try:
                status = 0
                props = doc.Extension.GetMassProperties2(1, status, False)
                if props and len(props) >= 6:
                    mass = {"volume_mm3": round(float(props[3]) / (MM ** 3), 4),
                            "surface_area_mm2": round(float(props[4]) / (MM ** 2), 4),
                            "mass_kg": float(props[5])}
            except Exception:
                mass = None
        body_count = 0
        try:
            bodies = doc.GetBodies2(0, True)
            body_count = len(bodies or [])
        except Exception:
            pass
        return {"kind": {1: "part", 2: "assembly", 3: "drawing"}.get(int(doc.GetType()), "part"),
                "feature_tree": features, "body_count": body_count, "bbox": bbox,
                "mass_properties": mass, "configurations": list(doc.GetConfigurationNames() or [])}

    def _sw_export(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        if args.get("configuration"):
            doc.ShowConfiguration2(args["configuration"])
        self._save(doc, args["path"])
        return {"path": args["path"], "format": args["format"],
                "configuration": args.get("configuration") or str(doc.ConfigurationManager.ActiveConfiguration.Name)}

    # -------------------------------------------------------------- transactions
    def _sw_transaction_begin(self, args: dict[str, Any]) -> dict[str, Any]:
        doc = self._doc(args["document_id"])
        doc.Save3(1, 0, 0)
        source = str(doc.GetPathName() or "")
        if not source or not Path(source).is_file():
            raise SkillError("CHECKPOINT_FAILED", "Cannot checkpoint an unsaved document",
                             "Save the document with sw.document.save before starting a transaction.")
        checkpoint = args.get("checkpoint_path") or os.path.join(
            tempfile.gettempdir(), f"sw_checkpoint_{os.getpid()}_{len(self._transactions) + 1}.sldprt"
        )
        if not Path(checkpoint).is_absolute():
            raise SkillError("BAD_PATH", "checkpoint_path must be absolute")
        shutil.copy2(source, checkpoint)
        self._seq += 1
        tid = f"tx-{self._seq:04d}"
        self._transactions[tid] = {
            "title": str(doc.GetTitle()), "document_id": args["document_id"],
            "source": source, "checkpoint": checkpoint,
        }
        return {"transaction_id": tid, "document_id": args["document_id"], "checkpoint": checkpoint}

    def _sw_transaction_commit(self, args: dict[str, Any]) -> dict[str, Any]:
        tid = args["transaction_id"]
        if tid not in self._transactions:
            raise SkillError("TRANSACTION_NOT_FOUND", f"No open transaction {tid}")
        tx = self._transactions.pop(tid)
        try:
            os.remove(tx["checkpoint"])
        except OSError:
            pass
        return {"committed": True, "transaction_id": tid, "document_id": tx["document_id"]}

    def _sw_transaction_rollback(self, args: dict[str, Any]) -> dict[str, Any]:
        sw = self._connect()
        tid = args["transaction_id"]
        if tid not in self._transactions:
            raise SkillError("TRANSACTION_NOT_FOUND", f"No open transaction {tid}")
        tx = self._transactions.pop(tid)
        if not Path(tx["checkpoint"]).is_file():
            raise SkillError("CHECKPOINT_MISSING", f"Checkpoint file is gone: {tx['checkpoint']}")
        sw.CloseDoc(tx["title"])
        self._docs.pop(tx["document_id"], None)
        doc = sw.OpenDoc6(tx["checkpoint"], 1, 0, "", 0, 0)
        if doc is None:
            raise SkillError("ROLLBACK_FAILED", f"Could not reopen checkpoint {tx['checkpoint']}")
        kind = {1: "part", 2: "assembly", 3: "drawing"}.get(int(doc.GetType()), "part")
        new_id = self._register(doc, kind, tx["checkpoint"])
        return {
            "rolled_back": True, "transaction_id": tid, "document_id": new_id,
            "note": "Document was reopened from the checkpoint copy; call sw.document.save to persist it to the original path.",
        }
