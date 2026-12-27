#!/usr/bin/env python3
"""Export the vault to GEDCOM 5.5.1, to replace the outdated tree on MyHeritage.

    chyi-ty export --original EXPORT.ged    both files, with picture links taken from a MyHeritage export
    chyi-ty export                          export/tree-local.ged only
    chyi-ty check-gedcom                    check that nothing was lost

The pages are read, not the MyHeritage export, so manual edits are included. The data is used only
for what a page does not say: parts of a name, family numbers, "died" without any detail.

export/tree-local.ged      pictures as paths to Scans/, Photos/, Portraits/ (keep it inside the repository)
export/tree-myheritage.ged pictures as links from the MyHeritage export, for "Import GEDCOM" on the site
export/upload-by-hand.md      files that have no link and must be attached on the site by hand

Record numbers are stable (MyHeritage ids for people, families and pictures), so the file can be made again.
"""
import argparse, json, re, subprocess, sys
from collections import OrderedDict, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build
from pages import MEDIA_DIRS, properties
from views import GENERATED

ROOT = build.ROOT
TAGS = {"Народження": "BIRT", "Хрещення": "BAPM", "Смерть": "DEAT", "Поховання": "BURI", "Шлюб": "MARR",
        "Розлучення": "DIV", "Професія": "OCCU", "Контакти": "RESI", "Віросповідання": "RELI"}
COUPLE = ("MARR", "DIV")
MONTHS = list(build.MONTHS)
WIKI = re.compile(r"(!?)\[\[([^\]|#]+)(#[^\]|]*)?(?:\|([^\]]*))?\]\]")
MDLINK = re.compile(r"\[([^\]\[]*)\]\(<([^>]*)>\)|\[([^\]\[]*)\]\((https?://[^)\s]+)\)")
MEDIA_EXT = re.compile(r"\.(jpe?g|png|gif|tiff?|pdf|m4a|ogg|mp3|mp4)$", re.I)
QUAY = {"✅": "3", "📄": "2", "▫": "1", "❔": "1"}


# ---------- text ----------

def plain(s):
    """Markdown of a page as plain text."""
    s = WIKI.sub(lambda m: "" if m[1] else (m[4] or m[2] + (m[3] or "")), s)
    s = MDLINK.sub(lambda m: (m[2] or m[4]) if (m[1] or m[3]).split(" ")[0] in (m[2] or m[4])
                   else f"{m[1] or m[3]}: {m[2] or m[4]}", s)
    out = []
    for line in s.split("\n"):
        line = re.sub(r"^(>\s?)+", "", line.rstrip())
        line = re.sub(r"^\[!\w+\][+-]?\s*", "", line)
        line = re.sub(r"^#{1,6} ", "", line)
        line = re.sub(r"^_(.*)_$", r"\1", line.replace("**", ""))
        out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def parse_date(s):
    """The reverse of build.human_date."""
    def one(x):
        if m := re.fullmatch(r"(\d{1,2}) (\S+)", x.strip()):  # a day with no year
            if m[2] in build.MONTHS_UA:
                return f"{int(m[1])} {MONTHS[build.MONTHS_UA.index(m[2]) - 1]}"
        m = re.fullmatch(r"(?:(\d{1,2}) )?(?:(\S+) )?(\d{3,4})", x.strip())
        if not m:
            return None
        if not m[2]:
            return None if m[1] else m[3]
        for names in (build.MONTHS_UA, build.MONTHS_UA_NOM):
            if m[2] in names:
                return (f"{int(m[1])} " if m[1] else "") + f"{MONTHS[names.index(m[2]) - 1]} {m[3]}"
        return None
    if m := re.fullmatch(r"між (.+) та (.+)", s):
        a, b = one(m[1]), one(m[2])
        return a and b and f"BET {a} AND {b}"
    if m := re.fullmatch(r"(.+) – (.+)", s):
        a, b = one(m[1]), one(m[2])
        return a and b and f"FROM {a} TO {b}"
    for word, tag in (("приблизно", "ABT"), ("до", "BEF"), ("після", "AFT"), ("від", "FROM")):
        if s.startswith(word + " "):
            d = one(s[len(word) + 1:])
            return d and f"{tag} {d}"
    return one(s)


# ---------- GEDCOM writing ----------

