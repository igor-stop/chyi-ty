#!/usr/bin/env python3
"""Check the vault as it is now: links and scans resolve, every exported file and FamilySearch link is on its
page, relationships are recorded on both pages, numbers are unique, rows about books read are complete, no merge conflict is left behind,
a source page marked as verified supports a fact that was looked at. A year in a page title that the page itself
does not have is a warning.

What a change loses compared with the previous version is checked by check_changes.py.
"""
import json, re, subprocess, sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import ROOT, Tree, Vault, cr_id
from corrections import load_corrections, question_errors
from coverage import coverage_errors
from pages import MEDIA_DIRS, MIRROR, ids, links, properties

errors = []
warnings = []


def git_files(*args):
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", *args], capture_output=True, check=True).stdout
    return [x for x in out.decode("utf-8").split("\0") if x]


def finish(summary=""):
    print("".join(f"warning: {w}\n" for w in warnings), end="")
    print(f"{summary}errors: {len(errors)}")
    print("\n".join(errors))
    sys.exit(bool(errors))


# ---------- merge leftovers: first, because broken JSON stops everything below ----------

def no_repeated_keys(pairs):
    seen = set()
    for key, _ in pairs:
        if key in seen:  # Python would silently keep only the last one
            errors.append(f"{reading}: {key} is used twice, one of the two entries would be lost")
        seen.add(key)
    return dict(pairs)


for name in sorted(set(git_files("--cached", "--others", "--exclude-standard"))):
    f = ROOT / name
    if f.suffix not in (".md", ".json", ".canvas", ".py", ".yml") or not f.is_file():
        continue
    text = f.read_text(encoding="utf-8")
    for n, line in enumerate(text.splitlines(), 1):
        if re.match(r"(<{7}|>{7}|\|{7})( |$)", line):
            errors.append(f"{name}:{n}: merge conflict marker")
    if f.suffix in (".json", ".canvas"):
        reading = name
        try:
            json.loads(text, object_pairs_hook=no_repeated_keys)
        except ValueError as e:
            errors.append(f"{name}: broken JSON: {e}")
if errors:
    finish()
try:
    load_corrections(ROOT)
except ValueError as e:
    errors.append(f"data/corrections: {e}")
if errors:
    finish()

# ---------- links and titles ----------

pages = {f: f.read_text(encoding="utf-8") for d in ("People", "Sources", "Places", "Branches", "Search Log") for f in (ROOT / d).glob("**/*.md")}
pages.update({f: f.read_text(encoding="utf-8") for f in ROOT.glob("*.md")})
canvas = ROOT / "Ancestor Tree.canvas"
files = {f.relative_to(ROOT) for f in ROOT.rglob("*") if f.is_file() and ".git" not in f.parts}
# CI does not download the pictures: git marks files left out of a sparse checkout with S
files |= {Path(x[2:]) for x in git_files("-t") if x.startswith("S ")}
known = {f.stem for f in pages} | {f.name for f in files}

for f, text in {**pages, canvas: canvas.read_text(encoding="utf-8")}.items():
    if f.name in ("README.md", "CLAUDE.md", "AGENTS.md"):
        continue
    for target in re.findall(r"\[\[([^\]|#\\]+)", text):
        if target not in known:
            errors.append(f"{f.name}: broken link [[{target}]]")
names = [f.stem.casefold() for f in pages]
errors += [f"duplicate page title: {n}" for n in {n for n in names if names.count(n) > 1}]

# ---------- unique numbers ----------

media_files = {f for f in files if f.parts[0] in MEDIA_DIRS}
by_number = defaultdict(list)
for f in media_files:
    by_number[f.stem].append(str(f))
errors += [f"one scan number, several files: {', '.join(sorted(fs))}" for fs in by_number.values() if len(fs) > 1]

by_id, props = {}, {}
for f, text in pages.items():
    p = properties(text)
    if "cr_id" not in p:
        continue
    if p["cr_id"] in by_id:
        errors.append(f"{f.name}: same cr_id as {props[p['cr_id']][0]}")
    by_id[p["cr_id"]], props[p["cr_id"]] = text, (f.stem, p)

