#!/usr/bin/env python3
"""Start a new family tree without a GEDCOM file, from the people you know.

    chyi-ty init NEW_FOLDER
    cd NEW_FOLDER && chyi-ty build

Asks about you, your parents and grandparents. Enter skips what you do not know; more people and facts
can be added later. The answers can also be piped in, one per line.
"""
import argparse, re, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_gedcom import Import, check_new

MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()


def ask(question):
    try:
        answer = input(f"{question}: ")
    except EOFError:
        raise SystemExit("\nno more answers, nothing is written")
    return " ".join(answer.split())


def gedcom_date(s):
    """1950, ~1950 or 17.05.1950 as a GEDCOM date; None when it is something else."""
    if m := re.fullmatch(r"(~?)\s*(\d{4})", s):
        return ("ABT " if m[1] else "") + m[2]
    if m := re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", s):
        if 1 <= int(m[1]) <= 31 and 1 <= int(m[2]) <= 12:
            return f"{int(m[1])} {MONTHS[int(m[2]) - 1]} {m[3]}"
    return None


def person(who, sex, required=False):
    """What is known about one person, or None."""
    name = ask(f"\n{who}: name, patronymic and surname").replace("/", "")
    while required and not name:
        name = ask(f"{who}: name and surname (needed)").replace("/", "")
    if not name:
        return None
    words = name.split()
    given, surname = (" ".join(words[:-1]), words[-1]) if len(words) > 1 else (name, "")
    while sex not in ("M", "F"):
        sex = ask("Sex, m or f").upper()
    date = ask("Born: year, ~year or dd.mm.yyyy")
    while date and not gedcom_date(date):
        date = ask("Like 1950, ~1950 or 17.05.1950, or Enter to skip")
    return dict(given=given, surname=surname, sex=sex, date=date and gedcom_date(date), place=ask("Born in (village or town)"))


def questions():
    """(people by number, families as (father, mother, child), genitive name)"""
    people, families = [], []

    def add(who, sex, required=False):
        p = person(who, sex, required)
        if p:
            people.append(p)
            return len(people)

    me = add("You (or whom the tree is for)", None, True)
    genitive = ask("Their given name in the genitive, for Ukrainian text (for example Марка)")

    def parents(child, whose):
        father = add(f"{whose}father", "M")
        mother = add(f"{whose}mother (surname at birth)", "F")
        if father or mother:
            families.append((father, mother, child))
        return father, mother

    father, mother = parents(me, "Your ")
    if father:
        parents(father, "Your father's ")
    if mother:
        parents(mother, "Your mother's ")
    return people, families, genitive


def gedcom(people, families):
    lines = ["0 HEAD", "1 SOUR CHYI_TY_INIT", "1 CHAR UTF-8"]
    for n, p in enumerate(people, 1):
        lines += [f"0 @I{n}@ INDI", f"1 NAME {p['given']} /{p['surname']}/", f"1 SEX {p['sex']}"]
        if p["date"] or p["place"]:
            lines.append("1 BIRT")
            lines += [f"2 DATE {p['date']}"] if p["date"] else []
            lines += [f"2 PLAC {p['place']}"] if p["place"] else []
        lines += [f"1 FAMC @F{f}@" for f, fam in enumerate(families, 1) if fam[2] == n]
        lines += [f"1 FAMS @F{f}@" for f, fam in enumerate(families, 1) if n in fam[:2]]
    for f, (father, mother, child) in enumerate(families, 1):
        lines.append(f"0 @F{f}@ FAM")
        lines += [f"1 HUSB @I{father}@"] if father else []
        lines += [f"1 WIFE @I{mother}@"] if mother else []
        lines.append(f"1 CHIL @I{child}@")
    return "\n".join([*lines, "0 TRLR", ""])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path, help="a new or empty folder for the tree")
    args = ap.parse_args()
    check_new(args.folder)
    people, families, genitive = questions()
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "init.ged"
        source.write_text(gedcom(people, families), encoding="utf-8")
        tree = Import(source, args.folder)
        tree.convert()
        tree.write(tree.root("I1"), genitive or None)
    print(f"\npeople {len(people)}. Now run: cd {args.folder} && chyi-ty build")


if __name__ == "__main__":
    main()
