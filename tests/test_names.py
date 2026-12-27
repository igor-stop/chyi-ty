#!/usr/bin/env python3
"""Tests of the rule that gives a woman her father's surname as the birth surname.

    python3 -m unittest discover -s tests
"""
import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chyi_ty"))
from build import daughter_surname, fill_birth_surnames


def family(daughter, father="Коваль", sex="F"):
    """A father and one child; returns the child after the rule has run."""
    dad = {"sex": "M", "name": f"Іван {father}", "names": {"GIVN": "Іван", "SURN": father} if father else {"GIVN": "Іван"},
           "parents_family": []}
    child = {"sex": sex, "name": "", "names": dict(daughter), "parents_family": ["F1"]}
    fill_birth_surnames({"dad": dad, "child": child}, {"F1": {"husband": ["dad"]}})
    return child


class DaughterSurname(unittest.TestCase):
    def test_forms(self):
        for father, daughter in (("Бондаренко", "Бондаренко"), ("Галка", "Галка"), ("Лимар", "Лимар"),
                                 ("Зелений", "Зелена"), ("Лісовий", "Лісова"), ("Яблунський", "Яблунська"),
                                 ("Дубский", "Дубская"), ("Белый", "Белая"), ("Петров", "Петрова")):
            self.assertEqual(daughter_surname(father), daughter)


class FillBirthSurnames(unittest.TestCase):
    def test_empty_surname_is_filled(self):
        child = family({"GIVN": "Анна", "_MARNM": "Гончар"})
        self.assertEqual(child["names"], {"GIVN": "Анна", "SURN": "Коваль", "_MARNM": "Гончар"})
        self.assertEqual(child["name"], "Анна Коваль")

    def test_unknown_given_name(self):
        self.assertEqual(family({})["name"], "? Коваль")

    def test_married_name_in_place_of_birth_surname_is_replaced(self):
        child = family({"GIVN": "Галина", "SURN": "Калина", "_MARNM": "Калина"}, father="Зелений")
        self.assertEqual(child["names"]["SURN"], "Зелена")

    def test_own_surname_is_kept(self):
        for names in ({"GIVN": "Анна", "SURN": "Мельник"}, {"GIVN": "Анна", "SURN": "Мельник", "_MARNM": "Гончар"},
                      {"GIVN": "Анна", "SURN": "Коваль", "_MARNM": "Коваль"}):
            self.assertEqual(family(names)["names"], names)

    def test_nothing_to_take_from(self):
        for father in (None, "?"):
            self.assertNotIn("SURN", family({"GIVN": "Анна"}, father=father)["names"])

    def test_sons_are_not_touched(self):
        self.assertNotIn("SURN", family({"GIVN": "Петро"}, sex="M")["names"])


if __name__ == "__main__":
    unittest.main()
