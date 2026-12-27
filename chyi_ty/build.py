#!/usr/bin/env python3
"""Build the Obsidian vault pages from the imported tree and the corrections.

    chyi-ty build                  everyone
    chyi-ty build --scope direct   only direct ancestors, their siblings and spouses
    chyi-ty build --media FOLDER   also take new pictures from this folder

Safe to re-run: manual edits are merged with new data (git merge-file). If both sides
changed the same place, your version is kept and a warning is printed. Once the page says what
it should, `chyi-ty build --keep "Sources/Page.md"` accepts your version and the warning is gone.
When a name or a year in the title of a person's page changes, the page is renamed and every link with it.
A generated page of a person, scan, place or branch that is no longer in the tree is removed,
unless it was edited by hand: then a warning is printed.
Needs only Python 3.9+ and git.

Everything is in English except the text on people and branch pages, which is in Ukrainian.
"""
import argparse, json, re, shutil, subprocess, sys, tempfile, uuid
from collections import OrderedDict, defaultdict
from pathlib import Path
from urllib.parse import urlparse

from corrections import load_corrections, load_questions, load_verdicts
from pages import STATUS, safe, yaml
from vault import ROOT, settings
from views import Views

DATA = ROOT / "data"
BASE = ROOT / ".generated"  # last generated version of every page, the merge base
NS = uuid.UUID("6f0d7c52-6c1b-4a55-9f0e-1f6d5c0a7b11")

MONTHS = dict(JAN=1, FEB=2, MAR=3, APR=4, MAY=5, JUN=6, JUL=7, AUG=8, SEP=9, OCT=10, NOV=11, DEC=12)
MONTHS_UA = ["", "січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня",
             "вересня", "жовтня", "листопада", "грудня"]
MONTHS_UA_NOM = ["", "січень", "лютий", "березень", "квітень", "травень", "червень", "липень", "серпень",
                 "вересень", "жовтень", "листопад", "грудень"]
EVENTS_EN = {"BIRT": "Birth", "BAPM": "Baptism", "DEAT": "Death", "BURI": "Burial", "MARR": "Marriage",
             "DIV": "Divorce", "OCCU": "Occupation", "RESI": "Contacts", "RELI": "Religion"}
# export labels that are not in English; any other label is used as is
LABELS_EN = {"MARR": "Marriage", "MYHERITAGE:REL_OTHER": "Couple details", "Полон": "Captivity",
             "Примусова праця (Ostarbeiter)": "Forced Labour (Ostarbeiter)"}
EVENTS = {"BIRT": "Народження", "BAPM": "Хрещення", "DEAT": "Смерть", "BURI": "Поховання", "MARR": "Шлюб",
          "DIV": "Розлучення", "OCCU": "Професія", "RESI": "Контакти", "RELI": "Віросповідання"}
LABELS = {"Military Service": "Військова служба", "Military Award": "Військова нагорода",
          "Military Discharge": "Звільнення зі служби", "Funeral": "Похорон", "MARR": "Шлюб",
          "MYHERITAGE:REL_OTHER": "Інші відомості про пару", "Comment": "Коментар"}
STATUS_EN = {"proven": "✅ proven", "evidence": "📄 evidence attached, not verified yet",
             "undocumented": "▫️ undocumented", "assumption": "❔ assumption"}
URL = re.compile(r"https?://[^\s|]+")
FS_CODE = re.compile(r"/61903/1:1:([0-9A-Z]{4}-[0-9A-Z]{3,4})")


# ---------- data ----------

def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def load_tree():
    people, families = load("myheritage/people.json"), load("myheritage/families.json")
    media, fixes = load("myheritage/media.json"), load_corrections(ROOT)
    # files not linked on the site whose person was identified later
    for m, info in media.items():
        for i in info.get("suggested") or []:
            if m not in people[i]["media"]:
                people[i]["media"].append(m)
            event = next((e for e in people[i]["events"] if info.get("suggested_event") and e["type"] == info["suggested_event"]), None)
            if event is not None and m not in event.setdefault("media", []):
                event["media"].append(m)
    # scans that did not come from MyHeritage; their ids start with N, the file is already in Scans/
    for m, new in fixes.get("media", {}).items():
        media[m] = dict(id=m, form=Path(new["file"]).suffix[1:], title=None, cutout_of=None, used_by=[],
                        same_file_as=[], original_folder_files=[]) | new
    # people found in documents who are not in the export; their ids start with N
    for i, new in fixes.get("people", {}).items():
        people[i] = dict(id=i, name=f"{new['given']} {new.get('surname', '')}".strip(),
                         names={"GIVN": new["given"], **({"SURN": new["surname"]} if new.get("surname") else {})},
                         sex=new["sex"], parents_family=[], families=[], site_url=None,
                         events=[], notes=[], media=[], citations=[], links=[])
    for m, new in fixes.get("media", {}).items():
        for i in new.get("people", []):  # mentioned in the document, no fact of theirs rests on it
            people[i]["media"].append(m)
    for f, new in fixes.get("families", {}).items():
        fam = families.setdefault(f, dict(id=f, husband=[], wife=[], children=[], events=[], notes=[],
                                          media=[], citations=[], links=[]))
        for i in new.get("remove_children", []):  # the child turned out to have other parents
            fam["children"].remove(i)
            people[i]["parents_family"].remove(f)
        for role, link in (("husband", "families"), ("wife", "families"), ("children", "parents_family")):
            for i in new.get(role, []):
                fam[role].append(i)
                people[i][link].append(f)
    for mv in fixes["media_moves"]:
        src, dst, m = people[mv["from"]], people[mv["to"]], mv["media"]
        if m in src["media"]:
            src["media"].remove(m)
            dst["media"].append(m)
        for ev in src["events"]:
            if m in ev.get("media", []):
                ev["media"].remove(m)
                target = next(e for e in dst["events"] if e["type"] == ev["type"])
                target.setdefault("media", []).append(m)
        for use in media[m]["used_by"]:
            if use["id"] == mv["from"]:
                use["id"] = mv["to"]
    # two export entries for one person: everything moves to "into"
    for old, merge in fixes.get("merged_people", {}).items():
        gone, kept = people.pop(old), people[merge["into"]]
        for f in gone["parents_family"]:
            families[f]["children"].remove(old)
        for f in gone["families"]:
            for role in ("husband", "wife"):
                families[f][role] = [kept["id"] if i == old else i for i in families[f][role]]
            kept["families"].append(f)
        for key in ("events", "notes", "media", "citations"):
            kept[key] += [x for x in gone[key] if x not in kept[key]]
    drop_duplicates(people, families, media, fixes.get("duplicates", {}))
    # facts changed or added after reading a document; null removes a field
    for fix in fixes["facts"]:
        events = (people if fix["id"] in people else families)[fix["id"]]["events"]
        if "add" in fix:
            events.append(fix["add"])
            continue
        event = next(e for e in events if fix["event"] in (e["type"], e.get("label")))
        event.update(fix["set"])
        for key in [k for k, v in event.items() if v is None]:
            del event[key]
    for i, fix in fixes["names"].items():
        people[i]["name"] = f"{fix['given']} {fix['surname']}"
        people[i]["names"].update(GIVN=fix["given"], SURN=fix["surname"])
    remove_people(people, families, media, fixes.get("removed_people", {}).get("ids", []))
    fixes["possible_parents"] = {i: [p for p in ps if p in people]
                                 for i, ps in fixes.get("possible_parents", {}).items() if i in people}
    fill_birth_surnames(people, families)
    fixes["lists"] = load_questions(ROOT)
    fixes["questions"] = {}  # open questions by person
    for q in fixes["lists"]["questions"]:
        if "open" in q:
            fixes["questions"].setdefault(q["about"], []).append(q["open"])
    # a person imported from a GEDCOM that already had a page keeps its cr_id
    CR_IDS.update({i: p["cr_id"] for i, p in people.items() if p.get("cr_id")})
    return people, families, media, fixes


