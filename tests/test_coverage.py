import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chyi_ty"))
from coverage import coverage_errors

ROW = {"place": "Вигадане", "book": "група 1", "how": "images", "images": "50", "section": "народження 1880",
       "looked_for": "Прикладенко", "result": "немає", "surnames": [], "date": "2026-12-26"}


class Coverage(unittest.TestCase):
    def errors(self, **change):
        row = {k: v for k, v in {**ROW, **change}.items() if v != "drop"}
        return coverage_errors([row], {"Вигадане"})

    def test_complete_rows(self):
        self.assertEqual(self.errors(), [])
        self.assertEqual(self.errors(surnames=None), [])
        self.assertEqual(self.errors(how="index", images="drop", surnames="drop"), [])

    def test_incomplete_rows(self):
        for change in ({"images": "drop"}, {"surnames": "drop"}, {"surnames": "Прикладенко"}, {"section": "drop"},
                       {"date": "26.12.2026"}, {"place": "Піски"}, {"how": "browser"}, {"how": "index"}, {"typo": 1}):
            self.assertTrue(self.errors(**change), change)


if __name__ == "__main__":
    unittest.main()
