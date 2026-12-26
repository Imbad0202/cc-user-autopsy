"""evals/evals.json must describe the report the pipeline builds today.

Builds a SELF and an HR report from the demo data and runs every string
check in the eval file against them."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEMO = Path("/tmp/cc-autopsy-demo")


def _run(script, *args):
    subprocess.run([sys.executable, str(SCRIPTS_DIR / script), *map(str, args)],
                   check=True, cwd=REPO_ROOT, capture_output=True)


class EvalStringChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _run("generate_demo_data.py")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            analysis, samples = tmp / "analysis.json", tmp / "samples.json"
            _run("aggregate.py", "--data-dir", DEMO / "usage-data", "--output", analysis)
            _run("sample_sessions.py", "--input", analysis, "--output", samples,
                 "--projects-dir", DEMO / "projects")
            for name, text in (("review.md", "### The story in one frame\n\nText.\n"),
                               ("try.md", "- One action.\n"),
                               ("ledger.md", "# opening\nText.\n")):
                (tmp / name).write_text(text)
            allow = tmp / "allow.json"
            allow.write_text(json.dumps({"public_projects": ["acme/dashboard"]}))
            _run("build_html.py", "--input", analysis, "--samples", samples,
                 "--peer-review", tmp / "review.md", "--try-this", tmp / "try.md",
                 "--ledger-narration", tmp / "ledger.md",
                 "--history-file", tmp / "history.jsonl", "--output", tmp / "self.html")
            _run("build_html.py", "--input", analysis, "--samples", samples,
                 "--audience", "hr", "--public-projects", allow,
                 "--history-file", tmp / "history.jsonl", "--output", tmp / "hr.html")
            cls.reports = {False: (tmp / "self.html").read_text(),
                           True: (tmp / "hr.html").read_text()}
        cls.evals = json.loads((REPO_ROOT / "evals" / "evals.json").read_text())["evals"]

    def test_string_checks_match_the_built_reports(self):
        for ev in self.evals:
            html = self.reports[ev["name"].startswith("hr-")]
            for check in ev["assertions"]:
                with self.subTest(eval=ev["name"], check=check["name"]):
                    for needle in check.get("check_file_contains_all", []):
                        self.assertIn(needle, html)
                    for needle, n in check.get("check_file_count", {}).items():
                        self.assertEqual(html.count(needle), n, needle)

    def test_only_the_explicit_eval_names_the_skill(self):
        for ev in self.evals:
            if not ev["name"].startswith("explicit-"):
                self.assertNotIn("autopsy", ev["prompt"].lower(), ev["name"])

    def test_evals_never_touch_real_usage_data(self):
        self.assertNotIn("~/", json.dumps(self.evals))


if __name__ == "__main__":
    unittest.main()
