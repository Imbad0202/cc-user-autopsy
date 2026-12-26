"""evals/evals.json must describe the report the pipeline builds today.

Builds a SELF and an HR report from the demo data and runs every string
and element check in the eval file against them."""
import json
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEMO = Path("/tmp/cc-autopsy-demo")


class _Elements(HTMLParser):
    """`seen` has every tag, and every id with a # in front."""

    def __init__(self, html):
        super().__init__()
        self.seen = set()
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.seen.add(tag)
        self.seen.update(f"#{value}" for name, value in attrs if name == "id")


def _run(script, *args):
    subprocess.run([sys.executable, str(SCRIPTS_DIR / script), *map(str, args)],
                   check=True, cwd=REPO_ROOT, capture_output=True)


class EvalReportChecks(unittest.TestCase):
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
            (tmp / "blank.md").write_text("\n  \n")
            _run("build_html.py", "--input", analysis, "--samples", samples,
                 "--peer-review", tmp / "review.md", "--try-this", tmp / "blank.md",
                 "--history-file", tmp / "history.jsonl", "--output", tmp / "blank.html")
            cls.without_actions = (tmp / "blank.html").read_text()
            cls.reports = {False: (tmp / "self.html").read_text(),
                           True: (tmp / "hr.html").read_text()}
        cls.evals = json.loads((REPO_ROOT / "evals" / "evals.json").read_text())["evals"]

    def test_checks_match_the_built_reports(self):
        for ev in self.evals:
            html = self.reports[ev["name"].startswith("hr-")]
            for check in ev["assertions"]:
                with self.subTest(eval=ev["name"], check=check["name"]):
                    for needle in check.get("check_file_contains_all", []):
                        self.assertIn(needle, html)
                    for needle, n in check.get("check_file_count", {}).items():
                        self.assertEqual(html.count(needle), n, needle)
                    for element in check.get("check_html_absent", []):
                        self.assertNotIn(element, _Elements(html).seen)

    def test_absent_elements_are_found_however_they_are_written(self):
        self.assertLessEqual({"#scores", "script"}, _Elements("<P ID='scores'><SCRIPT>").seen)
        self.assertLessEqual({"#hr-output", "section"}, _Elements(self.reports[True]).seen)

    def test_no_actions_means_no_try_this_week_section(self):
        self.assertIn('id="try-this-week"', self.reports[False])
        self.assertNotIn('id="try-this-week"', self.without_actions)

    def test_only_the_explicit_eval_names_the_skill(self):
        for ev in self.evals:
            if not ev["name"].startswith("explicit-"):
                self.assertNotIn("autopsy", ev["prompt"].lower(), ev["name"])

    def test_evals_never_touch_real_usage_data(self):
        self.assertNotIn("~/", json.dumps(self.evals))


if __name__ == "__main__":
    unittest.main()
