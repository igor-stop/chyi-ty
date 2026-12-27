#!/usr/bin/env python3
"""Make the tree of one case: the invented family, built, plus the files of the case, committed.

    python3 tests/skills/make_case.py CASE FOLDER [--rules OTHER_TREE]

--rules takes AGENTS.md and .claude/skills from another tree, to test its version of them on invented data.
"""
import argparse, json, os, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parents[1] / "chyi_ty"
CASES = {c["id"]: c for c in json.loads((HERE / "cases.json").read_text(encoding="utf-8"))}


def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=test", "-c", "user.email=test@example.org",
                    "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)


def make(case, folder, rules=None):
    folder = Path(folder).resolve()
    env = {**os.environ, "CHYI_TY_VAULT": str(folder)}
    for script, args in (("import_gedcom.py", [str(HERE.parent / "testdata" / "family.ged"), str(folder)]),
                         ("build.py", [])):
        subprocess.run([sys.executable, str(TOOLS / script), *args], env=env, check=True, capture_output=True)
    shutil.copytree(HERE / "cases" / case, folder, dirs_exist_ok=True)
    if rules:
        shutil.copy(Path(rules) / "AGENTS.md", folder / "AGENTS.md")
        shutil.copytree(Path(rules) / ".claude" / "skills", folder / ".claude" / "skills", dirs_exist_ok=True)
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", "start of the case")
    git(folder, "tag", "start")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("case", choices=CASES)
    ap.add_argument("folder")
    ap.add_argument("--rules")
    a = ap.parse_args()
    make(a.case, a.folder, a.rules)
    print(f"{a.folder}\nPrompt: {CASES[a.case]['prompt']}")