def wrap(level, tag, value):
    """One value as GEDCOM lines: CONT for new lines, CONC for long ones. Lines stay under 255 bytes."""
    out = []
    for n, para in enumerate(str(value).replace("@", "@@").split("\n")):
        chunks = []
        while len(para.encode()) > 200:
            cut = len(para.encode()[:200].decode(errors="ignore"))
            # never split next to a space (importers trim it) or inside "@@"
            while cut > 1 and (para[cut - 1] in " @\t" or para[cut] in " @\t"):
                cut -= 1
            chunks.append(para[:cut])
            para = para[cut:]
        chunks.append(para)
        for k, chunk in enumerate(chunks):
            if n == 0 and k == 0:
                out.append(f"{level} {tag} {chunk}".rstrip())
            else:
                out.append(f"{level + 1} {'CONC' if k else 'CONT'} {chunk}".rstrip())
    return out


class Event:
    def __init__(self, tag, label=None):
        self.tag, self.label = tag, label
        self.value = self.date = self.place = self.age = self.cause = self.email = None
        self.address, self.notes, self.sources, self.media = [], [], OrderedDict(), OrderedDict()
        self.quay = None

    def key(self):
        return self.tag, self.label, self.date, self.place

    def merge(self, other):
        self.value = self.value or other.value
        self.notes += [n for n in other.notes if n not in self.notes]
        self.sources.update(other.sources)
        self.media.update(other.media)


# ---------- reading the vault ----------

def tracked_files():
    """name → path of every picture, also in a checkout without the pictures themselves (CI)."""
    out = subprocess.run(["git", "-c", "core.quotePath=false", "ls-files", "-z", *MEDIA_DIRS], cwd=ROOT,
                         capture_output=True, text=True, check=True).stdout.split("\0")
    disk = [p.relative_to(ROOT).as_posix() for d in MEDIA_DIRS for p in (ROOT / d).glob("*")]
    return {Path(p).name: p for p in out + disk if p}


def sections(body):
    """[(heading or "", text)] for the ## sections of a page."""
    parts = re.split(r"^## (.*)$", body, flags=re.M)
    return [("", parts[0])] + list(zip(parts[1::2], parts[2::2]))


def body_of(text):
    return re.sub(r"\A---\n.*?\n---\n", "", text.replace("\r\n", "\n"), flags=re.S)


