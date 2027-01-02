"""Contract and behaviour tests (stdlib unittest, no external deps)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from solidworks_skill.cli import build_dispatcher  # noqa: E402
from solidworks_skill.contract import Contract  # noqa: E402
from solidworks_skill.errors import SkillError  # noqa: E402
from solidworks_skill.locking import com_lock  # noqa: E402
from solidworks_skill.mcp import McpHandler  # noqa: E402


class ContractTest(unittest.TestCase):
    def setUp(self):
        self.contract = Contract(ROOT)
        self.dispatcher = build_dispatcher("mock", "stdio", ROOT)

    def test_capabilities_and_schemas_stay_in_sync(self):
        self.assertEqual(set(self.contract.capabilities["verbs"]), set(self.contract.tools))
        self.assertGreaterEqual(len(self.contract.tools), 18)

    def test_session_info_reports_levels_and_transports(self):
        resp = self.dispatcher.call("sw.session.info")
        self.assertTrue(resp["ok"])
        self.assertEqual(resp["adapter"], "mock")
        self.assertEqual(resp["data"]["transport"], "stdio")
        self.assertIn("http", resp["data"]["transports_available"])
        self.assertEqual(resp["data"]["contract_version"], self.contract.version)

    def test_invalid_arguments_are_rejected(self):
        resp = self.dispatcher.call("sw.document.create", {"kind": "spaceship"})
        self.assertFalse(resp["ok"])
        self.assertEqual(resp["error"]["code"], "INVALID_ARGUMENT")

    def test_unknown_verb(self):
        resp = self.dispatcher.call("sw.magic.spell", {})
        self.assertFalse(resp["ok"])
        self.assertEqual(resp["error"]["code"], "UNKNOWN_VERB")

    def test_reference_only_is_honest(self):
        resp = self.dispatcher.call("sw.feature.fillet", {"document_id": "doc", "radius": 2})
        self.assertFalse(resp["ok"])
        self.assertEqual(resp["error"]["code"], "VERB_UNAVAILABLE")

    def test_mcp_tools_list_matches_contract(self):
        handler = McpHandler(self.dispatcher)
        responses = handler.handle_text(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}))
        tools = responses[0]["result"]["tools"]
        self.assertEqual({t["name"] for t in tools},
                         {v for v in self.contract.tools if self.contract.is_exposed(v)})
        for tool in tools:
            self.assertEqual(tool["inputSchema"], self.contract.tools[tool["name"]]["inputSchema"])


class MockPartWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.d = build_dispatcher("mock", "stdio", ROOT)

    def call(self, verb, **args):
        resp = self.d.call(verb, args)
        self.assertTrue(resp["ok"], f"{verb} failed: {resp.get('error')}")
        return resp["data"]

    def test_full_parametric_part_and_configuration(self):
        doc = self.call("sw.document.create", kind="part", name="Bracket", units="mm")
        did = doc["document_id"]
        self.call("sw.sketch.open", document_id=did, plane="Front Plane")
        ents = self.call("sw.sketch.add_entities", document_id=did, entities=[
            {"type": "rectangle", "corner1": [0, 0], "corner2": [80, 40]},
            {"type": "circle", "center": [20, 20], "radius": 5},
        ])
        self.assertEqual(len(ents["entity_ids"]), 2)
        dims = self.call("sw.sketch.add_constraints", document_id=did, constraints=[
            {"type": "horizontal", "entity_ids": [0]},
            {"type": "dimension", "name": "Width@Sketch1", "value": 80},
        ])
        self.assertEqual(dims["dimension_names"], ["Width@Sketch1"])
        self.call("sw.sketch.close", document_id=did)
        feat = self.call("sw.feature.extrude", document_id=did, depth=10, name="Base")
        self.assertEqual(feat["feature"], "Base")
        inspect = self.call("sw.model.inspect", document_id=did)
        self.assertEqual(inspect["size"], [80.0, 40.0, 10.0])
        self.assertEqual(inspect["body_count"], 1)

        self.call("sw.dimension.set", document_id=did, name="D1@Base", value=15)
        inspect = self.call("sw.model.inspect", document_id=did)
        self.assertEqual(inspect["size"], [80.0, 40.0, 15.0])

        self.call("sw.configuration.create", document_id=did, name="Thick")
        self.call("sw.configuration.activate", document_id=did, name="Thick")
        self.assertEqual(self.call("sw.dimension.get", document_id=did)["dimensions"]["D1@Base"], 15.0)

        exp = self.call("sw.export", document_id=did, format="step", path="/tmp/bracket.step")
        self.assertTrue(exp["simulated"])
        saved = self.call("sw.document.save", document_id=did, path="/tmp/bracket.sldprt")
        self.assertEqual(saved["path"], "/tmp/bracket.sldprt")
        self.call("sw.document.close", document_id=did, save=True)
        closed = self.d.call("sw.model.inspect", {"document_id": did})
        self.assertFalse(closed["ok"])
        self.assertEqual(closed["error"]["code"], "DOCUMENT_NOT_FOUND")

    def test_job_run_is_structured_and_serializable(self):
        job = {
            "steps": [
                {"verb": "sw.document.create", "args": {"kind": "part"}},
                {"verb": "sw.sketch.open", "args": {"plane": "Top Plane"}},
                {"verb": "sw.sketch.add_entities", "args": {"entities": [
                    {"type": "circle", "center": [0, 0], "radius": 12},
                ]}},
                {"verb": "sw.sketch.close", "args": {}},
                {"verb": "sw.feature.extrude", "args": {"depth": 5}},
            ]
        }
        resp = self.d.call("sw.job.run", job)
        # First step needs document_id, so the job must stop cleanly with a structured error.
        self.assertTrue(resp["ok"])
        self.assertTrue(resp["data"]["failed"])
        self.assertEqual(resp["data"]["steps"][1]["response"]["error"]["code"], "INVALID_ARGUMENT")

        # Explicit document_id via the created id is impossible inside one static job;
        # use sw.document.open to get a deterministic flow instead.
        job2 = {"steps": [
            {"verb": "sw.document.open", "args": {"path": "/tmp/existing.sldprt"}},
            {"verb": "sw.sketch.open", "args": {"document_id": "doc-0001"}},
            {"verb": "sw.sketch.add_entities", "args": {"document_id": "doc-0001", "entities": [
                {"type": "circle", "center": [0, 0], "radius": 12},
            ]}},
            {"verb": "sw.sketch.close", "args": {"document_id": "doc-0001"}},
            {"verb": "sw.feature.extrude", "args": {"document_id": "doc-0001", "depth": 5}},
        ]}
        resp2 = self.d.call("sw.job.run", job2)
        self.assertTrue(resp2["ok"])
        self.assertFalse(resp2["data"]["failed"])
        self.assertEqual(resp2["data"]["steps"][-1]["response"]["data"]["feature"], "Boss-Extrude1")

    def test_nested_jobs_rejected(self):
        self.assertFalse(self.d.call("sw.job.run", {"steps": [{"verb": "sw.job.run", "args": {"steps": []}}]})["ok"])


class McpProtocolTest(unittest.TestCase):
    def test_stdio_subprocess_initialize_and_tools_call(self):
        payloads = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "sw.session.info", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 3, "method": "unknown/method"},
        ]
        proc = subprocess.run(
            [sys.executable, "-m", "solidworks_skill", "--adapter", "mock", "--transport", "stdio"],
            input="\n".join(json.dumps(p) for p in payloads) + "\n",
            text=True, capture_output=True, cwd=str(ROOT),
            env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")},
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = [json.loads(line) for line in proc.stdout.strip().splitlines()]
        self.assertEqual(len(lines), 3)  # notification produces no response
        self.assertEqual(lines[0]["result"]["serverInfo"]["name"], "solidworks-skill")
        self.assertFalse(lines[1]["result"]["isError"])
        self.assertEqual(lines[1]["result"]["structuredContent"]["adapter"], "mock")
        self.assertEqual(lines[2]["error"]["code"], -32601)

    def test_http_handler(self):
        from solidworks_skill.server import make_http_server
        d = build_dispatcher("mock", "http", ROOT)
        server = make_http_server(McpHandler(d), "127.0.0.1", 0, token="secret")
        port = server.server_address[1]
        thread = __import__("threading").Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            import urllib.request
            import urllib.error
            req = urllib.request.Request("http://127.0.0.1:%d/mcp" % port,
                                         data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode(),
                                         headers={"Content-Type": "application/json"})
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req, timeout=5)
            self.assertEqual(ctx.exception.code, 401)
            req.add_header("Authorization", "Bearer secret")
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(json.loads(resp.read())["result"], {})
            with urllib.request.urlopen("http://127.0.0.1:%d/health" % port, timeout=5) as resp:
                self.assertEqual(json.loads(resp.read())["status"], "ok")
        finally:
            server.shutdown()
            server.server_close()


class LockTest(unittest.TestCase):
    def test_lock_serializes_and_recovers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.lock"
            with com_lock(lock_path=path):
                with self.assertRaises(SkillError) as ctx:
                    with com_lock(timeout=0.05, poll=0.01, lock_path=path):
                        pass
                self.assertEqual(ctx.exception.code, "COM_BUSY")
            with com_lock(lock_path=path):
                pass


class UnifiedRegistryTest(unittest.TestCase):
    def test_registry_matches_seven_repos_and_counts(self):
        c = Contract(ROOT)
        self.assertEqual(len(c.registry["repositories"]), 7)
        self.assertEqual(c.registry["total_declared"], 647)
        self.assertEqual(c.registry["unique_raw_names"], 565)
        self.assertGreaterEqual(len(c.domains["tool_domains"]), 560)

    def test_discovery_query_finds_canonical_and_upstream_tools(self):
        d = build_dispatcher("mock", "stdio", ROOT)
        resp = d.call("sw.capabilities.query", {"query": "transaction", "limit": 10})
        self.assertTrue(resp["ok"])
        data = resp["data"]
        self.assertTrue(any(v["verb"] == "sw.transaction.begin" for v in data["canonical"]))
        self.assertGreater(data["registry"]["match_count"], 0)
        self.assertTrue(all(m["domain"] == "transactions_jobs" or "transaction" in m["tool"].lower()
                            for m in data["registry"]["matches"]))

    def test_domain_filter(self):
        d = build_dispatcher("mock", "stdio", ROOT)
        c = d.contract
        resp = d.call("sw.capabilities.query", {"domain": "sheet_metal", "limit": 100})
        self.assertTrue(resp["ok"])
        self.assertGreater(resp["data"]["registry"]["match_count"], 0)
        self.assertTrue(all(c.domains["tool_domains"][m["tool"]] == "sheet_metal"
                            for m in resp["data"]["registry"]["matches"]))

    def test_pack_exposure_respects_env_configuration(self):
        c = Contract(ROOT, enabled_packs=["transactions"])
        exposed = {t["name"] for t in c.mcp_tools}
        self.assertIn("sw.transaction.begin", exposed)
        self.assertNotIn("sw.ops.invoke", exposed)
        self.assertIn("sw.capabilities.query", exposed)
        self.assertIn("sw.document.create", exposed)

    def test_ops_invoke_is_honestly_reference_only(self):
        d = build_dispatcher("mock", "stdio", ROOT)
        resp = d.call("sw.ops.invoke", {"operation": "aryesil/SolidworksMCP:add_mate", "args": {}})
        self.assertFalse(resp["ok"])
        self.assertEqual(resp["error"]["code"], "VERB_UNAVAILABLE")


class TransactionTest(unittest.TestCase):
    def test_commit_and_rollback_restore_state(self):
        d = build_dispatcher("mock", "stdio", ROOT)
        self.assertTrue(d.call("sw.document.create", {"kind": "part", "name": "TxPart"})["ok"])
        tx = d.call("sw.transaction.begin", {"document_id": "active", "label": "before-cut"})
        self.assertTrue(tx["ok"])
        tid = tx["data"]["transaction_id"]
        self.assertTrue(d.call("sw.sketch.open", {"document_id": "active"})["ok"])
        self.assertTrue(d.call("sw.sketch.add_entities", {"document_id": "active", "entities": [
            {"type": "rectangle", "corner1": [0, 0], "corner2": [10, 10]}]})["ok"])
        self.assertTrue(d.call("sw.feature.extrude", {"document_id": "active", "depth": 3})["ok"])
        self.assertEqual(d.call("sw.model.inspect", {"document_id": "active"})["data"]["body_count"], 1)
        self.assertTrue(d.call("sw.transaction.rollback", {"transaction_id": tid})["ok"])
        self.assertEqual(d.call("sw.model.inspect", {"document_id": "active"})["data"]["body_count"], 0)

        tx2 = d.call("sw.transaction.begin", {"document_id": "active"})["data"]["transaction_id"]
        self.assertTrue(d.call("sw.transaction.commit", {"transaction_id": tx2})["ok"])
        resp = d.call("sw.transaction.commit", {"transaction_id": tx2})
        self.assertEqual(resp["error"]["code"], "TRANSACTION_NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
