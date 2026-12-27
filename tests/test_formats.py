import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chyi_ty"))
from formats import corrections_errors, places_errors

PLACE = {"name": "Вигадане", "match": ["Вигадане"],
         "records": {"parish": "Покровська церква", "source": "опис", "books": [["1880", "народження", "1-1-1", "немає"]]}}


class Formats(unittest.TestCase):
    def test_right_shapes(self):
        self.assertEqual(places_errors([PLACE, {"name": "Приклади", "match": []}]), [])
        self.assertEqual(corrections_errors({"people": {"N1": {"given": "Явдоха", "sex": "F"}},
                                             "families": {"FN1": {"wife": ["N1"]}},
                                             "media": {"N0001": {"file": "Scans/N0001.png"}}}), [])

    def test_wrong_records(self):
        for records in (["шлюби 1956: book.md"], [{"what": "шлюби"}], {"parish": "x"},
                        {"parish": "x", "source": "y", "books": [["1880"]]}, {"parish": "x", "source": "y", "years": 1}):
            self.assertTrue(places_errors([PLACE | {"records": records}]), records)

    def test_wrong_corrections(self):
        for fixes in ({"people": {"N1": {"sex": "F"}}}, {"people": {"N1": {"given": "Явдоха", "sex": "F", "events": []}}},
                      {"families": {"FN1": {"events": []}}}, {"families": {"FN1": {"wife": "N1"}}},
                      {"media": {"N0001": {}}}):
            self.assertTrue(corrections_errors(fixes), fixes)


if __name__ == "__main__":
    unittest.main()