def remove_people(people, families, media, ids):
    """People taken out of the tree. A family left with one member goes too, and so does a file only they used.
    The files themselves stay in the repository."""
    gone = set(ids)
    theirs, others = set(), set()
    for i, p in people.items():
        (theirs if i in gone else others).update(m for x in [p] + p["events"] for m in x.get("media", []))
    for f, fam in list(families.items()):
        members = fam["husband"] + fam["wife"] + fam["children"]
        if not gone & set(members):
            continue
        for role in ("husband", "wife", "children"):
            fam[role] = [i for i in fam[role] if i not in gone]
        left = [i for i in members if i not in gone]
        media_of_family = {m for x in [fam] + fam["events"] for m in x.get("media", [])}
        if len(left) < 2:
            theirs |= media_of_family
            for i in left:
                for key in ("families", "parents_family"):
                    people[i][key] = [x for x in people[i][key] if x != f]
            del families[f]
        else:
            others |= media_of_family
    for i in gone:
        del people[i]
    for m in theirs - others:
        del media[m]
    for info in media.values():
        info["used_by"] = [u for u in info["used_by"] if u["id"] not in gone]


def daughter_surname(surname):
    """The form a daughter has: Зелений gives Зелена, most Ukrainian surnames stay as they are."""
    for ends, cut, add in ((("ый", "ой", "ский", "цкий"), 2, "ая"), (("ий",), 2, "а"), (("ов", "ев"), 0, "а")):
        if surname.endswith(ends):
            return surname[:len(surname) - cut] + add
    return surname


def fill_birth_surnames(people, families):
    """A woman's birth surname (SURN) is her father's. Fills it when it is empty, and replaces it when it only
    repeats the married name (_MARNM) while the father's surname is different. A surname that is already there
    for another reason is never touched."""
    for p in people.values():
        if p["sex"] != "F":
            continue
        fathers = [people[i]["names"].get("SURN") for f in p["parents_family"] for i in families[f]["husband"]]
        father = next((s for s in fathers if s and s != "?"), None)
        if not father:
            continue
        own, born = p["names"].get("SURN"), daughter_surname(father)
        if own and (own != p["names"].get("_MARNM") or own in (father, born)):
            continue
        given = p["names"].get("GIVN")
        p["names"]["SURN"] = born
        p["name"] = f"{given or '?'} {born}"
        p["surname_from_father"] = True


def drop_duplicates(people, families, media, duplicates):
    """A second copy of the same picture: everything that used it uses the kept copy ("into") instead."""
    into = {}
    for old, dup in duplicates.items():
        for m in [old] + media[old]["same_file_as"]:  # byte-identical ids share the deleted file
            if m != dup["into"]:
                into[m] = dup["into"]
    for owner in [*people.values(), *families.values()]:
        for x in [owner] + owner["events"]:
            if x.get("media"):
                x["media"] = list(OrderedDict.fromkeys(into.get(m, m) for m in x["media"]))
    for old, new in into.items():
        gone, kept = media.pop(old), media[new]
        kept.setdefault("copies", []).append(old)
        kept["used_by"] += [u for u in gone["used_by"] if u not in kept["used_by"]]
        kept["original_folder_files"] += [f for f in gone["original_folder_files"] if f not in kept["original_folder_files"]]
        for key in ("title", "date", "place", "caption"):
            if gone.get(key) and not kept.get(key):
                kept[key] = gone[key]
    for info in media.values():
        info["same_file_as"] = [m for m in info["same_file_as"] if m not in into]
        info["cutout_of"] = into.get(info["cutout_of"], info["cutout_of"])


class Tree:
    def __init__(self, scope):
        root = settings()["root"]
        self.me, self.my_name, self.my_name_genitive = root["id"], root["name"], root["name_genitive"]
        self.P, self.F, self.M, self.fix = load_tree()
        self.anc = {self.me: 0}
        self.child_of = {}
        queue = [self.me]
        while queue:
            i = queue.pop(0)
            for p in self.parents(i):
                if p not in self.anc:
                    self.anc[p], self.child_of[p] = self.anc[i] + 1, i
                    queue.append(p)
        self.next_hop = self.paths_to_me()
        self.ids = list(self.P) if scope == "all" else self.direct_scope()
        self.inside = set(self.ids)

    def paths_to_me(self):
        """First step of the shortest path to the root person through parents, children and spouses."""
        near = defaultdict(list)
        for f in self.F:
            pair, kids = self.spouses(f), self.F[f]["children"]
            for p in pair:
                near[p] += kids + [s for s in pair if s != p]
            for k in kids:
                near[k] += pair
        hop, queue = {self.me: None}, [self.me]
        while queue:
            i = queue.pop(0)
            for x in near[i]:
                if x not in hop:
                    hop[x] = i
                    queue.append(x)
        return hop

    def blood_root(self, i):
        """The nearest direct ancestor this person descends from."""
        seen, level = set(), [i]
        while level:
            level = [p for x in level for p in self.parents(x) if p not in seen]
            seen.update(level)
            found = next((p for p in level if p in self.anc), None)
            if found:
                return found
        return None

    def direct_scope(self):
        out = OrderedDict.fromkeys(self.anc)
        for i in list(self.anc):
            for f in self.P[i]["families"]:
                out.update(OrderedDict.fromkeys(self.spouses(f) + self.F[f]["children"]))
        for i in list(out):
            for f in self.P[i]["families"]:
                out.update(OrderedDict.fromkeys(self.spouses(f)))
        return list(out)

    def spouses(self, f):
        return self.F[f]["husband"] + self.F[f]["wife"]

    def parents(self, i):
        return [q for f in self.P[i]["parents_family"] if f in self.F for q in self.spouses(f)]

    def possible_parents(self, i):
        """Second candidates for a parent. The tree itself keeps one father and one mother."""
        return self.fix.get("possible_parents", {}).get(i, [])

    def possible_children(self, i):
        return [c for c, ps in self.fix.get("possible_parents", {}).items() if i in ps]

    def siblings(self, i):
        """(id, True for a full sibling) for every child of either parent."""
        mine, own = set(self.parents(i)), set(self.P[i]["parents_family"])
        out = OrderedDict()
        for f in self.P[i]["parents_family"]:
            for c in self.F[f]["children"]:
                if c != i:
                    out[c] = True
        for p in mine:
            for f in self.P[p]["families"]:
                for c in self.F[f]["children"]:
                    if c != i and f not in own:
                        out.setdefault(c, False)
        return list(out.items())

    def canon(self, m):
        """Collapse byte-identical files to one."""
        return min([m] + [x for x in self.M[m]["same_file_as"] if x in self.M])