class Export:
    def __init__(self):
        self.tree = build.Tree("all")
        self.files = tracked_files()
        self.warnings = []
        self.pages = {}
        for folder in ("People", "Sources"):
            for f in sorted((ROOT / folder).glob("**/*.md")):
                text = f.read_text(encoding="utf-8")
                self.pages[f.stem] = (folder, properties(text), body_of(text))
        mh = {build.cr_id(i): i for i in self.tree.P}
        self.xref = {}  # page title → record number
        for title, (folder, props, _) in self.pages.items():
            if folder == "People":
                self.xref[title] = mh.get(props["cr_id"]) or "I" + props["cr_id"].replace("-", "")[:12]
        self.sources = {t: "S" + p["cr_id"].replace("-", "")[:12] for t, (d, p, _) in self.pages.items() if d == "Sources"}
        self.source_titles = {}
        self.media_titles = {}
        self.families = self.read_families()
        self.people = OrderedDict((self.xref[t], self.read_person(t))
                                  for t, (d, _, _) in self.pages.items() if d == "People")

    # families: from the father, mother and spouse properties of the pages

    def read_families(self):
        known = {}
        for f, fam in self.tree.F.items():
            known.setdefault((tuple(fam["husband"][:1]), tuple(fam["wife"][:1])), f)
        by_cr = {p["cr_id"]: t for t, (d, p, _) in self.pages.items() if d == "People"}
        out = OrderedDict()

        def family(husband, wife):
            key = (husband, wife)
            number = known.get(((husband,) if husband else (), (wife,) if wife else ()))
            number = number or "F" + "".join(x[1:] for x in key if x)
            return out.setdefault(number, {"husband": husband, "wife": wife, "children": [], "events": []})

        for title, (folder, props, _) in self.pages.items():
            if folder != "People":
                continue
            pair = [by_cr.get(props.get(k + "_id")) for k in ("father", "mother")]
            if any(pair):
                family(*[x and self.xref[x] for x in pair])["children"].append(self.xref[title])
        for title, (folder, props, _) in self.pages.items():
            if folder != "People":
                continue
            me = self.xref[title]
            for other in (by_cr.get(x) for x in props.get("spouse_id", [])):
                o = other and self.xref[other]
                if o and not any({me, o} == {f["husband"], f["wife"]} for f in out.values()):
                    pair = (o, me) if props.get("sex") == "female" else (me, o)
                    family(*pair)
        order = {i: n for f in self.tree.F.values() for n, i in enumerate(f["children"])}
        for f in out.values():
            f["children"].sort(key=lambda i: order.get(i, 999))
        return out

    def couple(self, a, b):
        """The family of two people, or of one person alone."""
        for number, f in self.families.items():
            if {a, b} - {None} <= {f["husband"], f["wife"]} and (b or not (f["husband"] and f["wife"])):
                return number
        female = self.tree.P.get(a, {}).get("sex") == "F"
        number = "F" + "".join(x[1:] for x in (a, b) if x)
        self.families[number] = {"husband": b if female else a, "wife": a if female else b, "children": [], "events": []}
        return number

    # person page

    def media(self, event_or_dict, name, title=None):
        if name not in self.files:
            if MEDIA_EXT.search(name):
                self.warnings.append(f"file not in the repository: {name}")
            return False
        event_or_dict[name] = True
        if title:
            self.media_titles.setdefault(name, title)
        return True

    def scan_links(self, text, into_sources, into_media):
        for embed, target, _, label in WIKI.findall(text):
            if target in self.sources:
                into_sources[target] = True
                for name in self.scans_of(target):
                    self.media(into_media, name)
                if label:
                    self.source_titles.setdefault(target, label)
            elif target in self.files:
                self.media(into_media, target, None if embed or MEDIA_EXT.search(label or "x.jpg") else label)

    def scans_of(self, source):
        _, props, body = self.pages[source]
        found = WIKI.findall(body + " ".join(props.get("media", [])))
        return list(OrderedDict.fromkeys(t for _, t, _, _ in found if t in self.files))

    def read_fact(self, me, block):
        head, _, rest = block.partition("\n")
        name, _, date = head.partition(" · ")
        tag = TAGS.get(name.strip(), "EVEN")
        e = Event(tag, None if tag != "EVEN" else name.strip())
        if date:
            e.date = parse_date(date.strip())
            if not e.date:
                self.warnings.append(f"{me}: date not understood, kept as text: {date}")
                e.date = f"({date.strip()})"
        partner, extra, last_media = None, [], None
        for chunk in re.split(r"\n\s*\n", rest.strip()):
            if chunk.startswith(">"):
                e.notes.append(plain(re.sub(r"\A> \[!note\][+-]? *Нотатка\n?", "", chunk)))
                self.scan_links(chunk, e.sources, e.media)
                continue
            for line in chunk.split("\n"):
                field = re.match(r"- (З ким|Місце|Вік|Причина|Пошта|Адреса|Статус|Докази): (.*)", line)
                if field:
                    key, value = field[1], field[2]
                    if key == "З ким":
                        target = next((m[1] for m in WIKI.findall(value) if m[1] in self.xref), None)
                        partner = self.xref.get(target)
                        if not partner:
                            e.notes.append(f"З ким: {plain(value)}")
                    elif key == "Статус":
                        e.quay = QUAY.get(value[0])
                        e.notes.insert(0, f"Статус: {plain(value)}")
                    elif key == "Докази":
                        self.scan_links(value, e.sources, e.media)
                        e.notes.append("Докази: " + plain(value))
                    else:
                        setattr(e, {"Місце": "place", "Вік": "age", "Причина": "cause", "Пошта": "email",
                                    "Адреса": "address"}[key], value)
                elif line.startswith("!["):
                    for _, target, _, _ in WIKI.findall(line):
                        self.media(e.media, target)
                        last_media = target
                elif re.fullmatch(r"_.*_", line) and last_media:
                    self.media_titles[last_media] = plain(line)
                    e.notes.append(plain(line))
                elif line.startswith("- ") and tag in ("OCCU", "RELI") and not e.value and "](" not in line:
                    e.value = plain(line[2:])
                elif line.strip():
                    self.scan_links(line, e.sources, e.media)
                    extra.append(plain(line.removeprefix("- ")))
        e.notes += extra
        return e, partner

    def read_person(self, title):
        _, props, body = self.pages[title]
        me = self.xref[title]
        data = self.tree.P.get(me)
        p = {"page": title, "props": props, "events": [], "notes": [], "sources": OrderedDict(),
             "media": OrderedDict(), "portrait": None, "site": None}
        name = props.get("name")
        given, surname = name or title, ""
        if data and not name:  # the given name is unknown
            given, surname = data["names"].get("GIVN") or "", data["names"].get("SURN") or ""
        elif data:
            given, surname = data["names"].get("GIVN") or "", data["names"].get("SURN") or ""
            if re.sub(r"\s+", " ", data["name"]).strip() != re.sub(r"\s+", " ", name).strip():
                surname = surname if surname and name.endswith(surname) else ""
                given = name.removesuffix(surname).strip()
                self.warnings.append(f"{me}: name on the page differs from the data: {name}")
        p["given"], p["surname"] = given.strip(), surname.strip()
        site = re.search(r"^\[Картка на MyHeritage\]\((\S+)\)$", body, re.M)
        if site:
            p["site"], body = site[1], body.replace(site[0], "")
        quote = re.search(r"^> \[!quote\]- Цитати MyHeritage.*(\n>.*)*", body, re.M)
        if quote:
            body = body.replace(quote[0], "")

        for head, text in sections(body):
            if head == "Факти":
                for block in re.split(r"^### ", text, flags=re.M)[1:]:
                    e, partner = self.read_fact(me, block)
                    if e.tag in COUPLE or partner:
                        if partner or e.tag == "DIV":
                            fam = self.families[self.couple(me, partner)]["events"]
                            same = next((x for x in fam if x.key() == e.key()), None)
                            same.merge(e) if same else fam.append(e)
                            continue
                        e.tag, e.label = "EVEN", "Шлюб"
                    p["events"].append(e)
            elif not head:
                # the text above the sections: portrait, family box and open questions
                for _, target, _, _ in WIKI.findall("\n".join(re.findall(r"^!\[\[.*", text, re.M))):
                    if self.media(p["media"], target):
                        p["portrait"] = target
                for box in re.findall(r"^> \[!\w+\].*(?:\n>.*)*", text, re.M):
                    title_line, *lines = box.split("\n")
                    if "Родина" in title_line:
                        # links between relatives are in the family records, keep only the explanations
                        keep = [l for l in lines if re.match(r"> (❔|✅|\*\*Можлив|\*\*Інший)", l)]
                        if keep:
                            self.scan_links("\n".join(keep), p["sources"], p["media"])
                            p["notes"].append("Родина\n" + plain("\n".join(keep)))
                    else:
                        self.scan_links(box, p["sources"], p["media"])
                        p["notes"].append(plain(box))
                loose = re.sub(r"^(>.*|# .*|!\[\[.*|_.*_)$", "", text, flags=re.M).strip()
                if loose:
                    p["notes"].append(plain(loose))
            elif head in GENERATED:
                continue
            else:
                self.scan_links(text, p["sources"], p["media"])
                if head == "Фото й аудіо":
                    text = re.sub(r"!\[\[[^\]]*\]\]", "", text)
                if plain(text):
                    p["notes"].append(f"{head}\n\n{plain(text)}")
        if quote:
            p["notes"].append(plain(quote[0]))
        for ref in props.get("sources", []) + props.get("media", []):
            self.scan_links(ref, p["sources"], p["media"])
        # portraits cut out of group photos that the page does not show
        for m in (data["media"] if data else []):
            if self.tree.M[m]["cutout_of"]:
                self.media(p["media"], Path(self.tree.M[self.tree.canon(m)]["file"]).name)
        # "born" or "died" is known without any detail: a page shows no block for it
        for e in (data["events"] if data else []):
            if e["type"] in ("BIRT", "DEAT") and not any(x.tag == e["type"] for x in p["events"]):
                if set(e) - {"type", "value"} == set():
                    event = Event(e["type"])
                    event.value = "Y"
                    p["events"].append(event)
        if props.get("died") and not any(x.tag == "DEAT" for x in p["events"]):
            self.warnings.append(f"{me}: 'died' property without a fact block")
        return p

    # output

    def gedcom(self, links=None):
        """links: (file number → URL, extra MyHeritage lines) for the online variant, None for local paths."""
        out = ["0 HEAD", "1 GEDC", "2 VERS 5.5.1", "2 FORM LINEAGE-LINKED", "1 CHAR UTF-8", "1 LANG Ukrainian",
               "1 SOUR CHYI_TY", "2 NAME chyi-ty"]
        no_link = defaultdict(list)

        def obje(level, name, owner, primary=False):
            number = Path(name).stem
            path = f"../{self.files[name]}"
            if links:
                path = links["url"].get(number)
                if not path:
                    no_link[name].append(owner)
                    return
            form = Path(name).suffix[1:].lower()
            out.append(f"{level} OBJE")
            out.append(f"{level + 1} FORM {'jpg' if form == 'jpeg' else form}")
            out.append(f"{level + 1} FILE {path}")
            title = self.media_titles.get(name)
            if title:
                out.extend(wrap(level + 1, "TITL", title.replace("\n", " ")))
            extra = links["extra"].get((owner, number)) if links else None
            if extra:
                out.extend(f"{level + 1} {x}" for x in extra)
            elif primary:
                out.append(f"{level + 1} _PRIM Y")
            if re.fullmatch(r"P\d+", number):
                out.append(f"{level + 1} _PHOTO_RIN MH:{number}")

        def cite(level, title, quay=None):
            out.append(f"{level} SOUR @{self.sources[title]}@")
            if quay:
                out.append(f"{level + 1} QUAY {quay}")

        def event(e, owner):
            value = f" {e.value}" if e.value else ""
            if value and e.tag in ("OCCU", "RELI", "EVEN"):
                out.extend(wrap(1, e.tag, e.value))
            else:
                out.append(f"1 {e.tag}{value if e.value == 'Y' else ''}")
            if e.label:
                out.extend(wrap(2, "TYPE", e.label))
            for tag, v in (("DATE", e.date), ("PLAC", e.place), ("AGE", e.age), ("CAUS", e.cause)):
                if v:
                    out.extend(wrap(2, tag, v))
            if e.address:
                out.extend(wrap(2, "ADDR", e.address))
            if e.email:
                out.extend(wrap(2, "EMAIL", e.email))
            if e.notes:
                out.extend(wrap(2, "NOTE", "\n\n".join(e.notes)))
            for title in e.sources:
                cite(2, title, e.quay)
            for name in e.media:
                obje(2, name, owner)

        child_of = defaultdict(list)
        spouse_in = defaultdict(list)
        for f, fam in self.families.items():
            for c in fam["children"]:
                child_of[c].append(f)
            for s in (fam["husband"], fam["wife"]):
                if s:
                    spouse_in[s].append(f)

        for i, p in self.people.items():
            props = p["props"]
            out.append(f"0 @{i}@ INDI")
            out.extend(wrap(1, "NAME", f"{p['given']} /{p['surname']}/"))
            for tag, v in (("GIVN", p["given"]), ("SURN", p["surname"]), ("NICK", props.get("nickname")),
                           ("_MARNM", props.get("married_name"))):
                if v:
                    out.extend(wrap(2, tag, v))
            out.append(f"1 SEX {dict(male='M', female='F').get(props.get('sex'), 'U')}")
            for e in p["events"]:
                event(e, i)
            out.extend(f"1 FAMC @{f}@" for f in child_of[i])
            out.extend(f"1 FAMS @{f}@" for f in spouse_in[i])
            for n in p["notes"]:
                out.extend(wrap(1, "NOTE", n))
            for title in p["sources"]:
                cite(1, title)
            # every file of the person is also in the person's gallery, as on MyHeritage
            used = OrderedDict(p["media"])
            for e in p["events"]:
                used.update(e.media)
            for name in used:
                if name in p["media"] or not links:
                    obje(1, name, i, name == p["portrait"])
            if re.fullmatch(r"I\d{6}", i) and p["site"]:
                out.append(f"1 RIN MH:{i}")
            if p["site"]:
                out.extend(wrap(1, "_URL", p["site"]))
            out.append(f"1 REFN {props['cr_id']}")
            out.append(f"1 _UID {props['cr_id'].replace('-', '').upper()}")

        for f, fam in self.families.items():
            out.append(f"0 @{f}@ FAM")
            for tag, v in (("HUSB", fam["husband"]), ("WIFE", fam["wife"])):
                if v:
                    out.append(f"1 {tag} @{v}@")
            out.extend(f"1 CHIL @{c}@" for c in fam["children"])
            for e in fam["events"]:
                event(e, f)

        for title, s in self.sources.items():
            _, props, body = self.pages[title]
            out.append(f"0 @{s}@ SOUR")
            out.extend(wrap(1, "TITL", self.source_titles.get(title, title)))
            url = props.get("source_repository_url")
            if url:
                out.extend(wrap(1, "PUBL", url))
            text = "\n\n".join(f"{head}\n\n{plain(t)}" for head, t in sections(body) if head and head != "Scan")
            intro = plain(re.sub(r"^# .*$", "", sections(body)[0][1], flags=re.M))
            out.extend(wrap(1, "TEXT", "\n\n".join(x for x in (title, intro, text) if x)))
            for name in self.scans_of(title):
                obje(1, name, s)
            out.append(f"1 REFN {props['cr_id']}")

        # files that no page shows (for example, a photo of unknown people)
        shown = set()
        for _, props, body in self.pages.values():
            shown.update(m[1] for m in WIKI.findall(body + " ".join(props.get("media", []))))
        shown.update(n for p in self.people.values() for n in p["media"])
        for name in sorted(set(self.files) - shown):
            number = Path(name).stem
            path = links["url"].get(number) if links else f"../{self.files[name]}"
            if not path:
                no_link[name].append(None)
                continue
            out += [f"0 @O{number}@ OBJE", f"1 FILE {path}", f"2 FORM {Path(name).suffix[1:]}"]
        out.append("0 TRLR")
        return "\n".join(out) + "\n", no_link