# ---------- relationships are on both pages ----------

for me, (title, p) in props.items():
    for role, mirror in MIRROR.items():
        others = ids(p, role)
        for other in others:
            if other not in props:
                errors.append(f"{title}: {role}_id {other} has no page")
            elif not any(me in ids(props[other][1], back) for back in mirror):
                errors.append(f"{title}: {role} is {props[other][0]}, but that page does not list {title} back")
        if sorted(links(p, role)) != sorted(props[o][0] for o in others if o in props):
            errors.append(f"{title}: {role} and {role}_id name different people")

# ---------- what was read in the books ----------

coverage = json.loads((ROOT / "data/coverage.json").read_text(encoding="utf-8"))["read"]
villages = {p["name"] for p in json.loads((ROOT / "data/places.json").read_text(encoding="utf-8"))["places"] if "records" in p}
errors += [f"coverage.json: {e}" for e in coverage_errors(coverage, villages)]

# ---------- a proven fact closes its question ----------

tree = Tree("all")
by_hand = {name: (ROOT / name).read_text(encoding="utf-8") for name in ("Questions for Relatives.md", "Branch Status.md")}
errors += question_errors(tree.fix, by_hand, tree.P, tree.F)

# ---------- what a page says about itself and about the data ----------

for title, p in props.values():
    in_title = re.search(r" \(([^()]*\d{4}[^()]*)\)(?: \S+)?$", title)
    if p.get("cr_type") == "person" and in_title:
        known = set(re.findall(r"\d{4}", f"{p.get('born', '')} {p.get('died', '')}"))
        if set(re.findall(r"\d{4}", in_title[1])) - known:
            warnings.append(f"{title}: the title has a year that born and died do not, rename the page")

vault = Vault(tree, None)
for m, source in vault.sources.items():
    page = props.get(vault.source_cr_id(m))
    if page and page[1].get("verified") == "yes":
        found = {vault.status(owner, e)[0] for owner, e in source["facts"]}
        if not found & {"proven", "assumption"}:
            errors.append(f"{page[0]}: says verified, but no fact it supports is proven or an assumption "
                          "(set the status in data/corrections, or verified: no)")

# ---------- everything exported is on its page ----------

people = [i for i in tree.P if cr_id(i) in by_id]
errors += [f"{tree.P[i]['name']} {i}: no page" for i in tree.P if cr_id(i) not in by_id]
media = fs_links = 0
for i in people:
    text = by_id[cr_id(i)]
    owners = [tree.P[i]] + [tree.F[f] for f in tree.P[i]["families"]]
    events = [e for o in owners for e in o["events"]]
    for m in {m for x in [tree.P[i]] + events for m in x.get("media", [])}:
        if tree.M[m]["cutout_of"]:
            continue
        media += 1
        # a second picture of a page is shown once, the other copy is linked from the source page
        c = tree.fix.get("second_copies", {}).get(m, {}).get("of", m)
        if Path(tree.M[tree.canon(c)]["file"]).name not in text:
            errors.append(f"{tree.P[i]['name']} {i}: missing file {m}")
    raw = json.dumps([tree.P[i]["notes"], events], ensure_ascii=False)
    for code in set(re.findall(r"/61903/1:1:([0-9A-Z]{4}-[0-9A-Z]{3,4})", raw)):
        fs_links += 1
        if code not in text:
            errors.append(f"{tree.P[i]['name']} {i}: missing FamilySearch link {code}")

media_names = {f.name for f in media_files}
for old, dup in tree.fix.get("duplicates", {}).items():
    if dup["into"] in tree.M and Path(tree.M[tree.canon(dup["into"])]["file"]).name not in media_names:
        errors.append(f"duplicate {old} was removed but the kept copy {dup['into']} is missing")

finish(f"pages: {len(pages)}, people: {len(people)}, scans and photos: {media}, FamilySearch links: {fs_links}, ")