# ---------- text ----------

def one_date(s):
    if (day := re.fullmatch(r"(\d{1,2}) ([A-Z]{3})", s.strip())) and day[2] in MONTHS:  # no year
        return f"{int(day[1])} {MONTHS_UA[MONTHS[day[2]]]}"
    m = re.fullmatch(r"(?:(\d{1,2}) )?(?:([A-Z]{3}) )?(\d{3,4})", s.strip())
    if not m or (m[2] and m[2] not in MONTHS):
        return s
    if m[1]:
        return f"{int(m[1])} {MONTHS_UA[MONTHS[m[2]]]} {m[3]}"
    return f"{MONTHS_UA_NOM[MONTHS[m[2]]]} {m[3]}" if m[2] else m[3]


def human_date(s):
    if not s:
        return ""
    m = re.fullmatch(r"(?:BET (.+) AND (.+)|FROM (.+) TO (.+))", s)
    if m:
        return (f"між {one_date(m[1])} та {one_date(m[2])}" if m[1] else f"{one_date(m[3])} – {one_date(m[4])}")
    for k, v in {"ABT": "приблизно", "EST": "приблизно", "CAL": "приблизно", "BEF": "до", "AFT": "після",
                 "FROM": "від", "TO": "до"}.items():
        if s.startswith(k + " "):
            return f"{v} {one_date(s[len(k) + 1:])}"
    return one_date(s)


def iso_date(s):
    """YYYY[-MM[-DD]]; inexact dates stay in GEDCOM form, which Charted Roots reads."""
    m = re.fullmatch(r"(?:(\d{1,2}) )?(?:([A-Z]{3}) )?(\d{4})", s or "")
    if not m or (m[2] and m[2] not in MONTHS):
        return s
    return m[3] + (f"-{MONTHS[m[2]]:02}" if m[2] else "") + (f"-{int(m[1]):02}" if m[1] else "")


def year(s):
    m = re.search(r"\b(\d{4})\b", s or "")
    return m[1] if m else ""


def short_year(s):
    y = year(s)
    if not y:
        return ""
    word = {"ABT": "c. ", "EST": "c. ", "CAL": "c. ", "BET": "c. ", "BEF": "before ", "AFT": "after ", "FROM": "after "}
    return word.get(s.split()[0], "") + y


def sort_key(s):
    m = re.search(r"(?:(\d{1,2}) )?(?:([A-Z]{3}) )?(\d{4})", s or "")
    return (int(m[3]), MONTHS.get(m[2], 0), int(m[1] or 0)) if m else (9999, 0, 0)


def clean(s):
    s = (s or "").replace("@@", "@")
    # link with its start cut off: ":/61903/1:1:XXXX-XXX"
    return re.sub(r"(?<!ark):/61903/", "https://www.familysearch.org/ark:/61903/",
                  "\n".join(l.strip() for l in s.split("\n"))).strip()


def urls(s):
    return [u.rstrip(".,;)") if "(" not in u else u for u in URL.findall(clean(s))]


def url_key(u):
    m = FS_CODE.search(u)
    return m[1] if m else u


def md_url(u):
    m = FS_CODE.search(u)
    name = f"FamilySearch {m[1]}" if m else urlparse(u).netloc.removeprefix("www.")
    return f"[{name}](<{u}>)"


def linkify(s):
    return URL.sub(lambda m: md_url(m[0]), clean(s))


def only_urls(s):
    return not re.sub(r"[\s_|]+", "", URL.sub("", clean(s)))


def quote(s, title, kind="note", fold="-"):
    return "\n".join([f"> [!{kind}]{fold} {title}"] + ["> " + l if l else ">" for l in s.split("\n")])


CR_IDS = {}


def cr_id(key):
    return CR_IDS.get(key) or str(uuid.uuid5(NS, key))


def table_row(*cells):
    return "| " + " | ".join(re.sub(r"(?<!\\)\|", r"\\|", c or "") for c in cells) + " |"


# ---------- renaming ----------

def linked_files():
    """Files that may link to a page. The export and DNA folders are not read."""
    for f in sorted(ROOT.rglob("*")):
        parts = f.relative_to(ROOT).parts
        if (f.suffix in (".md", ".json", ".canvas") and f.is_file()
                and not {".git", ".claude", ".chyi-ty", ".obsidian", "tests"} & set(parts)
                and parts[:2] != ("data", "myheritage") and not any("dna" in x.casefold() for x in parts)):
            yield f


def rename_pages(changes):
    """Rename pages of people, {old title: new title}, together with every link to them."""
    moves = []
    for folder in (ROOT / "People", BASE / "People"):
        for f in sorted(folder.glob("**/*.md")):
            if f.stem in changes:
                moves.append((f, f.with_name(changes[f.stem] + ".md")))
    sources = {f for f, _ in moves}
    taken = [str(new.relative_to(ROOT)) for _, new in moves if new.exists() and new not in sources]
    if taken:
        sys.exit(f"cannot rename, these pages exist: {', '.join(taken)}")
    olds = "|".join(map(re.escape, sorted(changes, key=len, reverse=True)))
    link = re.compile(rf"\[\[({olds})(?=[\]|#\\])")
    for f in linked_files():
        text = f.read_bytes().decode("utf-8")
        new = link.sub(lambda m: "[[" + changes[m[1]], text)
        if new != text:
            f.write_bytes(new.encode("utf-8"))
    for i, (old, _) in enumerate(moves):  # two steps: two pages may swap titles
        old.rename(old.with_name(f"renaming-{i}.tmp"))
    for i, (old, new) in enumerate(moves):
        old.with_name(f"renaming-{i}.tmp").rename(new)
    for old, new in sorted(changes.items()):
        print(f"renamed {old} -> {new}")


# ---------- generator ----------

