#!/usr/bin/env python3
"""Where a person, a family or a phrase is written by hand, so that a changed fact is not left behind.

    chyi-ty mentions I123            a person or family: their number, page title, name and cr_id
    chyi-ty mentions "Some words"    any text

Lists the lines of the corrections, the other data files and the pages a person wrote or edited.
Generated text is left out: chyi-ty build updates it. The export and DNA folders are not read.
A name in another grammatical case is not found, search for it as text.
"""
import argparse, re, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import BASE, ROOT, Tree, Vault, cr_id


def files():
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                         capture_output=True, check=True).stdout.decode("utf-8")
    for name in sorted(set(filter(None, out.split("\0")))):
        parts = Path(name).parts
        if any("dna" in x.casefold() for x in parts) or parts[0] in (".generated", ".chyi-ty", ".claude", "tests"):
            continue
        if parts[:2] == ("data", "myheritage") or Path(name).suffix not in (".md", ".json") or not (ROOT / name).is_file():
            continue
        yield name


def hand_lines(name):
    """(number, line) of everything in the file that the generator did not write."""
    lines = (ROOT / name).read_text(encoding="utf-8").splitlines()
    base = BASE / name
    made = set(base.read_text(encoding="utf-8").splitlines()) if base.is_file() else set()
    return [(n, line) for n, line in enumerate(lines, 1) if line not in made]


def patterns(what, vault):
    """Regular expressions that find one thing."""
    t = vault.t
    if what not in t.P and what not in t.F:
        return [re.escape(what)]
    people = [what] if what in t.P else t.spouses(what)
    out = [rf"(?<!\w){re.escape(what)}(?!\d)"]
    if what in t.P:
        out.append(re.escape(cr_id(what)))
    for i in people if what in t.P else []:
        out += [re.escape(x) for x in {vault.title.get(i), vault.display(i)} if x]
    return out


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("what", nargs="+", help="numbers of people or families, or text")
    args = a.parse_args()
    vault = Vault(Tree("all"), None)
    pattern = re.compile("|".join(p for w in args.what for p in patterns(w, vault)), re.I)
    count = 0
    for name in files():
        for n, line in hand_lines(name):
            found = pattern.search(line)
            if found:
                start = max(found.start() - 60, 0)
                print(f"{name}:{n}: {line[start:start + 160].strip()}")
                count += 1
    print(f"lines written by hand: {count}")


if __name__ == "__main__":
    main()