def original_links(path):
    """Picture links and MyHeritage picture settings (face frames, cut-outs) from a MyHeritage GEDCOM export."""
    url, extra = {}, {}
    record = None
    block = []

    def close():
        rin = next((l.split("MH:")[1] for l in block if l.startswith("_PHOTO_RIN ")), None)
        if rin:
            link = next((l[5:] for l in block if l.startswith("FILE http")), None)
            if link:
                url[rin] = link
            keep = [l for l in block if re.match(r"_(PRIM|PRIM_CUTOUT|CUTOUT|PARENTRIN|PARENTPHOTO|PERSONALPHOTO|"
                                                  r"POSITION|DATE|PLACE|FILESIZE) ", l)]
            extra[record, rin] = keep
        block.clear()

    level = None
    for line in Path(path).read_text(encoding="utf-8-sig", errors="replace").splitlines():
        m = re.match(r"(\d+) (.*)", line)
        if not m:
            continue
        n, rest = int(m[1]), m[2]
        if level is not None and n <= level:
            close()
            level = None
        if n == 0:
            r = re.match(r"@(\w+)@", rest)
            record = r and r[1]
        elif rest == "OBJE":
            level = n
        elif level is not None:
            block.append(rest)
    close()
    return {"url": url, "extra": extra}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--original", help="GEDCOM exported by MyHeritage, the source of picture links")
    ap.add_argument("--out", default=str(ROOT / "export"), help="output folder (default: export/)")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    x = Export()
    text, _ = x.gedcom()
    (out / "tree-local.ged").write_bytes(text.replace("\n", "\r\n").encode("utf-8-sig"))
    if args.original:
        links = original_links(args.original)
        text, missing = x.gedcom(links)
        (out / "tree-myheritage.ged").write_bytes(text.replace("\n", "\r\n").encode("utf-8-sig"))
        title = {i: p["page"] for i, p in x.people.items()}
        for t, s in x.sources.items():
            title[s] = t
        for f, fam in x.families.items():
            title[f] = " & ".join(title[s] for s in (fam["husband"], fam["wife"]) if s)
        rows = [f"- `{x.files[n]}`: " + "; ".join(sorted({title[o] for o in who if o})) for n, who in sorted(missing.items())]
        (out / "upload-by-hand.md").write_text(
            "# Files to attach on MyHeritage by hand\n\nThey are not on MyHeritage yet, so the import cannot fetch them.\n\n"
            + "\n".join(rows) + "\n", encoding="utf-8")
        print(f"{len(missing)} files have no link, listed in upload-by-hand.md")
    print(f"people {len(x.people)}, families {len(x.families)}, sources {len(x.sources)}, files {len(x.files)}")
    for w in x.warnings:
        print("WARNING:", w)


if __name__ == "__main__":
    main()
