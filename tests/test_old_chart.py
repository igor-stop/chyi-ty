#!/usr/bin/env python3
"""Ancestor Tree.canvas was made by earlier versions: a build takes it away, unless it was edited by hand.

    python3 -m unittest discover -s tests
"""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CHART = {"nodes": [{"id": "a", "text": "A"}], "edges": []}


class OldChart(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tree = Path(folder.name) / "tree"
        subprocess.run([sys.executable, REPO / "chyi_ty/import_gedcom.py", REPO / "tests/testdata/family.ged", self.tree],
                       check=True, capture_output=True)
        self.chart = self.tree / "Ancestor Tree.canvas"
        base = self.tree / ".generated" / self.chart.name
        base.parent.mkdir(exist_ok=True)
        base.write_text(json.dumps(CHART), encoding="utf-8")

    def build(self):
        return subprocess.run([sys.executable, REPO / "chyi_ty/build.py"], capture_output=True, text=True, encoding="utf-8",
                              env={**os.environ, "CHYI_TY_VAULT": str(self.tree), "PYTHONIOENCODING": "utf-8"})

    def test_removed_when_only_the_spaces_differ(self):
        self.chart.write_text(json.dumps(CHART, indent="\t"), encoding="utf-8")
        self.build()
        self.assertFalse(self.chart.exists())
        self.assertNotIn("Ancestor Tree", (self.tree / "Home.md").read_text(encoding="utf-8"))

    def test_kept_when_edited(self):
        self.chart.write_text(json.dumps({**CHART, "nodes": []}), encoding="utf-8")
        self.assertIn("edited by hand", self.build().stderr)
        self.assertTrue(self.chart.exists())


if __name__ == "__main__":
    unittest.main()
