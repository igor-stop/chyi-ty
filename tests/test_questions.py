import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chyi_ty"))

from corrections import merge, question_errors


def errors(ref, status=(), parents=(), page=None):
    people = {"I1": {"events": [{"type": "BIRT"}], "parents_family": ["F1"]}}
    families = {"F1": {"events": []}}
    fix = {"status": [dict(id=i, event=e, status=s) for i, e, s in status], "names": {},
           "parents": dict.fromkeys(parents, "assumed"), "questions": {}}
    if page is None:
        fix["questions"] = {"I1": ["a plain question", {"text": "?", "closes": [ref]}]}
    return question_errors(fix, {"Page.md": page} if page else {}, people, families)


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

    def test_marker_on_a_page(self):
        found = errors(None, [("I1", "BIRT", "proven")], page="x\n| ? %%closes: F1 MARR, I1 BIRT%% |")
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].startswith("Page.md:2: I1 BIRT"))

    def test_typo(self):
        self.assertIn("no person", errors("I9 BIRT")[0])
        self.assertIn("no fact", errors("I1 BRIT")[0])

    def test_one_section_in_one_file(self):
        with self.assertRaises(ValueError):
            merge({"a.json": '{"facts": []}', "b.json": '{"facts": []}'})


if __name__ == "__main__":
    unittest.main()
