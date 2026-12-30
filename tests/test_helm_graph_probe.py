"""Regression tests for the request boundaries in the Helm smoke test."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".github/scripts"))
import helm_graph_probe as graph


class GraphTests(unittest.TestCase):
    def setUp(self):
        text, number = "helm_ci_value_v2", "helm_ci_number_v2"
        label = "helm_ci_smoke_v2"
        self.schema = {
            "propertykeys": [{"name": text, "data_type": "TEXT"}, {"name": number, "data_type": "INT"}],
            "vertexlabels": [{"name": label, "id_strategy": "CUSTOMIZE_STRING", "properties": [text, number]}],
            "edgelabels": [{"name": "helm_ci_link_v2", "source_label": label, "target_label": label,
                            "properties": [number]}],
            "indexlabels": [{"name": "helm_ci_value_idx_v2", "base_type": "VERTEX_LABEL",
                             "base_value": label, "index_type": "SECONDARY", "fields": [text], "status": "CREATED"}],
        }
        self.sentinel = dict(vertices=2, first=["ci-sentinel-a"], second=["ci-sentinel-b"],
                    firstNumber=[11], secondNumber=[22], outgoing=["ci-b"], incoming=["ci-a"],
                    weights=[33], incomingEdges=1, edgeIds=["edge"], createdA=[], createdB=[], updatedA=[],
                    sentinelA=["ci-a"], sentinelB=["ci-b"], rollback=[])

    def test_scripts_share_aliases_without_direct_graph_writes(self):
        scripts = graph.scripts("helm-ci-test")
        for name, script in scripts.items():
            with self.subTest(name=name):
                for forbidden in ("graph.tx(", "graph.addVertex(", ".addEdge(", "phase in [",
                                  "__PAIR__", "__HELM_CI_RUN__"):
                    self.assertNotIn(forbidden, script)
        self.assertIn("-sentinel-a", scripts["sentinel"])
        self.assertIn("-created-a", scripts["create"])

    def test_verify_only_reads_and_rejects_stale_or_missing_data(self):
        calls = []

        def request(name, path, body):
            calls.append(name)
            if name == "schema":
                return 200, schema
            payload = json.loads(body)
            self.assertEqual(payload["aliases"]["g"], "__g_DEFAULT-hugegraph")
            for write in ("addV(", ".property(", ".drop(", ".create("):
                self.assertNotIn(write, payload["gremlin"])
            return 200, {"status": {"code": 200}, "result": {"data": [data]}}

        schema, data = self.schema, self.sentinel
        graph.probe("ci", "verify", request)
        self.assertEqual(calls, ["schema", "verify"])
        for key, wrong in (("createdA", ["ci-a"]), ("rollback", ["ci-rollback"]),
                           ("sentinelA", []), ("weights", [99]), ("incoming", [])):
            old = data[key]
            data[key] = wrong
            with self.subTest(key=key), self.assertRaises(ValueError):
                graph.probe("ci", "verify", request)
            data[key] = old
        schema["indexlabels"][0]["status"] = "CREATING"
        with self.assertRaises(ValueError):
            graph.probe("ci", "verify", request)

    def test_exercise_requires_deliberate_failure_and_unchanged_state(self):
        empty = {key: [] for key in self.sentinel}
        empty["vertices"] = empty["incomingEdges"] = 0
        created = dict(self.sentinel, first=["ci-created-a"], second=["ci-created-b"],
                       createdA=["ci-a"], createdB=["ci-b"], sentinelA=[], sentinelB=[])
        updated = dict(created, first=["ci-updated-a"], firstNumber=[12], weights=[34],
                       createdA=[], updatedA=["ci-a"])
        unlinked = dict(updated, incomingEdges=0, incoming=[], outgoing=[], edgeIds=[], weights=[])
        deliberate = (500, {"exception": "java.lang.AssertionError",
                            "message": "helm-ci-rollback. Expression: false"})

        def exercise(result, after):
            snapshots = iter([empty, created, updated, after, unlinked, empty, self.sentinel])
            calls = []

            def request(name, path, body):
                calls.append(name)
                if name == "schema":
                    return 200, self.schema
                if name == "rollback":
                    self.assertIn("assert false : 'helm-ci-rollback'", json.loads(body)["gremlin"])
                    return result
                value = next(snapshots) if name == "verify" else f"helm-ci {name} passed"
                return 200, {"status": {"code": 200}, "result": {"data": [value]}}

            graph.probe("ci", "exercise", request)
            self.assertEqual(calls[calls.index("rollback") + 1], "verify")
            self.assertIsNone(next(snapshots, None))

        exercise(deliberate, updated)
        for wrong in [(500, {"exception": "java.lang.AssertionError", "message": None}),
                      (200, {"status": {"code": 200}}),
                      (500, {"exception": "java.lang.AssertionError", "message": "unrelated"}),
                      (500, {"exception": "javax.script.ScriptException", "message": deliberate[1]["message"]})]:
            with self.subTest(wrong=wrong), self.assertRaisesRegex(ValueError, "Expected rollback"):
                exercise(wrong, updated)
        for key, value in (("vertices", 3), ("rollback", ["ci-rollback"]),
                           ("weights", [99]), ("firstNumber", [99])):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                exercise(deliberate, dict(updated, **{key: value}))

    def test_cleanup_checks_the_original_edge_by_id(self):
        def cleanup(remaining):
            def request(name, path, body):
                if name == "schema":
                    return 200, self.schema
                if name == "deleted-edge":
                    self.assertEqual(json.loads(body)["bindings"], {"edgeId": "edge"})
                    value = remaining
                elif name == "cleanup":
                    value = "helm-ci cleanup passed"
                else:
                    value = next(snapshots)
                return 200, {"status": {"code": 200}, "result": {"data": [value]}}

            empty = {key: [] for key in self.sentinel}
            empty["vertices"] = empty["incomingEdges"] = 0
            snapshots = iter([self.sentinel, empty])
            graph.probe("ci", "cleanup", request)
            self.assertIsNone(next(snapshots, None))

        cleanup(0)
        with self.assertRaisesRegex(ValueError, "Deleted edge"):
            cleanup(1)

    def test_bad_response_preserves_http_status(self):
        for payload in ("", "unavailable", "null"):
            with self.subTest(payload=payload), self.assertRaisesRegex(ValueError, "verify: HTTP 503"):
                graph.parse_response("verify", payload + "\n503")
        self.assertEqual(graph.parse_response("verify", "{}\n200"), (200, {}))
