import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chyi_ty"))

from corrections import load_corrections, merge, question_errors, verdict_errors

PEOPLE = {"I1": {"events": [{"type": "BIRT"}], "parents_family": ["F1"]}}


def errors(ref, status=(), parents=(), **entry):
    families = {"F1": {"events": []}}
    fix = {"status": [dict(id=i, event=e, status=s) for i, e, s in status], "names": {},
           "parents": dict.fromkeys(parents, "assumed")}
    entry = entry or {"about": "I1", "open": "?"}
    data = {"lines": [{"line": "A"}], "questions": [entry | ({"closes": [ref]} if ref else {})]}
    return question_errors(fix, data, PEOPLE, families)


class Questions(unittest.TestCase):
    def test_open_until_proven(self):
        self.assertEqual(errors("I1 BIRT"), [])
        self.assertEqual(errors("I1 BIRT", [("I1", "BIRT", "assumption")]), [])
        self.assertIn("is proven", errors("I1 BIRT", [("I1", "BIRT", "proven")])[0])
        self.assertIn("is proven", errors("F1 MARR", [("F1", "MARR", "proven")])[0])

    def test_parents(self):
        born = [("I1", "BIRT", "proven")]
        self.assertEqual(errors("I1 parents", born, parents=["I1"]), [])
        self.assertIn("is proven", errors("I1 parents", born)[0])

    def test_typo(self):
        self.assertIn("no person", errors("I9 BIRT")[0])
        self.assertIn("no fact", errors("I1 BRIT")[0])

    def test_entry_without_a_home(self):
        self.assertIn("no line", errors(None, gap={"line": "B", "text": "?"})[0])
        self.assertIn("about", errors(None, open="?")[0])

    def test_verdicts(self):
        v = {"verdict": "unclear", "source": "s", "for": ["I1"], "why": "w", "date": "2026-01-31"}
        self.assertEqual(verdict_errors({"A": {"verdicts": [v]}}, PEOPLE), [])
        found = verdict_errors({"A": {"verdicts": [v, v | {"verdict": "ruled out"}, v | {"for": ["I9"]}]}}, PEOPLE)
        self.assertEqual(len(found), 2)

    def test_sections_split_between_files(self):
        self.assertEqual(merge({"a.json": '{"facts": [1], "names": {"I1": 1}}', "b.json": '{"facts": [2]}'})["facts"], [1, 2])
        with self.assertRaises(ValueError):
            merge({"a.json": '{"names": {"I1": 1}}', "b.json": '{"names": {"I1": 2}}'})

    def test_questions_in_the_old_place(self):
        old = '{"questions": {"I1": ["?"]}}'
        self.assertIn("questions", merge({"facts.json": old}))  # an older version is still compared with
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "data/corrections").mkdir(parents=True)
            (Path(tmp) / "data/corrections/facts.json").write_text(old, encoding="utf-8")
            with self.assertRaises(ValueError):
                load_corrections(tmp)


if __name__ == "__main__":
    unittest.main()
