"""Run the Helm graph checks against a disposable Server using separate HTTP requests."""

import json
from pathlib import Path
import re
import subprocess
import sys

from helm_smoke_checks import check_response

TEMPLATE = Path(__file__).resolve().parents[1] / "helm-ci/smoke.groovy"


def scripts(run):
    if not re.fullmatch(r"[A-Za-z0-9-]+", run):
        raise ValueError("Invalid smoke run ID")
    common, *sections = TEMPLATE.read_text().replace("__HELM_CI_RUN__", run).split("// phase: ")
    result = {name: common + body for name, body in (part.split("\n", 1) for part in sections)}
    result["sentinel"] = result["create"].replace("__PAIR__", "sentinel").replace("create passed", "sentinel passed")
    result["create"] = result["create"].replace("__PAIR__", "created")
    return result


def check_schema(schema):
    label = "helm_ci_smoke_v2"
    text, number = "helm_ci_value_v2", "helm_ci_number_v2"

    def check(group, name, **expected):
        item, = [s for s in schema[group] if s["name"] == name]
        for key, value in expected.items():
            actual = item[key]
            if key == "properties":
                actual = sorted(actual)
            if actual != value:
                raise ValueError(f"{name}.{key}: expected {value}, got {actual}")

    check("propertykeys", text, data_type="TEXT")
    check("propertykeys", number, data_type="INT")
    check("vertexlabels", label, id_strategy="CUSTOMIZE_STRING", properties=sorted([text, number]))
    check("edgelabels", "helm_ci_link_v2", source_label=label, target_label=label, properties=[number])
    check("indexlabels", "helm_ci_value_idx_v2", index_type="SECONDARY", base_value=label,
          base_type="VERTEX_LABEL", fields=[text], status="CREATED")


def check_snapshot(data, run, state):
    a, b = run + "-a", run + "-b"
    present = state != "empty"
    updated = state in ("updated", "unlinked")
    linked = present and state != "unlinked"
    sentinel = state == "sentinel"
    pair = "-sentinel-" if sentinel else "-created-"
    expected = {
        "vertices": 2 if present else 0,
        "first": [run + ("-updated-a" if updated else pair + "a")] if present else [],
        "second": [run + pair + "b"] if present else [],
        "firstNumber": [12 if updated else 11] if present else [],
        "secondNumber": [22] if present else [],
        "outgoing": [b] if linked else [], "incoming": [a] if linked else [],
        "weights": [34 if updated else 33] if linked else [],
        "createdA": [a] if state == "created" else [],
        "createdB": [b] if present and not sentinel else [],
        "sentinelA": [a] if sentinel else [], "sentinelB": [b] if sentinel else [],
        "updatedA": [a] if updated else [], "rollback": [],
    }
    for key, value in expected.items():
        if data[key] != value:
            raise ValueError(f"{state}.{key}: expected {value}, got {data[key]}")
    if len(data["edgeIds"]) != int(linked) or data["incomingEdges"] != int(linked):
        raise ValueError(f"{state}: unexpected edge IDs")
    return data["edgeIds"]


def probe(run, phase, request):
    queries = scripts(run)

    def query(name, script=None, bindings=None):
        body = {"gremlin": script or queries[name],
                "aliases": {"graph": "DEFAULT-hugegraph", "g": "__g_DEFAULT-hugegraph"}}
        if bindings:
            body["bindings"] = bindings
        code, response = request(name, "/gremlin", json.dumps(body))
        if name == "rollback":
            # Only our deliberate failure after all three mutations counts.
            if (code == 500 and response.get("exception") == "java.lang.AssertionError"
                    and str(response.get("message")).startswith("helm-ci-rollback.")):
                return
            raise ValueError(f"Expected rollback assertion, got HTTP {code}: {response.get('message')}")
        if code != 200 or response.get("status", {}).get("code") != 200:
            raise ValueError(f"{name}: HTTP {code}: {response.get('message', response.get('status'))}")
        if name in ("verify", "deleted-edge"):
            value, = response["result"]["data"]
            return value
        check_response(response, name)

    def snapshot(state):
        return check_snapshot(query("verify"), run, state)

    code, schema = request("schema", "/graphspaces/DEFAULT/graphs/hugegraph/schema", "")
    if code != 200:
        raise ValueError(f"Schema read failed: HTTP {code}")
    check_schema(schema)
    if phase == "exercise":
        query("cleanup")
        snapshot("empty")
        query("create")
        snapshot("created")
        query("update")
        snapshot("updated")
        query("rollback")
        snapshot("updated")
        query("delete-edge")
        snapshot("unlinked")
        query("cleanup")
        snapshot("empty")
        # Leave a committed pair for independent readback before and after restart.
        query("sentinel")
    elif phase == "cleanup":
        edge_id, = snapshot("sentinel")
        query("cleanup")
        snapshot("empty")
        if query("deleted-edge", "g.E(edgeId).count().next()", {"edgeId": edge_id}) != 0:
            raise ValueError("Deleted edge still exists")
        return
    elif phase != "verify":
        raise ValueError(f"Unknown phase: {phase}")
    snapshot("sentinel")


def parse_response(name, output):
    payload, _, status = output.rstrip().rpartition("\n")
    if not status.isdigit():
        raise ValueError(f"{name}: missing HTTP status")
    try:
        response = json.loads(payload)
    except json.JSONDecodeError as error:
        raise ValueError(f"{name}: HTTP {status}, invalid JSON: {payload[:160]!r}") from error
    if not isinstance(response, dict):
        raise ValueError(f"{name}: HTTP {status}, expected a JSON object")
    return int(status), response


def main():
    run, phase, *transport = sys.argv[1:]
    if phase == "setup":
        print(scripts(run)["setup"])
        return

    def request(name, path, body):
        print(f"Helm smoke: {phase}/{name}", flush=True)
        result = subprocess.run([*transport, path], input=body, text=True, stdout=subprocess.PIPE, check=True)
        code, response = parse_response(name, result.stdout)
        print(f"HTTP {code}", flush=True)
        if name == "verify":
            print(json.dumps(response.get("result", {}).get("data")), flush=True)
        return code, response

    probe(run, phase, request)


if __name__ == "__main__":
    main()
