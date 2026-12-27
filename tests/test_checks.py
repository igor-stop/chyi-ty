#!/usr/bin/env python3
"""What keeps a changed tree consistent: pages with nothing behind them, conflicts, titles, mentions."""
import json, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_update import run

GEDCOM = Path(__file__).resolve().parent / "testdata" / "family.ged"


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.template)
        for args in (("import_gedcom.py", GEDCOM, cls.template / "tree"), ("build.py",)):
            code, out = run(*args, vault=cls.template / "tree")
            assert not code, out

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.tree = self.dir / "tree"
        shutil.copytree(self.template / "tree", self.tree, symlinks=True)
        self.people = json.loads((self.tree / "data/myheritage/people.json").read_text(encoding="utf-8"))

    def tool(self, *args, code=0):
        got, out = run(*args, vault=self.tree)
        self.assertEqual(got, code, out)
        return out

    def someone_childless(self):
        families = json.loads((self.tree / "data/myheritage/families.json").read_text(encoding="utf-8"))
        parents = {i for f in families.values() if f["children"] for i in f["husband"] + f["wife"]}
        views = json.loads((self.tree / "data/views.json").read_text(encoding="utf-8"))
        root = json.loads((self.tree / "chyi-ty.json").read_text(encoding="utf-8"))["root"]["id"]
        taken = {root} | {b["root"] for b in views["branches"]}
        return next(i for i in self.people if i not in parents | taken)

    def remove(self, i):
        f = self.tree / "data/corrections/people.json"
        data = json.loads(f.read_text(encoding="utf-8"))
        data.setdefault("removed_people", {})["ids"] = [i]
        f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def pages(self):
        return {p.name for p in (self.tree / "People").glob("*.md")}

    def test_page_of_a_removed_person_goes(self):
        before = self.pages()
        self.remove(self.someone_childless())
        out = self.tool("build.py", "--strict")
        self.assertIn("removed People/", out)
        self.assertEqual(len(before - self.pages()), 1)

    def test_edited_page_of_a_removed_person_stays(self):
        i = self.someone_childless()
        for page in (self.tree / "People").glob("*.md"):
            page.write_text(page.read_text(encoding="utf-8") + "\nmy note\n", encoding="utf-8")
        before = self.pages()
        self.remove(i)
        out = self.tool("build.py", "--strict", code=1)
        self.assertIn("edited by hand", out)
        self.assertEqual(before, self.pages())

    def test_a_smaller_scope_removes_nothing(self):
        before = self.pages()
        self.tool("build.py", "--scope", "direct")
        self.assertEqual(before, self.pages())

    def test_conflict_can_be_accepted(self):
        page = self.tree / "Open Questions.md"
        page.write_text("mine\n", encoding="utf-8")
        base = self.tree / ".generated/Open Questions.md"
        base.write_text("something older\n", encoding="utf-8")
        self.assertIn("--keep", self.tool("build.py", "--strict", code=1))
        self.tool("build.py", "--strict", "--keep", "Open Questions.md")
        self.tool("build.py", "--strict")
        self.assertEqual(page.read_text(encoding="utf-8"), "mine\n")
        self.tool("build.py", "--keep", "Nothing.md", code=1)

    def test_title_with_a_year_the_page_lost(self):
        page = next(p for p in (self.tree / "People").glob("*.md") if re.search(r"\(\D*\d{4}", p.stem))
        page.write_text(re.sub(r'^(born|died): .*\n', "", page.read_text(encoding="utf-8"), flags=re.M), encoding="utf-8")
        self.assertIn("warning: " + page.stem, run("check.py", vault=self.tree)[1])

    def test_mentions(self):
        i, person = next(iter(self.people.items()))
        note = self.tree / "Search Log" / "Note.md"
        note.parent.mkdir(exist_ok=True)
        note.write_text(f"Looked for {person['name']}.\nAlso {i}0 is another number.\n", encoding="utf-8")
        hidden = self.tree / "data" / "dna" / "matches.md"
        hidden.parent.mkdir(exist_ok=True)
        hidden.write_text(f"{person['name']}\n", encoding="utf-8")
        out = self.tool("mentions.py", i)
        self.assertIn("Search Log/Note.md:1:", out)
        self.assertNotIn("Note.md:2:", out)
        self.assertNotIn("dna", out)
        self.assertNotIn("People/", out)  # generated text updates itself


if __name__ == "__main__":
    unittest.main()
