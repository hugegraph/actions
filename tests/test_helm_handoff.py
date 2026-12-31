"""Exercise the daily image handoff and Doc dispatch without publishing."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"


class HandoffTests(unittest.TestCase):
    def test_daily_source_uses_recorded_image_commit(self):
        helm = yaml.safe_load((WORKFLOWS / "publish_helm.yml").read_text())
        images = yaml.safe_load((WORKFLOWS / "publish_latest_pd_store_server_image.yml").read_text())
        triggers = helm[True]  # PyYAML parses 'on' as True
        self.assertNotIn("schedule", triggers)
        self.assertEqual(triggers["workflow_run"]["workflows"], [images["name"]])
        source = helm["jobs"]["source"]
        self.assertIn("workflow_run.event == 'schedule'", source["if"])
        self.assertIn("workflow_run.conclusion == 'success'", source["if"])
        resolve = next(step for step in source["steps"] if step.get("id") == "resolve")
        with tempfile.TemporaryDirectory() as tmp:
            for event, sha, expected in [("workflow_run", "a"*40, "a"*40),
                                         ("workflow_run", "", None),
                                         ("workflow_dispatch", "a"*40, "master")]:
                output = Path(tmp) / event
                output.write_text("")
                env = dict(os.environ, SOURCE_REF="master", IMAGE_SHA=sha, CHANNEL="dev",
                           GITHUB_OUTPUT=str(output), GITHUB_EVENT_NAME=event)
                run = subprocess.run(["bash", "-ec", "python() { :; }\n" + resolve["run"]], env=env,
                                     capture_output=True, text=True)
                self.assertEqual(run.returncode == 0, expected is not None)
                self.assertEqual(output.read_text(), f"source_ref={expected}\n" if expected else "")

    def test_doc_preview_and_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "calls"
            gh = Path(tmp) / "gh"
            gh.write_text("""#!/bin/bash
echo "$*" >>"$LOG"
case "$*" in
  *dispatches*) echo 123 ;;
  *runs/123*) echo "$OBSERVED" ;;
  *repos/apache/*) echo "$EXPECTED" ;;
  *) echo "$ACTUAL" ;;
esac
""")
            gh.chmod(0o755)
            env = dict(os.environ, PATH=tmp + os.pathsep + os.environ["PATH"], LOG=str(log),
                       EXPECTED="a"*40, ACTUAL="a"*40, OBSERVED="a"*40)
            args = ["bash", str(ROOT / ".github/scripts/validate-rc.sh"), "1.8.0", "2027",
                    "1.8.0/RC1", "orgapachehugegraph-123", "F"*40, "ai+computer"]
            for flags, changes, dispatched, success in [
                ([], {}, False, True), (["--dispatch"], {"ACTUAL": "b"*40}, False, False),
                (["--dispatch"], {}, True, True), (["--dispatch"], {"OBSERVED": "b"*40}, True, False)]:
                log.write_text("")
                run = subprocess.run(args + flags, env={**env, **changes}, capture_output=True)
                self.assertEqual(run.returncode == 0, success, run.stderr)
                self.assertEqual(log.read_text().count("-X POST"), int(dispatched))
                if dispatched:
                    self.assertIn("inputs[mode]=rc", log.read_text())
                    self.assertIn("inputs[optional_components]=ai+computer", log.read_text())
