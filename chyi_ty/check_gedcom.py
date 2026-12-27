#!/usr/bin/env python3
"""Read the exported GEDCOM back and compare it with the pages: nothing may be lost.

    chyi-ty check-gedcom                 export into a temporary folder and check it
    chyi-ty check-gedcom FILE.ged        check a file, for example one exported again by another program

It has its own reader and its own reading of the pages, so that a mistake in gedcom.py shows up.
"""
import re, subprocess, sys, tempfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pages import MEDIA_DIRS, properties
from vault import ROOT, TOOLS
from views import GENERATED



def read(path):
    """Records as nested [tag, value, children, xref], with CONC and CONT joined."""
    records, stack = [], []
    for n, line in enumerate(Path(path).read_bytes().decode("utf-8-sig").splitlines(), 1):
        if len(line.encode()) > 255:
            sys.exit(f"line {n} is longer than 255 bytes")
        m = re.fullmatch(r"(\d+) (?:@([^@ ]+)@ )?(\w+)(?: (.*))?", line)
        if not m:
            sys.exit(f"line {n} is not GEDCOM: {line[:80]}")
        level, xref, tag, value = int(m[1]), m[2], m[3], m[4] or ""
        if not re.fullmatch(r"@[^@ ]+@", value):
            value = value.replace("@@", "@")
        if level > len(stack):
            sys.exit(f"line {n} skips a level")
        del stack[level:]
        if tag in ("CONC", "CONT"):
            stack[-1][1] += ("\n" if tag == "CONT" else "") + value
            continue
        node = [tag, value, [], xref]
        (stack[-1][2] if stack else records).append(node)
        stack.append(node)
    return records


def walk(node):
    yield node
    for child in node[2]:
        yield from walk(child)


def find(node, tag):
    return [c for c in node[2] if c[0] == tag]


def first(node, tag):
    return next((c[1] for c in find(node, tag)), "")


def squash(s):
    """Only letters and digits, so that markup and line breaks do not matter."""
    return re.sub(r"[\W_]+", "", s).casefold()


def pieces(line):
    """The parts of a page line that have to be found in the GEDCOM: link labels and the text between links."""
    line = re.sub(r"!\[\[[^\]]*\]\]", "\0", line)
    line = re.sub(r"\[\[[^\]|]*\|([^\]]*)\]\]|\[\[([^\]]*)\]\]", lambda m: f"\0{m[1] or m[2]}\0", line)
    line = re.sub(r"\[[^\]\[]*\]\(<?(https?://[^>)\s]+)>?\)", "\0\\1\0", line)
    line = re.sub(r"^(>\s?)+(\[!\w+\][+-]?)?|^\s*(- |#{1,6} )", "", line)
    return [p for p in line.split("\0") if squash(p)]


MONTHS = ["", "січ", "лют", "берез", "квіт", "трав", "черв", "лип", "серп", "верес", "жовт", "листопад", "груд"]
MONTHS_EN = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()


def property_date(s):
    """A born/died property (YYYY-MM-DD or a GEDCOM form) as a GEDCOM date."""
    if day := re.fullmatch(r"(\d{1,2}) (\D+)", s):  # a day with no year, the month in words
        month = next((n for n, stem in enumerate(MONTHS) if n and day[2].casefold().startswith(stem)), 0)
        if month:
            return f"{day[1]} {MONTHS_EN[month - 1]}"
    m = re.fullmatch(r"(\d{4})(?:-(\d\d))?(?:-(\d\d))?", s)
    if not m:
        return s
    return " ".join(x for x in (m[3] and str(int(m[3])), m[2] and MONTHS_EN[int(m[2]) - 1], m[1]) if x)


