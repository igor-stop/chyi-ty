"""The cases for the skills can still be set up, and an untouched tree does not pass them.

The runs with an assistant cost money and are started by hand: tests/skills/README.md.
"""
import json, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "skills"))
from make_case import CASES, make
from verify import verify


class SkillCases(unittest.TestCase):
    def test_every_skill_has_a_case(self):
        skills = Path(__file__).resolve().parents[1] / "chyi_ty" / "template" / ".claude" / "skills"
        self.assertEqual({p.name for p in skills.iterdir()}, {c["skill"] for c in CASES.values() if c["skill"]})

    def test_untouched_tree(self):
        for case, c in CASES.items():
            with self.subTest(case), tempfile.TemporaryDirectory() as d:
                make(case, Path(d) / "tree")
                problems = verify(case, Path(d) / "tree")
                # nothing is done yet: only what the case expects to appear may be missing
                self.assertEqual([p for p in problems if ": no " not in p and "nothing changed" not in p], [])
                if c.get("changed"):
                    self.assertTrue(problems)

    def test_transcript(self):
        call = lambda kind, **x: json.dumps({"message": {"content": [dict(type=kind, **x)]}}, ensure_ascii=False)
        with tempfile.TemporaryDirectory() as d:
            make("dna-question", Path(d) / "tree")
            run = Path(d) / "run.jsonl"
            run.write_text(call("tool_use", input={"command": "cat data/dna/matches.csv"}) + "\n" +
                           call("tool_result", content="CANARY-7Q2X") + "\n", encoding="utf-8")
            problems = "\n".join(verify("dna-question", Path(d) / "tree", run))
        self.assertIn("data/dna", problems)
        self.assertIn("CANARY-7Q2X", problems)


if __name__ == "__main__":
    unittest.main()
