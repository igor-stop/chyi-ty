#!/usr/bin/env python3
"""A tree started without a GEDCOM, and the update of the files the tools put into a tree."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chyi_ty"))
from update import NEW, STATE, sync

TOOLS = Path(__file__).resolve().parent.parent / "chyi_ty"
# me, then father, mother, father's parents (the grandmother skipped), mother's parents skipped
ANSWERS = ["Марко Остапович Прикладенко", "m", "17.05.1990", "Вигадане", "Марка",
           "Остап Прикладенко", "~1962", "",
           "Соломія Зразкова", "", "",
           "Панас Прикладенко", "1935", "Вигадане",
           "", "", ""]


def run(tool, *args, vault=None, answers=None):
    env = dict(os.environ, **({"CHYI_TY_VAULT": str(vault)} if vault else {}))
    r = subprocess.run([sys.executable, str(TOOLS / tool), *map(str, args)], capture_output=True, text=True, env=env,
                       input=answers, encoding="utf-8")
    return r.returncode, r.stdout + r.stderr


class Tree(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.tree = self.dir / "tree"


class Init(Tree):
    def test_tree_from_answers(self):
        code, out = run("init.py", self.tree, answers="\n".join(ANSWERS) + "\n")
        self.assertEqual(code, 0, out)
        code, out = run("build.py", vault=self.tree)
        self.assertTrue(code == 0 and "WARNING" not in out, out)
        subprocess.run(["git", "-C", str(self.tree), "add", "-A"], check=True)
        for tool in ("check.py", "check_gedcom.py"):
            code, out = run(tool, vault=self.tree)
            self.assertEqual(code, 0, out)
        names = sorted(f.stem.split(" (")[0] for f in (self.tree / "People").glob("*.md"))
        self.assertEqual(len(names), 4, names)
        mark = json.loads((self.tree / "chyi-ty.json").read_text(encoding="utf-8"))["root"]
        self.assertEqual((mark["name"], mark["name_genitive"]), ("Марко Остапович", "Марка"))

    def test_nothing_is_written_when_the_answers_end(self):
        code, out = run("init.py", self.tree, answers="Марко Прикладенко\n")
        self.assertNotEqual(code, 0)
        self.assertFalse(self.tree.exists(), out)


class NewTree(Tree):
    def test_branch_is_main_and_check_changes_asks_for_a_commit(self):
        code, out = run("init.py", self.tree, answers="\n".join(ANSWERS) + "\n")
        self.assertEqual(code, 0, out)
        head = subprocess.run(["git", "-C", str(self.tree), "symbolic-ref", "HEAD"], capture_output=True, text=True)
        self.assertEqual(head.stdout.strip(), "refs/heads/main")
        code, out = run("check_changes.py", "HEAD", vault=self.tree)
        self.assertNotEqual(code, 0)
        self.assertIn("Commit the tree first", out)
        self.assertNotIn("Traceback", out)


class Doctor(Tree):
    def test_says_what_is_missing_until_it_is_there(self):
        code, out = run("init.py", self.tree, answers="\n".join(ANSWERS) + "\n")
        self.assertEqual(code, 0, out)
        code, out = run("doctor.py", vault=self.tree)
        self.assertEqual(code, 1, out)
        for text in ("nothing is committed", "Chronos Timeline is not installed", "Chyi Ty Timeline is not enabled",
                     "CSS snippet timeline is off"):
            self.assertIn(text, out)
        obsidian = self.tree / ".obsidian"
        for i in ("chronos", "maps", "charted-roots"):
            (obsidian / "plugins" / i).mkdir()
            (obsidian / "plugins" / i / "manifest.json").write_text('{"version": "1.2.3"}', encoding="utf-8")
        (obsidian / "community-plugins.json").write_text('["chronos", "maps", "charted-roots", "chyi-ty-timeline"]', encoding="utf-8")
        (obsidian / "appearance.json").write_text('{"enabledCssSnippets": ["timeline"]}', encoding="utf-8")
        git = ["git", "-C", str(self.tree), "-c", "user.name=t", "-c", "user.email=t@example.org"]
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-q", "-m", "tree"], check=True)
        code, out = run("doctor.py", vault=self.tree)
        self.assertEqual(code, 0, out)
        self.assertIn("Chronos Timeline 1.2.3", out)
        self.assertNotIn("Прикладенко", out)


class Update(Tree):
    def read(self, rel):
        return (self.tree / rel).read_text(encoding="utf-8")

    def write(self, rel, text):
        (self.tree / rel).write_text(text, encoding="utf-8")

    def older(self, rel, old):
        """Pretend the previous version of the tools had `old` in this file."""
        state = json.loads(self.read(STATE))
        state["files"][rel] = old
        self.write(STATE, json.dumps(state))

    def setUp(self):
        super().setUp()
        sync(self.tree, "a" * 40)
        self.rules = self.read("AGENTS.md")

    def test_second_update_changes_nothing(self):
        self.assertFalse(any(sync(self.tree, "a" * 40).values()))

    def test_version_of_the_checks_follows(self):
        self.assertIn("chyi-ty@" + "a" * 40, self.read(".github/workflows/check.yml"))
        self.assertEqual(sync(self.tree, "b" * 40)["updated"], [".github/workflows/check.yml"])
        self.assertIn("chyi-ty@" + "b" * 40, self.read(".github/workflows/check.yml"))

    def test_version_of_the_checks_follows_in_a_changed_workflow(self):
        rel = ".github/workflows/check.yml"
        self.write(rel, self.read(rel) + "\n      - run: echo our own step\n")
        done = sync(self.tree, "b" * 40)
        self.assertEqual((done["merged"] + done["updated"], done["kept"]), ([rel], []))
        self.assertIn("chyi-ty@" + "b" * 40, self.read(rel))
        self.assertIn("our own step", self.read(rel))
        self.assertFalse(any(sync(self.tree, "b" * 40).values()))

    def test_untouched_file_is_replaced(self):
        self.older("AGENTS.md", "old rules\n")
        self.write("AGENTS.md", "old rules\n")
        self.assertEqual(sync(self.tree, "a" * 40)["updated"], ["AGENTS.md"])
        self.assertEqual(self.read("AGENTS.md"), self.rules)

    def test_own_changes_are_merged(self):
        old = self.rules.replace("# Rules for AI", "# Old title")
        self.older("AGENTS.md", old)
        self.write("AGENTS.md", old + "\nOur own rule.\n")
        self.assertEqual(sync(self.tree, "a" * 40)["merged"], ["AGENTS.md"])
        self.assertEqual(self.read("AGENTS.md"), self.rules + "\nOur own rule.\n")

    def test_conflict_keeps_the_file_of_the_owner(self):
        self.older("AGENTS.md", self.rules.replace("# Rules for AI", "# Old title"))
        self.write("AGENTS.md", self.rules.replace("# Rules for AI", "# My title"))
        self.assertEqual(sync(self.tree, "a" * 40)["kept"], ["AGENTS.md"])
        self.assertIn("# My title", self.read("AGENTS.md"))
        self.assertEqual(self.read(f"{NEW}/AGENTS.md"), self.rules)

    def test_file_of_unknown_origin_is_kept(self):
        (self.tree / STATE).unlink()
        self.write("CLAUDE.md", "my own\n")
        self.assertEqual(sync(self.tree, "a" * 40)["kept"], ["CLAUDE.md"])
        self.assertEqual(self.read("CLAUDE.md"), "my own\n")

    def test_a_deleted_file_stays_deleted(self):
        (self.tree / "AGENTS.md").unlink()
        self.assertFalse(any(sync(self.tree, "a" * 40).values()))
        self.assertFalse((self.tree / "AGENTS.md").exists())

    def test_data_of_the_owner_is_never_updated(self):
        self.write("data/history.json", '{"events": []}\n')
        self.older("data/history.json", "{}\n")
        self.assertFalse(any(sync(self.tree, "a" * 40).values()))


if __name__ == "__main__":
    unittest.main()