def main():
    if len(sys.argv) > 1:
        path = sys.argv[1]
    else:
        tmp = tempfile.mkdtemp()
        subprocess.run([sys.executable, str(TOOLS / "gedcom.py"), "--out", tmp], check=True)
        path = Path(tmp) / "tree-local.ged"
    records = read(path)
    by_xref = {r[3]: r for r in records if r[3]}
    problems = []

    for r in records:
        for node in walk(r):
            if m := re.fullmatch(r"@([^@ ]+)@", node[1]):
                if m[1] not in by_xref:
                    problems.append(f"{r[3]}: pointer to a missing record {node[1]}")

    people = {first(r, "REFN"): r for r in records if r[0] == "INDI"}
    sources = {first(r, "REFN"): r for r in records if r[0] == "SOUR"}
    families = {r[3]: r for r in records if r[0] == "FAM"}
    files = {Path(c[1].split("?")[0]).name for r in records for c in walk(r) if c[0] == "FILE"}

    pages = {}
    for folder in ("People", "Sources"):
        for f in sorted((ROOT / folder).glob("**/*.md")):
            text = f.read_text(encoding="utf-8").replace("\r\n", "\n")
            pages[f.stem] = (folder, properties(text), re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S))
    person = {title: people.get(p["cr_id"]) for title, (d, p, _) in pages.items() if d == "People"}
    problems += [f"{t}: no person in the GEDCOM" for t, r in person.items() if r is None]
    cr = {r[3]: ref for ref, r in people.items()}

    # relationships, in both directions
    want_parents, want_couples = set(), set()
    for title, (folder, props, _) in pages.items():
        if folder != "People":
            continue
        for key in ("father", "mother"):
            if props.get(key + "_id"):
                want_parents.add((props["cr_id"], props[key + "_id"]))
        want_couples.update(frozenset((props["cr_id"], x)) for x in props.get("spouse_id", []))
    got_parents, got_couples = set(), set()
    for f in families.values():
        adults = [cr[c[1].strip("@")] for c in f[2] if c[0] in ("HUSB", "WIFE")]
        got_parents.update((cr[c[1].strip("@")], a) for c in find(f, "CHIL") for a in adults)
        if len(adults) == 2:
            got_couples.add(frozenset(adults))
    names = {p["cr_id"]: t for t, (d, p, _) in pages.items() if d == "People"}
    for label, diff in (("parent missing", want_parents - got_parents), ("parent not on the pages", got_parents - want_parents),
                        ("couple missing", want_couples - got_couples)):
        problems += [f"{label}: " + " / ".join(names.get(x, x) for x in pair) for pair in diff]
    # a father and a mother without a marriage are a family too, so extra couples must have children
    for pair in got_couples - want_couples:
        if not any(set(parents) == pair for parents in
                   [{a for c2, a in got_parents if c2 == child} for child, _ in got_parents]):
            problems.append("couple not on the pages: " + " / ".join(names[x] for x in pair))

    for title, (folder, props, body) in pages.items():
        if folder == "Sources":
            record = sources.get(props["cr_id"])
            if record is None:
                problems.append(f"{title}: no source in the GEDCOM")
                continue
            have = squash("\n".join(n[1] for n in walk(record)))
        else:
            record = person[title]
            if record is None:
                continue
            own = [record] + [families[c[1].strip("@")] for c in find(record, "FAMS")]
            nodes = [n for r in own for n in walk(r)]
            cited = [by_xref[n[1].strip("@")] for n in nodes if n[0] == "SOUR"]
            have = squash("\n".join([n[1] for n in nodes] + [first(r, "TITL") for r in cited]))
            for key, tag in (("born", "BIRT"), ("died", "DEAT")):
                if props.get(key):
                    dates = [first(e, "DATE") for e in find(record, tag)]
                    # a date written in words goes into brackets, as GEDCOM asks
                    if property_date(props[key]) not in dates and f"({props[key]})" not in dates:
                        problems.append(f"{title}: {key} {props[key]} is not in {tag} {dates}")
            body = re.sub(r"^> \[!info\] Родина(\n>.*)*",  # relatives are compared above, keep the explanations
                          lambda m: "\n".join(l for l in m[0].split("\n") if re.match(r"> (❔|✅)", l)), body, flags=re.M)
            body = re.sub(r"^\[Картка на MyHeritage\].*$", "", body, flags=re.M)
            # timelines and places are made from the facts, which are compared below
            body = re.sub(rf"^## (?:{'|'.join(GENERATED)})\n.*?(?=^## |\Z)", "", body, flags=re.M | re.S)
            # the line of years under the title repeats the properties; the partner of a marriage is compared above
            body = re.sub(r"\A(\s*# .*\n\n)_.*_\n", r"\1", body)
            body = re.sub(r"^- З ким: \[\[.*$", "", body, flags=re.M)

        section = ""
        for line in body.split("\n"):
            if line.startswith("## "):
                section = line[3:]
            if folder == "Sources" and section == "Scan":
                continue
            if line.startswith("# ") or line in ("## Факти", "## Фото й аудіо", "## Scan"):
                continue
            if line.startswith("### "):  # a fact: the date became a GEDCOM date, the name a tag
                year = re.findall(r"\b\d{4}\b", line)
                if any(y not in have for y in year):
                    problems.append(f"{title}: fact year lost: {line}")
                continue
            line = re.sub(r"^- (З ким|Місце|Вік|Причина|Пошта|Адреса): ", "", line)
            line = re.sub(r"^(- Статус|- Докази): |^> \[!note\][+-]? Нотатка$", "", line)
            if folder == "People" and re.match(r"- \[\[", line):
                line = ""  # a link to a source or a file, checked below
            for piece in pieces(line):
                if squash(piece) not in have:
                    problems.append(f"{title}: text lost: {piece[:100]}")

        # every scan, photo and source of the page
        for target in re.findall(r"\[\[([^\]|#]+)", body + " ".join(props.get("media", []) + props.get("sources", []))):
            if re.fullmatch(r"[NP]\d+\.\w+", target):
                if target not in files:
                    problems.append(f"{title}: file lost: {target}")
                elif folder == "People" and target not in {
                        Path(n[1]).name for r in own for n in walk(r) if n[0] == "FILE"}:
                    problems.append(f"{title}: file not attached to the person: {target}")
            elif folder == "People" and target in pages and pages[target][0] == "Sources":
                if pages[target][1]["cr_id"] not in {first(r, "REFN") for r in cited}:
                    problems.append(f"{title}: source not cited: {target}")

    tracked = subprocess.run(["git", "-c", "core.quotePath=false", "ls-files", *MEDIA_DIRS], cwd=ROOT,
                             capture_output=True, text=True, check=True).stdout.split("\n")
    if Path(path).name != "tree-myheritage.ged":
        problems += [f"file not in the GEDCOM: {t}" for t in tracked if t and Path(t).name not in files]

    for p in problems[:60]:
        print(p)
    print(f"{path}: {len(people)} people, {len(families)} families, {len(sources)} sources, {len(files)} files; "
          f"{len(problems)} problems")
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
