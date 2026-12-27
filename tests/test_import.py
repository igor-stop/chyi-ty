#!/usr/bin/env python3
"""The import of a GEDCOM file, on an invented family (testdata/family.ged)."""
import http.server, json, os, re, shutil, subprocess, sys, tempfile, threading, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chyi_ty"))
from roundtrip import differences

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent / "chyi_ty"


def run(tool, *args, vault=None):
    env = dict(os.environ, **({"CHYI_TY_VAULT": str(vault)} if vault else {}))
    r = subprocess.run([sys.executable, str(TOOLS / tool), *map(str, args)], capture_output=True, text=True, env=env)
    return r.returncode, r.stdout + r.stderr


class Import(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.dir)
        source = cls.dir / "gedcom" / "from"
        (source / "pictures").mkdir(parents=True)
        shutil.copy(HERE / "testdata" / "family.ged", source)
        for name in ("pictures/ostap.jpg", "pictures/metric.jpg"):
            (source / name).write_bytes(name.encode())  # not real pictures, the tools only move them
        (cls.dir / "secret.jpg").write_bytes(b"outside the folder of the GEDCOM")
        cls.vault = cls.dir / "tree"
        cls.imported = cls.make(source / "family.ged", cls.vault)

    @classmethod
    def make(cls, gedcom, vault, *args):
        """Import and build. Returns what the two printed."""
        code, out = run("import_gedcom.py", gedcom, vault, *args)
        assert code == 0, out
        code, built = run("build.py", "--scope", "all", vault=vault)
        assert code == 0 and "WARNING" not in built, built
        subprocess.run(["git", "-C", str(vault), "add", "-A"], check=True)
        return out

    def page(self, name):
        found = [f for f in (self.vault / "People").glob("*.md") if f.name.startswith(name)]
        self.assertEqual(len(found), 1, f"{name}: {found}")
        return found[0].read_text(encoding="utf-8")

    def test_a_new_year_renames_the_page(self):
        copy = self.dir / "renamed"
        shutil.copytree(self.vault, copy)
        old = next(f for f in (copy / "People").glob("Панас Прикладенко*.md")).stem
        (copy / "Notes.md").write_text(f"See [[{old}|Панаса]].\n", encoding="utf-8")
        ident = re.search(r'myheritage_id: "?(\w+)', (copy / "People" / f"{old}.md").read_text(encoding="utf-8"))
        people = json.loads((copy / "data/myheritage/people.json").read_text(encoding="utf-8"))
        ident = ident[1] if ident else next(i for i, p in people.items() if p["name"].startswith("Панас Прикладенко"))
        birth = next(e for e in people[ident]["events"] if e["type"] == "BIRT")
        birth["date"] = "1801"
        (copy / "data/myheritage/people.json").write_text(json.dumps(people, ensure_ascii=False), encoding="utf-8")
        code, out = run("build.py", vault=copy)
        self.assertEqual(code, 0, out)
        self.assertNotIn("WARNING", out)
        new = next(f for f in (copy / "People").glob("Панас Прикладенко*.md")).stem
        self.assertIn("1801", new)
        self.assertEqual((copy / "Notes.md").read_text(encoding="utf-8"), f"See [[{new}|Панаса]].\n")
        code, out = run("check.py", vault=copy)
        self.assertEqual(code, 0, out)

    def test_checks_pass(self):
        for tool in ("check.py", "check_gedcom.py"):
            code, out = run(tool, vault=self.vault)
            self.assertEqual(code, 0, out)

    def test_nothing_is_dropped(self):
        ostap = self.page("Остап Прикладенко")
        for text in ("Остап біля кузні", "«Коваль»", "коваль", "Тиміш Зразковий", "Можливий батько", "Панас Прикладенко"):
            self.assertIn(text, ostap)
        panas = self.page("Панас Прикладенко")
        for text in ("тримав пасіку, яку потім передав синові.", "Рядок, розірваний програмою.", "Перепис", "арк. 12, запис 3",
                     "[[Метрична книга села Вигаданого, 1935]]", "12 січня 1935"):
            self.assertIn(text, panas)
        solomia = self.page("Соломія Прикладенко")
        for text in ("Інше імʼя (birth): Соломія Зразкова", "_MILT: піхота", "https://example.org/solomia.jpg",
                     "Файл, якого немає: secret.jpg"):
            self.assertIn(text, solomia)
        self.assertIn("після війни", self.page("Невідома"))
        source = (self.vault / "Sources" / "Метрична книга села Вигаданого, 1935.md").read_text(encoding="utf-8")
        for text in ("Вигаданий архів", "Народився Панас", "![[P000"):
            self.assertIn(text, source)
        self.assertIn("kept as notes, no place of their own: _MILT 1", self.imported)

    def test_only_pictures_named_by_the_gedcom_folder_are_copied(self):
        copied = [f.read_bytes() for d in ("Scans", "Photos", "Portraits") for f in (self.vault / d).glob("*")]
        self.assertEqual(sorted(copied), [b"pictures/metric.jpg", b"pictures/ostap.jpg"])

    def test_new_tree_gets_rules_and_settings(self):
        for name in ("AGENTS.md", "CLAUDE.md", ".gitignore", ".claude/settings.json", ".claude/hooks/block_dna.py",
                     ".github/workflows/check.yml", ".chyi-ty/template.json",
                     ".obsidian/plugins/chyi-ty-timeline/main.js", "data/history.json"):
            self.assertTrue((self.vault / name).is_file(), name)

    def test_tree_is_found_from_a_folder_inside_it(self):
        env = {k: v for k, v in os.environ.items() if k != "CHYI_TY_VAULT"}
        r = subprocess.run([sys.executable, "-m", "chyi_ty", "check"], capture_output=True, text=True,
                           cwd=self.vault / "People", env=dict(env, PYTHONPATH=str(TOOLS.parent)))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_root(self):
        self.assertIn('"Марко"', (self.vault / "chyi-ty.json").read_text(encoding="utf-8"))

    def test_a_tree_is_never_overwritten(self):
        code, out = run("import_gedcom.py", HERE / "testdata" / "family.ged", self.vault)
        self.assertNotEqual(code, 0)
        self.assertIn("only starts a new tree", out)

    def test_own_export_comes_back_whole(self):
        code, out = run("gedcom.py", "--out", self.dir / "first", vault=self.vault)
        self.assertEqual(code, 0, out)
        again = self.dir / "again"
        self.make(self.dir / "first" / "tree-local.ged", again, "--media", self.vault, "--root", "Марко Прикладенко")
        code, out = run("gedcom.py", "--out", self.dir / "second", vault=again)
        self.assertEqual(code, 0, out)
        self.assertEqual(differences(self.dir / "first" / "tree-local.ged",
                                     self.dir / "second" / "tree-local.ged"), [])
        code, out = run("check.py", vault=again)
        self.assertEqual(code, 0, out)


