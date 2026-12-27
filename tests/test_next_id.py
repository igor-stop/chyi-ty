import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chyi_ty"))

from next_id import free, numbers


class NextId(unittest.TestCase):
    def test_highest_of_all_versions(self):
        a = numbers({"people": {"N9": 1, "I1": 1}, "families": {"FN2": 1, "F1": 1}, "media": {"N0007": 1}},
                    ["Scans/P1.jpg"])
        b = numbers({"people": {"N10": 1}}, ["Scans/N0012.png", "Photos/N0003.jpg"])
        self.assertEqual(free([a, b]), {"people": "N11", "families": "FN3", "media": "N0013"})


if __name__ == "__main__":
    unittest.main()
