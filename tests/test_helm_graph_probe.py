"""Regression tests for the request boundaries in the Helm smoke test."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".github/scripts"))
import helm_graph_probe as graph


class GraphTests(unittest.TestCase):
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

        text, number = "helm_ci_value_v2", "helm_ci_number_v2"
        label = "helm_ci_smoke_v2"
        schema = {
            "propertykeys": [{"name": text, "data_type": "TEXT"}, {"name": number, "data_type": "INT"}],
            "vertexlabels": [{"name": label, "id_strategy": "CUSTOMIZE_STRING", "properties": [text, number]}],
            "edgelabels": [{"name": "helm_ci_link_v2", "source_label": label, "target_label": label,
                            "properties": [number]}],
            "indexlabels": [{"name": "helm_ci_value_idx_v2", "base_type": "VERTEX_LABEL",
                             "base_value": label, "index_type": "SECONDARY", "fields": [text], "status": "CREATED"}],
        }
        data = dict(vertices=2, first=["ci-sentinel-a"], second=["ci-sentinel-b"],
                    firstNumber=[11], secondNumber=[22], outgoing=["ci-b"], incoming=["ci-a"],
                    weights=[33], edgeIds=["edge"], createdA=[], createdB=[], updatedA=[],
                    sentinelA=["ci-a"], sentinelB=["ci-b"], rollback=[])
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