class Pictures(http.server.BaseHTTPRequestHandler):
    """Two pictures; any other link answers with a page, as an expired one does."""
    def do_GET(self):
        picture = self.path.endswith("/photo")
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg" if picture else "text/html")
        self.end_headers()
        self.wfile.write(self.path.encode())

    def log_message(self, *args):
        pass


class MyHeritage(unittest.TestCase):
    """A file the way MyHeritage writes it (testdata/myheritage.ged)."""
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.dir)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pictures)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        text = (HERE / "testdata" / "myheritage.ged").read_text(encoding="utf-8")
        cls.gedcom = cls.dir / "export.ged"
        cls.gedcom.write_text(text.replace("@SERVER@", f"http://127.0.0.1:{server.server_port}"), encoding="utf-8")
        cls.vault = cls.dir / "tree"
        cls.imported = cls.make(cls.vault, "--download")

    @classmethod
    def make(cls, vault, *args):
        env = dict(os.environ, no_proxy="127.0.0.1", NO_PROXY="127.0.0.1")
        r = subprocess.run([sys.executable, str(TOOLS / "import_gedcom.py"), str(cls.gedcom), str(vault), *args],
                           capture_output=True, text=True, env=env)
        assert r.returncode == 0, r.stdout + r.stderr
        code, built = run("build.py", "--scope", "all", vault=vault)
        assert code == 0 and "WARNING" not in built, built
        subprocess.run(["git", "-C", str(vault), "add", "-A"], check=True)
        return r.stdout

    def person(self, vault=None):
        return next(((vault or self.vault) / "People").glob("Марко*.md")).read_text(encoding="utf-8")

    def pictures(self, vault):
        return {f.name: f.read_bytes() for d in ("Scans", "Photos", "Portraits") for f in (vault / d).glob("*")}

    def test_checks_pass(self):
        for tool in ("check.py", "check_gedcom.py"):
            code, out = run(tool, vault=self.vault)
            self.assertEqual(code, 0, out)

    def test_pictures_are_downloaded(self):
        self.assertEqual(self.pictures(self.vault), {"P500001.jpg": b"/a/photo", "P500002.jpg": b"/b/photo"})
        media = json.loads((self.vault / "data/myheritage/media.json").read_text(encoding="utf-8"))
        self.assertEqual(media["P500001"]["cutout_of"], "P500002")
        self.assertIn("/gone", self.person())  # a dead link is not lost
        self.assertIn("1 downloads failed", self.imported)

    def test_pictures_are_found_by_their_number(self):
        folder = self.dir / "saved"
        (folder / "media").mkdir(parents=True)
        (folder / "media" / "P500002.jpg").write_bytes(b"saved before")
        vault = self.dir / "from-folder"
        out = self.make(vault, "--media", str(folder))
        self.assertEqual(self.pictures(vault), {"P500002.jpg": b"saved before"})
        self.assertIn("2 pictures are web links", out)

    def test_html_becomes_text(self):
        page = self.person()
        for text in ("Шив валянки & чоботи.", "Потім їздовий.", "Двічі екранована нотатка & все", "Піхота"):
            self.assertIn(text, page)
        source = (self.vault / "Sources" / "Книга памʼяті села Вигаданого.md").read_text(encoding="utf-8")
        self.assertIn("сайт книги (https://example.org/book)", source)
        for text in (page, source):
            self.assertIsNone(re.search(r"<br|<p>|&nbsp;|&lt;|&amp;", text), text)

    def test_other_trees_are_not_sources(self):
        self.assertEqual([f.stem for f in (self.vault / "Sources").glob("*.md")], ["Книга памʼяті села Вигаданого"])
        self.assertNotIn("Web Site", self.person())
        trees = (self.vault / "Other Trees.md").read_text(encoding="utf-8")
        for text in ("## Vyhadani Web Site (Одарка Вигадана)", "## FamilySearch Family Tree", "Марко Прикладенко (I1)",
                     "person-1_EXAMPLE", "Батьки: Панас Прикладенко", "tree/person/EXAMPLE"):
            self.assertIn(text, trees)
        self.assertEqual(trees.count("## Vyhadani"), 1)
        self.assertNotIn("Smart Match", trees)

    def test_names(self):
        self.assertIn("Військова служба", self.person())
        self.assertIn("name_genitive", self.imported)


if __name__ == "__main__":
    unittest.main()