class Vault:
    def __init__(self, tree, media_dir, keep=()):
        self.t, self.media_dir = tree, media_dir
        self.keep, self.written, self.problems = set(keep), set(), 0
        self.warnings, self.stats = [], defaultdict(int)
        self.existing = {}
        for folder in ("People", "Sources"):
            for f in (ROOT / folder).glob("**/*.md"):
                m = re.search(r'^cr_id: "?([^"\n]+)', f.read_text(encoding="utf-8"), re.M)
                if m:
                    self.existing[m[1]] = f.stem
        self.title = self.person_titles()
        self.sources = self.collect_sources()
        self.views = Views(self, DATA)

    # page titles

    def event(self, i, kind):
        return next((e for e in self.t.P[i]["events"] if e["type"] == kind and e.get("date")), {})

    def years(self, i):
        b, d = short_year(self.event(i, "BIRT").get("date")), short_year(self.event(i, "DEAT").get("date"))
        if b and d:
            return f"{b} – {d}" if " " in b + d else f"{b}–{d}"
        return b and f"b. {b}" or d and f"d. {d}"

    def display(self, i):
        """Name; for people without a surname, the spouse surname in brackets."""
        p = self.t.P[i]
        name = re.sub(r"\s+", " ", p["name"] or "").strip()
        if not re.match(r"[^\W\d_]", name):  # the export uses "?" or nothing for an unknown given name
            name = f"Unknown {name.strip('? ')}".strip()
        if p["names"].get("SURN"):
            return name
        married = p["names"].get("_MARNM") or next(
            (self.t.P[s]["names"].get("SURN") for f in p["families"] for s in self.t.spouses(f)
             if s != i and self.t.P[s]["names"].get("SURN")), None)
        return f"{name} ({married})" if married and married not in name else name

    def person_titles(self):
        """A page keeps the title it has: rename_pages() brings it up to date."""
        wanted = {}
        for i in self.t.ids:
            y = self.years(i)
            wanted[i] = safe(self.display(i) + (f" ({y})" if y else ""))
        count = defaultdict(int)
        for w in wanted.values():
            count[w.casefold()] += 1
        out, self.stale = {}, {}
        for i, w in wanted.items():
            new = w if count[w.casefold()] == 1 else f"{w} {i}"
            out[i] = self.existing.get(cr_id(i), new)
            if out[i] not in (w, f"{w} {i}"):  # a name or a year has changed
                self.stale[out[i]] = new
        return out

    def link(self, i):
        if i in self.t.inside:
            return f"[[{self.title[i]}]]"
        y = self.years(i)
        return f"{self.display(i)}{f' ({y})' if y else ''}"

    # media

    def folder(self, m):
        if self.t.M[m].get("folder"):  # an imported picture is already in its folder
            return self.t.M[m]["folder"]
        if self.t.M[m]["cutout_of"]:
            return "Portraits"
        return "Scans" if self.t.canon(m) in self.sources or self.is_document(m) else "Photos"

    def is_document(self, m):
        title = self.t.M[m]["title"] or ""
        return self.t.M[m]["form"] == "pdf" or m.startswith("N") or bool(re.match(r"image( \(\d+\))?$|0{3}\d+$|Запись", title))

    def file(self, m):
        m = self.t.canon(m)
        name = Path(self.t.M[m]["file"]).name
        dst = ROOT / self.folder(m) / name
        if not dst.exists():
            dst.parent.mkdir(exist_ok=True)
            src = self.media_dir and self.media_dir / name
            if src and src.exists():
                shutil.copyfile(src, dst)
                self.stats["files copied"] += 1
            else:
                self.warnings.append(f"missing file {name}")
        return name

    def embed(self, m, width):
        name = self.file(m)
        if name.endswith(".pdf"):
            return f"![[{name}#height=500]]"
        return f"![[{name}]]" if name.endswith((".m4a", ".ogg")) else f"![[{name}|{width}]]"

    def caption(self, m):
        same = [m] + self.t.M[m]["same_file_as"]
        return next((self.t.M[x]["caption"] for x in same if self.t.M[x].get("caption")), None)

    # events

    def event_name_en(self, e):
        label = e.get("label")
        return LABELS_EN.get(label, label) or EVENTS_EN.get(e["type"], e["type"])

    def event_name(self, e):
        return LABELS.get(e.get("label"), e.get("label")) or EVENTS.get(e["type"], e["type"])

    def facts(self, i):
        """All events of a person including marriages: (owner, event, spouse)."""
        out = [(i, e, None) for e in self.t.P[i]["events"]
               if set(e) - {"type", "value"} or e.get("value") not in (None, "Y")]
        for f in self.t.P[i]["families"]:
            other = next((s for s in self.t.spouses(f) if s != i), None)
            out += [(f, e, other) for e in self.t.F[f]["events"] if set(e) - {"type"}]
        # the same wedding is sometimes recorded twice: on the person and on the couple
        weddings = [e for o, e, _ in out if o != i and e["type"] == "MARR"]
        out = [x for x in out if not (x[1].get("label") == "MARR" and any(
            all(w.get(k) == v for k, v in x[1].items() if k not in ("type", "label")) for w in weddings))]
        rank = {"BIRT": 0, "BAPM": 1, "DEAT": 3, "BURI": 4}
        return sorted(out, key=lambda x: (4 if x[1].get("label") == "Funeral" else rank.get(x[1]["type"], 2),
                                          sort_key(x[1].get("date"))))

    def event_urls(self, owner, e):
        found = OrderedDict()
        for s in e.get("notes", []) + [e.get("value") or ""] + e.get("links", []):
            for u in urls(s):
                found.setdefault(url_key(u), u)
        return found

    def loose_links(self, i):
        """Links from the profile note, when exactly one fact has a scan and no link."""
        bare = [e for o, e, _ in self.facts(i) if o == i and e.get("media") and not self.event_urls(o, e)]
        notes = [n for n in self.t.P[i]["notes"] if only_urls(n)]
        used = {k for o, e, _ in self.facts(i) for k in self.event_urls(o, e)}
        links = OrderedDict((url_key(u), u) for n in notes for u in urls(n) if url_key(u) not in used)
        return (bare[0], links) if len(bare) == 1 and links else (None, {})

    def status(self, owner, e):
        for s in self.t.fix["status"]:
            if s["id"] == owner and s["event"] in (e["type"], e.get("label")):
                return s["status"], s["why"]
        if e.get("status"):  # came with the fact, from an imported GEDCOM
            return tuple(e["status"])
        if e.get("media") or self.event_urls(owner, e):
            return "evidence", ""
        return "undocumented", ""

    # sources

    def source_cr_id(self, m):
        """A scan added to a source page written by hand keeps the cr_id of that page ("page_cr_id" in data/corrections/)."""
        return self.t.M[m].get("page_cr_id") or self.t.fix.get("source_pages", {}).get(m) or cr_id(m)

    def collect_sources(self):
        """Every file attached to a fact gets its own source page."""
        out, taken = OrderedDict(), {t.casefold() for t in self.existing.values()}
        rows = [(i, e) for i in self.t.ids for e in self.t.P[i]["events"]]
        fams = OrderedDict.fromkeys(f for i in self.t.ids for f in self.t.P[i]["families"])
        rows += [(f, e) for f in fams for e in self.t.F[f]["events"]]
        for owner, e in rows:
            for m in e.get("media", []):
                c = self.t.canon(m)
                if c in out:
                    out[c]["facts"].append((owner, e))
                    out[c]["ids"].add(m)
                    continue
                who = [owner] if owner in self.t.P else self.t.spouses(owner)
                name = " & ".join(self.display(x) for x in who)
                base = title = safe(f"{self.event_name_en(e)} - {name} {year(e.get('date'))}")
                n = 2
                while title.casefold() in taken:
                    title, n = f"{base} ({n})", n + 1
                taken.add(title.casefold())
                title = self.existing.get(self.source_cr_id(c), title)
                title_ua = f"{self.event_name(e)}, {' і '.join(self.display(x) for x in who)} {year(e.get('date'))}".strip()
                if c in self.t.fix.get("source_titles", {}):  # the fact type would give a misleading name
                    title, title_ua = (self.t.fix["source_titles"][c][k] for k in ("title", "title_ua"))
                number = re.search(r" \(\d\d?\)$", title)
                title_ua += number[0] if number else ""
                if self.t.M[c].get("hand_page"):  # an imported source keeps the name it had
                    title_ua = self.t.M[c].get("title_ua") or title_ua
                out[c] = {"title": title, "title_ua": title_ua, "facts": [(owner, e)], "ids": {m}}
        return out

    def source_page(self, m):
        s, info = self.sources[m], self.t.M[m]
        persons = OrderedDict()
        rows, links = [], OrderedDict()
        checked = False
        for owner, e in s["facts"]:
            who = [owner] if owner in self.t.P else self.t.spouses(owner)
            persons.update(OrderedDict.fromkeys(who))
            st, why = self.status(owner, e)
            checked |= st == "proven"
            when = f", {iso_date(e['date'])}" if e.get("date") else ""
            rows.append(f"- **{self.event_name_en(e)}**{when}: {' & '.join(map(self.link, who))}. {STATUS_EN[st]}")
            links.update(self.event_urls(owner, e))
            if owner in self.t.P:
                fact, loose = self.loose_links(owner)
                if fact is e:
                    links.update(loose)
        mentioned = OrderedDict.fromkeys(u["id"] for x in s["ids"] | {m} for u in self.t.M[x]["used_by"]
                                         if u["id"] in self.t.P and u["id"] not in persons)
        text = self.t.fix["transcriptions"].get(m)
        front = yaml(OrderedDict(
            cr_type="source", cr_id=self.source_cr_id(m), title=s["title"], media=[f"[[{self.file(m)}]]"],
            source_date=iso_date(s["facts"][0][1].get("date")),
            principals=[self.link(x) for x in persons if x in self.t.inside],
            source_repository_url=next((u for u in links.values() if FS_CODE.search(u)), None),
            transcribed="yes" if text else "no", verified="yes" if checked else "no",
            myheritage_media=sorted(x for i in s["ids"] | {m} for x in [i] + self.t.M[i].get("copies", [])
                                    if not x.startswith("N")), tags=["source"]))
        out = [front + f"# {s['title']}", "", "## Supports", *rows]
        if mentioned:
            out += ["", "**Also tagged on this file:** " + ", ".join(map(self.link, mentioned))]
        if links:
            out += ["", "**Links:** " + " · ".join(map(md_url, links.values()))]
        out += ["", "## Scan", self.embed(m, 900)]
        copies = [x for x, c in self.t.fix.get("second_copies", {}).items() if c["of"] == m]
        if copies:
            out += ["", "Another picture of the same page: " + ", ".join(f"[[{self.file(x)}]]" for x in copies)]
        out += ["", "## Transcription", text or "_Not transcribed yet._"]
        if self.caption(m):
            out += ["", f"_{self.caption(m)}_"]
        meta = [f"in the MyHeritage folder: {', '.join(info['original_folder_files'])}"] if info["original_folder_files"] else []
        meta += [f"date: {iso_date(info['date'])}"] if info.get("date") else []
        meta += [f"place: {info['place']}"] if info.get("place") else []
        if meta:
            out += ["", "_" + "; ".join(meta) + "_"]
        return "\n".join(out) + "\n"

    # person page (Ukrainian text)

    def kin(self, i):
        g = self.t.anc.get(i)
        male = self.t.P[i]["sex"] == "M"
        if g is not None:
            if g == 0:
                return f"{'сам' if male else 'сама'} {self.t.my_name}", i
            if g == 1:
                return ("батько" if male else "мати"), i
            if g == 2:
                return ("дід" if male else "баба"), i
            pra = "пра" * (g - 2)
            return pra + ("дід" if male else "баба"), i
        for s, full in self.t.siblings(i):
            if s in self.t.anc:
                half = "" if full else "неповнорідний " if male else "неповнорідна "
                return f"{half}{'брат' if male else 'сестра'} прямого предка" if s != self.t.me else f"брат чи сестра {self.t.my_name_genitive}", s
        root = self.t.blood_root(i)
        if root:
            return "нащадок прямого предка", root
        for f in self.t.P[i]["families"]:
            for s in self.t.spouses(f):
                if s != i:
                    return ("чоловік" if male else "дружина"), s
        return "родич через шлюб", None

    def kin_en(self, i):
        g, male = self.t.anc[i], self.t.P[i]["sex"] == "M"
        if g == 0:
            return self.t.my_name
        word = "father" if male else "mother"
        return "great-" * (g - 2) + "grand" + word if g > 1 else word

    def years_ua(self, i):
        """Years for the Ukrainian text of a person page."""
        years = self.years(i) or ""
        for en, ua in (("c. ", "бл. "), ("before ", "до "), ("after ", "після "), ("b. ", "нар. "), ("d. ", "пом. ")):
            years = years.replace(en, ua)
        return years

    def link_ua(self, i):
        years = self.years_ua(i)
        text = self.display(i).replace("Unknown", "Невідомо") + (f" ({years})" if years else "")
        if i not in self.t.inside:
            return text
        return self.link(i) if text == self.title[i] else f"[[{self.title[i]}|{text}]]"

    def source_link_ua(self, m):
        return f"[[{self.sources[m]['title']}|{self.sources[m]['title_ua']}]]"

    def family_box(self, i):
        t = self.t
        lines = []
        kin, via = self.kin(i)
        if i != self.t.me:
            text = kin if via in (i, None) else f"{kin}: {self.link_ua(via)}"
            lines.append(f"**Хто це:** {text}")
        a = via if via in t.anc and (i in t.anc or via in dict(t.siblings(i))) else None
        if a and a != self.t.me:
            chain = [a]
            while chain[-1] != self.t.me:
                chain.append(t.child_of[chain[-1]])
            lines.append(f"**Шлях до {self.t.my_name_genitive}:** " + " → ".join(self.link_ua(x) for x in chain))
        elif i != self.t.me and i in t.next_hop:
            chain = [i]
            while chain[-1] != self.t.me:
                chain.append(t.next_hop[chain[-1]])
            lines.append(f"**Шлях до {self.t.my_name_genitive}:** " + " → ".join(self.link_ua(x) for x in chain))
        for f in t.P[i]["parents_family"]:
            pair = [f"**{w}:** {self.link_ua(p)}" for w, k in (("Батько", "husband"), ("Мати", "wife")) for p in t.F[f][k]]
            if pair:
                lines.append(" · ".join(pair))
        for p in t.possible_parents(i):
            lines.append(f"**{'Можливий батько' if t.P[p]['sex'] == 'M' else 'Можлива мати'}:** ❔ {self.link_ua(p)}")
        if i in t.fix["names"]:
            mark = "✅" if t.fix["names"][i].get("status") == "proven" else "❔"
            lines.append(f"{mark} {t.fix['names'][i]['why']}")
        if t.P[i].get("surname_from_father"):
            lines.append("Дівоче прізвище взято за прізвищем батька.")
        if i in t.fix["parents"]:
            lines.append(f"❔ {t.fix['parents'][i]}")
        sib = t.siblings(i)
        for full, label in ((True, "Брати й сестри"), (False, "Неповнорідні брати й сестри")):
            names = [self.link_ua(s) for s, x in sib if x == full]
            if names:
                lines.append(f"**{label}:** " + ", ".join(names))
        for f in t.P[i]["families"]:
            other = [self.link_ua(s) for s in t.spouses(f) if s != i]
            wed = next((e for e in t.F[f]["events"] if e["type"] == "MARR" and e.get("date")), None)
            row = (f"**{'Дружина' if t.P[i]['sex'] == 'M' else 'Чоловік'}:** " + ", ".join(other)) if other else "**Інший з батьків:** невідомо"
            if wed:
                row += f", шлюб {human_date(wed['date'])}"
            lines.append(row)
            if t.F[f]["children"]:
                lines.append("**Діти:** " + ", ".join(map(self.link_ua, t.F[f]["children"])))
        if t.possible_children(i):
            lines.append("**Можливі діти:** ❔ " + ", ".join(map(self.link_ua, t.possible_children(i))))
        return quote("\n\n".join(lines), "Родина", "info", "")

    def fact_block(self, i, owner, e, other):
        head = self.event_name(e) + (f" · {human_date(e['date'])}" if e.get("date") else "")
        out = [f"### {head}"]
        if other:
            out.append(f"- З ким: {self.link_ua(other)}")
        if e.get("place"):
            out.append(f"- Місце: {e['place']}")
        if e.get("age"):
            out.append(f"- Вік: {e['age']}")
        if e.get("cause"):
            out.append(f"- Причина: {e['cause']}")
        if e.get("value") not in (None, "Y") and not only_urls(e["value"]):
            out.append(f"- {linkify(e['value'])}")
        if e.get("email"):
            out.append(f"- Пошта: {clean(e['email'])}")
        if e.get("address"):
            out.append("- Адреса: " + ", ".join(x for a in e["address"] for x in ([a] if isinstance(a, str) else a) if x))
        if e["type"] != "RESI":
            st, why = self.status(owner, e)
            out.append(f"- Статус: {STATUS[st]}" + (f". {why}" if why else ""))
        media = list(OrderedDict.fromkeys(self.t.canon(m) for m in e.get("media", [])))
        links = [md_url(u) for u in self.event_urls(owner, e).values()]
        fact, loose = self.loose_links(i)
        if fact is e:
            links += [md_url(u) + " (з нотатки профілю)" for u in loose.values()]
        proofs = [self.source_link_ua(m) for m in media] + links
        if proofs:
            out.append("- Докази: " + " · ".join(proofs))
        notes = list(OrderedDict.fromkeys(clean(n) for n in e.get("notes", []) if not only_urls(n)))
        notes = [n for n in notes if not any(n != x and n in x for x in notes)]
        for n in notes:
            out += ["", quote(linkify(n), "Нотатка", fold="+" if len(n) > 500 else "")]
        for m in media:
            out += ["", self.embed(m, 600)] + ([f"_{self.caption(m)}_"] if self.caption(m) else [])
        return "\n".join(out)

    def portrait(self, i):
        media = self.t.P[i]["media"]
        prim = {m for m in media for u in self.t.M[m]["used_by"] if u["id"] == i and u["event"] is None and u["primary"]}
        cuts = [m for m in media if self.t.M[m]["cutout_of"]]
        photos = [m for m in media if not self.is_document(m) and self.t.M[m]["form"] in ("jpg", "png")]
        return next(iter([m for m in cuts if m in prim] + cuts + [m for m in photos if m in prim] + photos), None)

    def birth_scan(self, i):
        """The picture of the person's birth record, to stand in when there is no portrait or photo."""
        for e in self.t.P[i]["events"]:
            if e["type"] not in ("BIRT", "BAPM"):
                continue
            for m in map(self.t.canon, e.get("media", [])):
                # a scan that also supports another kind of fact may be a different record attached by mistake
                if self.t.M[m]["form"] in ("jpg", "png") and all(
                        x["type"] in ("BIRT", "BAPM") for _, x in self.sources[m]["facts"]):
                    return m
        return None

    def person_page(self, i):
        t, p = self.t, self.t.P[i]
        facts = self.facts(i)
        used = {t.canon(m) for _, e, _ in facts for m in e.get("media", [])}
        face = self.portrait(i)
        rest = list(OrderedDict.fromkeys(t.canon(m) for m in p["media"] if not t.M[m]["cutout_of"]))
        second = {x for x, c in self.t.fix.get("second_copies", {}).items() if c["of"] in used}
        docs = [m for m in rest if m not in used | second and (m in self.sources or self.is_document(m))]
        photos = [m for m in rest if m not in used | second and m not in docs]

        front = OrderedDict(cr_type="person", cr_id=cr_id(i), name=p["name"])
        front["nickname"] = p["names"].get("NICK")
        front["married_name"] = p["names"].get("_MARNM")
        front["sex"] = {"M": "male", "F": "female"}.get(p["sex"], "unknown")
        for key, place, kind in (("born", "birth_place", "BIRT"), ("died", "death_place", "DEAT")):
            e = next((e for e in p["events"] if e["type"] == kind), {})
            front[key], front[place] = iso_date(e.get("date")), e.get("place")
            src = [f"[[{self.sources[t.canon(m)]['title']}]]" for m in e.get("media", [])]
            front[f"sourced_{'birth' if kind == 'BIRT' else 'death'}_date"] = src
        inside = lambda ids: [x for x in ids if x in t.inside]
        for key, k in (("father", "husband"), ("mother", "wife")):
            ids = inside([x for f in p["parents_family"] for x in t.F[f][k]])
            if ids:
                front[key], front[key + "_id"] = self.link(ids[0]), cr_id(ids[0])
        for p2 in inside(t.possible_parents(i)):
            key = "possible_father" if t.P[p2]["sex"] == "M" else "possible_mother"
            front[key], front[key + "_id"] = self.link(p2), cr_id(p2)
        maybe = inside(t.possible_children(i))
        front["possible_children"], front["possible_children_id"] = [self.link(x) for x in maybe], [cr_id(x) for x in maybe]
        spouses = inside([s for f in p["families"] for s in t.spouses(f) if s != i])
        kids = inside([c for f in p["families"] for c in t.F[f]["children"]])
        for key, ids in (("spouse", spouses), ("children", kids)):
            front[key], front[key + "_id"] = [self.link(x) for x in ids], [cr_id(x) for x in ids]
        avatar = face or self.birth_scan(i)
        front["media"] = [f"[[{self.file(avatar)}]]"] if avatar else []
        front["sources"] = list(dict.fromkeys(f"[[{self.sources[m]['title']}]]" for m in self.sources if m in used))
        front["generation"] = t.anc.get(i)
        front["myheritage_id"] = i if p["site_url"] else None
        front["tags"] = ["person"] + (["direct-ancestor"] if t.anc.get(i) else [])

        out = [yaml(front) + f"# {self.display(i)}".replace("Unknown", "Невідомо")]
        sub = [x for x in (self.years_ua(i), f"«{p['names']['NICK']}»" if p["names"].get("NICK") else "",
                           f"у шлюбі {p['names']['_MARNM']}" if p["names"].get("_MARNM") else "") if x]
        if sub:
            out.append("_" + ", ".join(sub) + "_")
        if avatar:
            out.append(self.embed(avatar, 200))
        out.append(self.family_box(i))
        if t.fix["questions"].get(i):
            out.append(quote("\n".join("- " + linkify(q) for q in t.fix["questions"][i]), "Відкриті питання", "question", ""))
        if i in self.views.people:
            out += [x for x in (self.views.timeline(i), self.views.geography(i)) if x]
        shown = {k for o, e, _ in facts for k in self.event_urls(o, e)} | set(self.loose_links(i)[1])
        notes = [n for n in p["notes"] if not (only_urls(n) and all(url_key(u) in shown for u in urls(n)))]
        if notes:
            out += ["## Історія", *[linkify(n).replace("\n", "  \n") for n in notes]]
        if t.fix.get("occupations", {}).get(i):
            out.append("## Стан і заняття\n\n" + "\n".join("- " + linkify(x) for x in t.fix["occupations"][i]))
        for rec in t.fix.get("memories", []):
            if rec["people"].get(i):
                out.append(f"## Спогади\n\n_Зі слів {rec['teller']}, записано {rec['date']}, документами не перевірено:_ "
                           f"[[{rec['page']}|запис розмови]]\n\n" + "\n".join("- " + linkify(x) for x in rec["people"][i]))
        if facts:
            out += ["## Факти", *[self.fact_block(i, *f) for f in facts]]
        if docs:
            out.append("## Згадується в документах")
            for m in docs:
                s = self.sources.get(m)
                ai = "AI Bio" in (t.M[m]["title"] or "")
                page = self.existing.get(t.M[m].get("page_cr_id"))
                name = self.source_link_ua(m) if s else f"[[{page}|{t.M[m].get('title_ua') or page}]]" if page else f"[[{self.file(m)}|{'AI-біографія MyHeritage, не доказ' if ai else t.M[m]['title'] or self.file(m)}]]"
                out.append(f"- {name}" + ("" if ai else f"\n\n{self.embed(m, 600)}"))
        if photos:
            out += ["## Фото й аудіо", " ".join(self.embed(m, 220) for m in photos)]
            out += [f"_{self.caption(m)}_" for m in photos if self.caption(m)]
        if p["site_url"]:
            out.append(f"[Картка на MyHeritage]({p['site_url']})")
        return "\n\n".join(out) + "\n"

    # vault-wide pages

    def home(self):
        t = self.t
        gens = defaultdict(list)
        for i, g in t.anc.items():
            gens[g].append(i)
        labels = {1: "Parents", 2: "Grandparents", 3: "Great-grandparents", 4: "Great-great-grandparents"}
        out = [yaml(OrderedDict(tags=["navigation"])) + "# Family Tree", "",
               f"Start with yourself: {self.link(self.t.me)}. Chart: [[Ancestor Tree.canvas|Ancestor Tree]]. "
               "See also: [[Open Questions]], [[Questions for Relatives]], [[Search Log]], [[Photo Album]].", "",
               ]
        if self.views.config["branches"]:
            out += ["Branches: " + ", ".join(f"[[{b['file']}]]" for b in self.views.config["branches"]) + ".", ""]
        for g in sorted(gens):
            if not g:
                continue
            out += [f"## {labels.get(g, f'Generation {g}')}", "| Ancestor | Child | Siblings |", "|---|---|---|"]
            for i in gens[g]:
                sib = ", ".join(self.link(s) for s, _ in t.siblings(i)) or "unknown"
                out.append(f"| {self.link(i)} | {self.link(t.child_of[i])} | {sib} |")
            out.append("")
        out += ["## Fact status marks",
                "- ✅ **доведено** (proven): the document has been read and supports the fact.",
                "- 📄 **є доказ, ще не звірено** (evidence attached): a scan or link is attached, its text has not been checked yet.",
                "- ▫️ **без документа** (undocumented): carried over from the tree, no scan or link.",
                "- ❔ **припущення** (assumption): a deliberate guess.", "",
                "A name without a link means that person has no page yet."]
        return "\n".join(out) + "\n"

    def questions(self):
        out = [yaml(OrderedDict(tags=["navigation"])) + "# Open Questions", ""]
        for i, qs in self.t.fix["questions"].items():
            if i in self.t.inside:
                out += [f"- {self.link(i)}: {linkify(q)}" for q in qs]
        for i, why in self.t.fix["parents"].items():
            if i in self.t.inside:
                out.append(f"- {self.link(i)}: {why}")
        return "\n".join(out) + "\n"

    def relatives_page(self):
        data = self.t.fix["lists"]
        out = [yaml(OrderedDict(tags=["navigation"])) + "# Questions for Relatives"]
        if data.get("relatives_intro"):
            out.append(data["relatives_intro"])
        asked = OrderedDict()
        for q in data["questions"]:
            if "ask" in q:
                asked.setdefault(q["ask"]["who"], []).append(q["ask"]["text"])
        for who, texts in asked.items():
            out.append(f"## {who}\n" + "\n".join(f"{n}. {x}" for n, x in enumerate(texts, 1)))
        return "\n\n".join(out) + "\n"

    def status_page(self):
        data = self.t.fix["lists"]
        out = [yaml(OrderedDict(tags=["navigation"])) + "# Branch Status"]
        if data.get("lines_intro"):
            out.append(data["lines_intro"])
        groups = OrderedDict()
        for x in data["lines"]:
            gaps = "; ".join(q["gap"]["text"] for q in data["questions"] if "gap" in q and q["gap"]["line"] == x["line"])
            groups.setdefault(x["group"], []).append(table_row(x["line"], x.get("proven"), x.get("assumed"), gaps))
        for group, rows in groups.items():
            out.append(f"## {group}\n\n| Лінія | Підтверджено документом | Припущення або без документа | Що шукати |\n"
                       "|---|---|---|---|\n" + "\n".join(rows))
        return "\n\n".join(out) + "\n"

    def verdict_page(self, name, line):
        out = [yaml(OrderedDict(tags=["navigation"])) + f"# Verdicts - {name}",
               f"Sources already judged, from `data/verdicts/{name}.json`. The log of the line: [[{line['log']}]]."]
        for verdict, title, why in (("ruled out", "Ruled out", "Why it is not this person"),
                                    ("unclear", "Unclear", "What fits and what does not")):
            rows = [table_row(v["source"], v["for"] if isinstance(v["for"], str) else ", ".join(map(self.link, v["for"])),
                              v["why"], v["date"]) for v in line["verdicts"] if v["verdict"] == verdict]
            out.append(f"## {title}" + (f"\n\n| Source | Checked for | {why} | Date |\n|---|---|---|---|\n" + "\n".join(rows)
                                        if rows else "\n\nNothing yet."))
        return "\n\n".join(out) + "\n"

    def album(self):
        out = [yaml(OrderedDict(tags=["navigation"])) + "# Photo Album", "", "| Photo | People |", "|---|---|"]
        done, tagged = set(), defaultdict(list)
        for i, p in self.t.P.items():
            for m in p["media"]:
                tagged[self.t.canon(m)].append(i)
        for m in sorted(self.t.M):
            c = self.t.canon(m)
            who = OrderedDict.fromkeys(tagged[c])
            if c in done or self.folder(c) != "Photos" or not any(w in self.t.inside for w in who):
                continue
            done.add(c)
            out.append(f"| {self.embed(c, 200)} | {', '.join(map(self.link, who))} |".replace("|200]]", "\\|200]]"))
        rest = [m for m in sorted(self.t.M) if len(self.t.inside) == len(self.t.P)
                and not tagged[self.t.canon(m)] and not self.t.M[m]["used_by"]
                and not m.startswith("N")]
        if rest:
            out += ["", "## Unidentified", " ".join(self.embed(m, 200) for m in rest)]
        return "\n".join(out) + "\n"

    def canvas(self):
        t, W, H, GX, GY = self.t, 320, 170, 90, 24
        nodes, edges, row = [], [], [0]

        def place(i):
            ps = t.parents(i)
            ys = [place(p) for p in ps]
            y = sum(ys) / len(ys) if ys else row[0] * (H + GY)
            if not ys:
                row[0] += 1
            kin = self.kin_en(i)
            nodes.append(dict(id=i, type="text", x=t.anc[i] * (W + GX), y=round(y), width=W, height=H,
                              color="5" if t.P[i]["sex"] == "M" else "6",
                              text=f"**[[{self.title[i]}|{self.display(i)}]]**\n{self.years(i) or 'dates unknown'}\n{kin}"))
            for p in ps:
                edges.append(dict(id=f"{i}-{p}", fromNode=i, fromSide="right", toNode=p, toSide="left", toEnd="none",
                                  **({"label": "assumed"} if i in t.fix["parents"] else {})))
            for p in [p for p in t.possible_parents(i) if p in t.inside]:
                nodes.append(dict(id=p, type="text", x=(t.anc[i] + 1) * (W + GX), y=row[0] * (H + GY), width=W, height=H,
                                  color="5" if t.P[p]["sex"] == "M" else "6",
                                  text=f"**[[{self.title[p]}|{self.display(p)}]]**\n{self.years(p) or 'dates unknown'}\n"
                                       f"possible {'father' if t.P[p]['sex'] == 'M' else 'mother'}"))
                row[0] += 1
                edges.append(dict(id=f"{i}-{p}", fromNode=i, fromSide="right", toNode=p, toSide="left", toEnd="none",
                                  label="possible"))
            return y

        place(self.t.me)
        return json.dumps(dict(nodes=nodes, edges=edges), ensure_ascii=False, indent=1) + "\n"

    # writing

    def write(self, rel, text):
        dst, base = ROOT / rel, BASE / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        base.parent.mkdir(parents=True, exist_ok=True)
        self.written.add(rel)
        if rel in self.keep and dst.exists():
            base.write_text(text, encoding="utf-8")
            return
        old = base.read_text(encoding="utf-8") if base.exists() else None
        now = dst.read_text(encoding="utf-8") if dst.exists() else None
        if now is None or now == old:
            dst.write_text(text, encoding="utf-8")
        elif now != text and old != text:
            merged = None
            if old is not None and rel.endswith(".md"):
                with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md") as new:
                    new.write(text)
                    new.flush()
                    r = subprocess.run(["git", "merge-file", "-p", str(dst), str(base), new.name], capture_output=True)
                    merged = r.stdout.decode("utf-8") if r.returncode == 0 else None
            if merged is None:
                self.problem(f"manual edits conflict with new data, your version kept: {rel} "
                             f'(update the page, then chyi-ty build --keep "{rel}")')
                return
            dst.write_text(merged, encoding="utf-8")
            self.stats["merged with manual edits"] += 1
        base.write_text(text, encoding="utf-8")

    def problem(self, text):
        self.problems += 1
        self.warnings.append(text)

    def remove_orphans(self):
        """Pages made earlier for something that is not in the tree any more."""
        for folder in ("People", "Sources", "Places", "Branches", "Search Log"):
            for base in sorted((BASE / folder).glob("**/*.md")):
                rel = base.relative_to(BASE).as_posix()
                if rel in self.written:
                    continue
                page = ROOT / rel
                if page.exists() and page.read_text(encoding="utf-8") != base.read_text(encoding="utf-8"):
                    self.problem(f"nothing in the data makes this page any more, but it was edited by hand: {rel} "
                                 "(move what is worth keeping, then delete it)")
                    continue
                if page.exists():
                    page.unlink()
                    self.stats["pages removed"] += 1
                    print(f"removed {rel}")
                base.unlink()

    def build(self):
        for i in self.t.ids:
            self.write(f"People/{self.title[i]}.md", self.person_page(i))
        for m, s in self.sources.items():
            if self.t.M[m].get("hand_page"):  # the import wrote this page from a source record
                self.written.add(f"Sources/{s['title']}.md")
            else:
                self.write(f"Sources/{s['title']}.md", self.source_page(m))
        for b in self.views.config["branches"]:
            self.write(f"Branches/{b['file']}.md", self.views.branch_page(b, yaml))
        for name, p in self.views.used.items():  # after the pages that link to them
            self.write(f"Places/{safe(name)}.md", self.views.place_page(p, cr_id, yaml))
        self.write("Home.md", self.home())
        self.write("Open Questions.md", self.questions())
        if (DATA / "questions.json").is_file():
            self.write("Questions for Relatives.md", self.relatives_page())
            self.write("Branch Status.md", self.status_page())
        for name, line in load_verdicts(ROOT).items():
            self.write(f"Search Log/Verdicts - {name}.md", self.verdict_page(name, line))
        self.write("Photo Album.md", self.album())
        self.write("Ancestor Tree.canvas", self.canvas())
        self.stats["people"], self.stats["sources"] = len(self.t.ids), len(self.sources)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--media", type=Path, help="folder with the media files of the MyHeritage export")
    a.add_argument("--scope", choices=["direct", "all"], default="all")
    a.add_argument("--keep", action="append", default=[], metavar="PAGE",
                   help="keep your version of this page where it conflicts with the data")
    a.add_argument("--strict", action="store_true", help="fail when a page conflicts with the data or has nothing behind it")
    args = a.parse_args()
    v = Vault(Tree(args.scope), args.media, args.keep)
    if args.scope == "all" and v.stale:  # a smaller scope tells namesakes apart differently
        rename_pages(v.stale)
        v = Vault(Tree(args.scope), args.media, args.keep)
    v.build()
    if args.scope == "all":  # a smaller scope leaves people out, their pages stay
        v.remove_orphans()
    print(", ".join(f"{k}: {n}" for k, n in v.stats.items()))
    for w in v.warnings:
        print("WARNING:", w, file=sys.stderr)
    unknown = v.keep - v.written
    if unknown:
        sys.exit(f"--keep: not a generated page: {', '.join(sorted(unknown))}")
    if args.strict and v.problems:
        sys.exit(1)


if __name__ == "__main__":
    main()
