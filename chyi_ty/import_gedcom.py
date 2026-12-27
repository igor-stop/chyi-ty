#!/usr/bin/env python3
"""Start a new family tree from a GEDCOM file of any genealogy program or site.

    chyi-ty import FILE.ged NEW_FOLDER [--root ID] [--media FOLDER]
    cd NEW_FOLDER && chyi-ty build

NEW_FOLDER gets data/ in the format the tools read, chyi-ty.json, the pictures the GEDCOM points to
and a page for every source record. A folder that already holds a tree is never touched.

--root   whom the tree is for: a record number (I1) or a name as written in the file. Default: the first person.
--media  where the pictures are, when they are not next to the GEDCOM. Nothing is downloaded:
         a picture given as a web link stays a link.

Nothing is dropped silently: what has no place of its own is kept as a note, and the report counts it.
"""
import argparse, hashlib, json, re, shutil, subprocess, sys, uuid
from collections import Counter, OrderedDict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pages import MEDIA_DIRS, STATUS, safe, yaml
from vault import TOOLS

PICTURES = {"jpg", "jpeg", "png", "gif", "tif", "tiff", "bmp", "webp", "pdf", "m4a", "ogg", "mp3", "mp4"}
EVENTS = {"BIRT", "BAPM", "DEAT", "BURI", "MARR", "DIV", "OCCU", "RESI", "RELI", "EVEN"}
RENAMED = {"CHR": "BAPM"}
OTHER_EVENTS = {  # GEDCOM events without a type of their own here: the name shown on the page
    "ADOP": "Усиновлення", "ANUL": "Анулювання шлюбу", "BARM": "Бар-міцва", "BASM": "Бат-міцва",
    "BLES": "Благословення", "CAST": "Стан", "CENS": "Перепис", "CHRA": "Хрещення дорослої людини",
    "CONF": "Конфірмація", "CREM": "Кремація", "DIVF": "Позов про розлучення", "DSCR": "Зовнішність",
    "EDUC": "Освіта", "EMIG": "Еміграція", "ENGA": "Заручини", "FCOM": "Перше причастя", "GRAD": "Випуск",
    "IDNO": "Номер документа", "IMMI": "Імміграція", "MARB": "Оголошення про шлюб", "MARC": "Шлюбний договір",
    "MARL": "Дозвіл на шлюб", "MARS": "Шлюбна угода", "NATI": "Національність", "NATU": "Натуралізація",
    "ORDN": "Висвячення", "PROB": "Затвердження заповіту", "PROP": "Майно", "RETI": "Вихід на пенсію",
    "TITL": "Звання", "WILL": "Заповіт",
}
# record numbers and change dates of the program that made the file
BOOKKEEPING = {"RIN", "REFN", "_UID", "UID", "CHAN", "_UPD", "_CHANGE", "RFN", "AFN"}


# ---------- reading GEDCOM ----------

class Node:
    def __init__(self, tag, value=b"", xref=None):
        self.tag, self.value, self.xref, self.children = tag, value, xref, []

    def all(self, tag):
        return [c for c in self.children if c.tag == tag]

    def get(self, tag):
        return next((c.value for c in self.children if c.tag == tag), "")


def read_gedcom(path):
    """(records with CONC and CONT joined, number of broken lines). Values are joined as bytes: some programs
    cut a letter in two. Some also put a line break inside a value: such a line continues the one before."""
    raw = Path(path).read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        raw = raw.decode("utf-16").encode("utf-8")
    raw = raw.removeprefix(b"\xef\xbb\xbf")
    records, stack, broken = [], [], 0
    for n, line in enumerate(re.split(rb"\r\n|\n|\r", raw), 1):
        full, line = line, line.lstrip()
        if not line:
            continue
        m = re.fullmatch(rb"(\d+) +(?:@([^@]+)@ +)?([A-Za-z0-9_]+)(?: (.*))?", line)
        if not m or int(m[1]) > len(stack):
            if stack and not line.startswith(b"0 "):
                stack[-1].value += b"\n" + full
                broken += 1
                continue
            raise SystemExit(f"{path}, line {n}: not GEDCOM: {line[:80].decode(errors='replace')}")
        level, tag, value = int(m[1]), m[3].decode().upper(), m[4] or b""
        del stack[level:]
        if tag in ("CONC", "CONT") and stack:
            stack[-1].value += (b"\n" if tag == "CONT" else b"") + value
            continue
        node = Node(tag, value, m[2] and m[2].decode(errors="replace"))
        (stack[-1].children if stack else records).append(node)
        stack.append(node)

    head = next((r for r in records if r.tag == "HEAD"), None)
    declared = next((c.value.decode(errors="replace").upper() for c in head.children if c.tag == "CHAR"), "") if head else ""
    if declared == "ANSEL" and not raw.isascii():
        raise SystemExit(f"{path} is in the ANSEL encoding, which is not supported: export it again as UTF-8.")
    encoding = "cp1251" if declared in ("ANSI", "WINDOWS-1251", "CP1251") else "utf-8"

    def decode(node):
        node.value = node.value.decode(encoding, errors="replace")
        if not re.fullmatch(r"@[^@]+@", node.value):
            node.value = node.value.replace("@@", "@")
        for c in node.children:
            decode(c)
    for r in records:
        decode(r)
    return records, broken


def pointer(value):
    m = re.fullmatch(r"@([^@#][^@]*)@", value.strip())
    return m and m[1]


def gedcom_date(s):
    """The date without calendar marks; a date written as text loses its brackets."""
    s = re.sub(r"@#D[^@]*@\s*", "", s).strip()
    if m := re.fullmatch(r"(?:INT .*)?\((.*)\)", s):
        return m[1].strip()
    return s


# ---------- conversion ----------

class Import:
    def __init__(self, path, out, media_dir=None):
        self.path, self.out = Path(path).resolve(), Path(out).resolve()
        self.folders = [self.path.parent] + ([Path(media_dir).resolve()] if media_dir else [])
        self.records, self.broken = read_gedcom(self.path)
        self.by_xref = {r.xref: r for r in self.records if r.xref}
        head = next((r for r in self.records if r.tag == "HEAD"), None)
        self.own = bool(head) and head.get("SOUR") in ("CHYI_TY", "RODOVID")  # our own export says more than others
        self.people, self.families, self.media, self.sources = OrderedDict(), OrderedDict(), OrderedDict(), OrderedDict()
        self.kept_as_notes, self.missing, self.links = Counter(), [], []
        self.fix = dict(possible_parents={}, questions={})
        self.by_digest = {}
        self.source_pages = OrderedDict()  # record number → page

    def number(self, xref):
        clean = re.sub(r"[^A-Za-z0-9_-]", "_", xref)
        return clean or uuid.uuid4().hex[:8]

    # text

    def note_text(self, node):
        """A NOTE as text, whether it is written in place or is a record of its own."""
        ref = pointer(node.value)
        if ref and ref in self.by_xref:
            node = self.by_xref[ref]
        return node.value.strip()

    def as_note(self, node, prefix=""):
        """Anything without a place of its own, as text."""
        value = node.value
        ref = pointer(value)
        if ref and ref in self.by_xref:
            record = self.by_xref[ref]
            value = record.value or record.get("NAME") or record.get("TITL")
        lines = [f"{prefix}{node.tag}: {value}".rstrip().rstrip(":")]
        lines += [self.as_note(c, prefix + "  ") for c in node.children if c.tag not in BOOKKEEPING]
        return "\n".join(lines)

    def keep(self, node, notes):
        if node.tag not in BOOKKEEPING:
            notes.append(self.as_note(node))
            self.kept_as_notes[node.tag] += 1

    # pictures

    def find_file(self, value):
        value = value.replace("\\", "/")
        tail = re.sub(r"^([A-Za-z]:|/|\.\./|\./)+", "", value)
        for folder in self.folders:
            for candidate in (value, tail, Path(value).name):
                f = (folder / candidate).resolve()
                # only pictures, and only from the folders named: the file may come from a stranger
                if f.suffix[1:].lower() in PICTURES and any(f.is_relative_to(x) for x in self.folders) and f.is_file():
                    return f
        return None

    def add_media(self, obje, notes):
        """The number of the file of an OBJE, copied into the tree; None for a link or a missing file."""
        ref = pointer(obje.value)
        if ref:
            if ref not in self.by_xref:
                return None
            obje = self.by_xref[ref]
        file = next(iter(obje.all("FILE")), None)
        value = file.value if file else obje.value
        title = obje.get("TITL") or (file.get("TITL") if file else "") or None
        if not value:
            return None
        if re.match(r"https?://", value):
            self.links.append(value)
            notes.append(f"{title or 'Файл'}: {value}")
            return None
        found = self.find_file(value)
        if not found:
            self.missing.append(value)
            notes.append(f"Файл, якого немає: {Path(value.replace(chr(92), '/')).name}" + (f" ({title})" if title else ""))
            return None
        digest = hashlib.md5(found.read_bytes()).hexdigest()
        if digest in self.by_digest:
            m = self.by_digest[digest]
        else:
            m = found.stem if re.fullmatch(r"[NP]\d+", found.stem) and found.stem not in self.media else None
            n = 1
            while not m:
                m, n = (f"P{n:06}" if f"P{n:06}" not in self.media else None), n + 1
            folder = found.parent.name if found.parent.name in MEDIA_DIRS else None
            name = m + found.suffix.lower()
            self.by_digest[digest] = m
            self.media[m] = dict(id=m, file=f"media/{name}", form=found.suffix[1:].lower().replace("jpeg", "jpg"),
                                 title=None, date=None, place=None, cutout_of=None, used_by=[], md5=digest,
                                 same_file_as=[], original_folder_files=[], folder=folder, source_file=str(found))
        info = self.media[m]
        if title and not info["title"]:
            info["title"] = title
            if not self.own:  # shown under the picture; our export already has its captions in the text
                info["caption"] = title
        return m

    def use(self, m, owner, event=None, primary=False):
        entry = dict(id=owner, event=event, position=None, primary=primary)
        if entry not in self.media[m]["used_by"]:
            self.media[m]["used_by"].append(entry)

    # sources

    def source_page(self, xref):
        """The page of a source record, made once."""
        if xref in self.source_pages:
            return self.source_pages[xref]
        record = self.by_xref[xref]
        notes, files = [], []
        for obje in record.all("OBJE"):
            m = self.add_media(obje, notes)
            if m:
                files.append(m)
        title, text, url, ref = record.get("TITL"), record.get("TEXT"), "", record.get("REFN")
        if self.own and text:  # our own export: the first line of the text is the title of the page
            title, _, text = text.partition("\n")
            url = record.get("PUBL")
        else:
            facts = [f"{label}: {record.get(tag)}" for tag, label in
                     (("AUTH", "Автор"), ("PUBL", "Видання"), ("ABBR", "Коротко"), ("REPO", "Зберігається"))
                     if record.get(tag) and not pointer(record.get(tag))]
            notes += [self.as_note(c) for c in record.children
                      if c.tag not in BOOKKEEPING | {"TITL", "TEXT", "AUTH", "PUBL", "ABBR", "OBJE", "NOTE"}
                      and not (c.tag == "REPO" and not pointer(c.value))]
            notes += [self.note_text(n) for n in record.all("NOTE")]
            link = re.search(r"https?://\S+", record.get("PUBL"))
            url = link[0] if link else ""
            text = "\n\n".join(x for x in ["\n".join(facts), text, *notes] if x)
            notes = []
        label = record.get("TITL").strip()  # how the pages name the source, when not by its title
        page = dict(xref=xref, label=label, title=title.strip() or f"Source {self.number(xref)}", text="\n\n".join(
            x for x in [text.strip(), *notes] if x), url=url, files=files,
            cr_id=ref if is_uuid(ref) else str(uuid.uuid5(uuid.NAMESPACE_URL, f"{title}\n{xref}")))
        self.source_pages[xref] = page
        return page

    def citation(self, node, media):
        """A SOUR under a person or an event: the text to keep, or None when the files already show it."""
        ref = pointer(node.value)
        if not ref or ref not in self.by_xref:
            return f"Джерело: {node.value}" + "".join("\n" + self.as_note(c, "  ") for c in node.children)
        page = self.source_page(ref)
        extra = [self.as_note(c, "  ") for c in node.children if not (c.tag == "QUAY" or c.tag in BOOKKEEPING)]
        if page["files"] and set(page["files"]) <= set(media) and not extra:
            return None
        return "\n".join([f"Джерело: {{source:{ref}}}", *extra])

    # events

    def event(self, node, owner, notes_of_owner):
        tag = RENAMED.get(node.tag, node.tag)
        e = OrderedDict(type=tag if tag in EVENTS else "EVEN")
        label = node.get("TYPE")
        if tag not in EVENTS:
            label = label or OTHER_EVENTS.get(node.tag, node.tag)
            if node.value and node.value != "Y":
                e["value"] = node.value
        elif node.value:
            e["value"] = node.value
        if label:
            e["label"] = label
        notes, links, media, citations, address = [], [], [], [], []
        for c in node.children:
            if c.tag == "DATE":
                e["date"] = gedcom_date(c.value)
            elif c.tag == "PLAC":
                e["place"] = c.value.strip()
                for sub in c.children:
                    self.keep(sub, notes)
            elif c.tag == "AGE":
                e["age"] = c.value
            elif c.tag == "CAUS":
                e["cause"] = c.value
            elif c.tag == "TYPE":
                pass
            elif c.tag == "ADDR":
                address += [x for x in [c.value] + [s.value for s in c.children] if x]
            elif c.tag in ("EMAIL", "_EMAIL"):
                e["email"] = c.value
            elif c.tag == "NOTE":
                notes.append(self.note_text(c))
            elif c.tag == "OBJE":
                m = self.add_media(c, notes)
                if m and m not in media:
                    media.append(m)
                    self.use(m, owner, e["type"])
            elif c.tag == "SOUR":
                citations.append(c)
            else:
                self.keep(c, notes)
        if self.own:
            notes = self.own_event_notes(e, notes, links)
        notes += [t for t in (self.citation(c, media) for c in citations) if t]
        for key, value in (("address", address), ("notes", notes), ("links", links), ("media", media)):
            if value:
                e[key] = value
        return e

    def own_event_notes(self, e, notes, links):
        """Our export writes the status and the evidence of a fact into its note: put them back."""
        out = []
        for note in notes:
            paragraphs = []
            for p in note.split("\n\n"):
                if p.startswith("Статус: "):
                    word = next((code for code, text in STATUS.items() if p[8:].startswith(text)), None)
                    if word:
                        why = p[8 + len(STATUS[word]):].removeprefix(". ").strip()
                        e["status"] = [word, why]
                        continue
                if p.startswith("Докази: "):
                    links += re.findall(r"https?://[^\s·)]+", p)
                    continue
                paragraphs.append(p)
            if paragraphs:
                out.append("\n\n".join(paragraphs))
        return out

    # people and families

    def person(self, record):
        i = self.number(record.xref)
        p = OrderedDict(id=i, name="", names={}, sex="U", parents_family=[], families=[], site_url=None,
                        events=[], notes=[], media=[], citations=[], links=[])
        notes, citations = p["notes"], []
        for n, name in enumerate(record.all("NAME")):
            m = re.fullmatch(r"([^/]*)(?:/([^/]*)/?(.*))?", name.value)
            given = " ".join(x for x in ((m[1] or "").strip(), (m[3] or "").strip()) if x) if m else name.value
            parts = dict(GIVN=name.get("GIVN") or given, SURN=name.get("SURN") or (m and m[2] or "").strip(),
                         NICK=name.get("NICK"), _MARNM=name.get("_MARNM"))
            full = f"{parts['GIVN']} {parts['SURN']}".strip()
            if n:
                kind = name.get("TYPE")
                notes.append(f"Інше імʼя{f' ({kind})' if kind else ''}: {full}")
                if kind == "married" and parts["SURN"]:
                    p["names"].setdefault("_MARNM", parts["SURN"])
                continue
            p["name"], p["names"] = full, {k: v for k, v in parts.items() if v}
            for c in name.children:
                if c.tag == "NOTE":
                    notes.append(self.note_text(c))
                elif c.tag not in ("GIVN", "SURN", "NICK", "_MARNM", "SOUR"):
                    self.keep(c, notes)
                elif c.tag == "SOUR":
                    citations.append(c)
        families = []
        for c in record.children:
            if c.tag in ("NAME", "FAMS"):
                continue
            if c.tag == "SEX":
                p["sex"] = c.value.strip().upper()[:1] or "U"
            elif c.tag == "FAMC":
                families.append((pointer(c.value), c.get("PEDI").lower()))
                for sub in c.children:
                    if sub.tag != "PEDI":
                        self.keep(sub, notes)
            elif c.tag in ("NICK", "_MARNM"):
                p["names"].setdefault(c.tag, c.value)
            elif c.tag == "NOTE":
                notes.append(self.note_text(c))
            elif c.tag == "OBJE":
                primary = any(x.tag == "_PRIM" and x.value == "Y" for x in c.children)
                m = self.add_media(c, notes)
                if m and m not in p["media"]:
                    p["media"].append(m)
                    self.use(m, i, None, primary)
            elif c.tag == "SOUR":
                citations.append(c)
            elif c.tag in ("_URL", "WWW"):
                if re.match(r"https://www\.myheritage\.[^/]+/profile-", c.value):
                    p["site_url"] = c.value
                else:
                    notes.append(c.value)
                    p["links"].append(c.value)
            elif c.tag in RENAMED or c.tag in EVENTS or c.tag in OTHER_EVENTS or c.get("DATE") or c.get("PLAC"):
                p["events"].append(self.event(c, i, notes))
            else:
                if c.tag == "REFN" and is_uuid(c.value):
                    p["cr_id"] = c.value  # the page keeps its identity
                self.keep(c, notes)
        event_media = [m for e in p["events"] for m in e.get("media", [])]
        for m in event_media:
            if m not in p["media"]:
                p["media"].append(m)
        notes += [t for t in (self.citation(c, event_media) for c in citations) if t]
        if self.own:
            self.own_person_notes(i, p)
        return p, families

    def own_person_notes(self, i, p):
        notes = []
        for note in p["notes"]:
            head, _, rest = note.partition("\n")
            if head == "Відкриті питання":
                self.fix["questions"][i] = [x.removeprefix("- ") for x in rest.split("\n") if x.strip()]
            else:
                notes.append(rest.strip() if head == "Історія" else note)
        p["notes"] = notes

    def convert(self):
        numbers = {}
        wanted = {}
        for r in self.records:
            if r.tag == "INDI" and r.xref:
                p, wanted[r.xref] = self.person(r)
                numbers[r.xref] = p["id"]
                self.people[p["id"]] = p
        for r in self.records:
            if r.tag != "FAM" or not r.xref:
                continue
            f = self.number(r.xref)
            fam = OrderedDict(id=f, husband=[], wife=[], children=[], events=[], notes=[], media=[],
                              citations=[], links=[])
            citations = []
            for c in r.children:
                if c.tag in ("HUSB", "WIFE", "CHIL"):
                    who = numbers.get(pointer(c.value))
                    role = {"HUSB": "husband", "WIFE": "wife", "CHIL": "children"}[c.tag]
                    if who and who not in fam[role]:
                        fam[role].append(who)
                elif c.tag == "NOTE":
                    fam["notes"].append(self.note_text(c))
                elif c.tag == "OBJE":
                    m = self.add_media(c, fam["notes"])
                    if m:
                        fam["media"].append(m)
                        self.use(m, f)
                elif c.tag == "SOUR":
                    citations.append(c)
                elif c.tag in EVENTS or c.tag in OTHER_EVENTS or c.get("DATE") or c.get("PLAC"):
                    fam["events"].append(self.event(c, f, fam["notes"]))
                else:
                    self.keep(c, fam["notes"])
            fam["notes"] += [t for t in (self.citation(c, fam["media"]) for c in citations) if t]
            for i in fam["husband"] + fam["wife"]:
                self.people[i]["families"].append(f)
                # pages are about people: what is written about the couple goes to both
                self.people[i]["notes"] += [n for n in fam["notes"] if n not in self.people[i]["notes"]]
                self.people[i]["media"] += [m for m in fam["media"] if m not in self.people[i]["media"]]
            self.families[f] = fam
        for xref, families in wanted.items():
            self.parents(numbers[xref], families, numbers)
        for r in self.records:
            if r.tag == "SOUR" and r.xref:
                self.source_page(r.xref)
            elif r.tag == "OBJE" and r.xref:
                self.add_media(r, [])

    def parents(self, i, wanted, numbers):
        """One father and one mother in the tree; other families of a child are kept beside it."""
        child_of = [f for f, fam in self.families.items() if i in fam["children"]]
        pedigree = {self.number(x): kind for x, kind in wanted if x}
        order = [self.number(x) for x, _ in wanted if x and self.number(x) in child_of]
        child_of.sort(key=lambda f: (pedigree.get(f) not in (None, "", "birth"),
                                     order.index(f) if f in order else len(order)))
        if not child_of:
            return
        self.people[i]["parents_family"] = [child_of[0]]
        for f in child_of[1:]:
            fam = self.families[f]
            fam["children"].remove(i)
            others = fam["husband"] + fam["wife"]
            kind = pedigree.get(f)
            if kind in ("adopted", "foster", "sealing"):
                names = " і ".join(self.people[x]["name"] for x in others)
                word = {"adopted": "Усиновлення", "foster": "Прийомна сімʼя", "sealing": "Sealing"}[kind]
                self.people[i]["notes"].append(f"{word}: {names}")
            elif others:
                self.fix["possible_parents"].setdefault(i, []).extend(others)

    def root(self, wanted):
        if not self.people:
            raise SystemExit(f"{self.path} has no people")
        if not wanted:
            return next(iter(self.people.values()))
        same = lambda s: re.sub(r"\W+", " ", s).strip().casefold()
        found = [p for i, p in self.people.items() if i == self.number(wanted.strip("@"))] or \
                [p for p in self.people.values() if same(p["name"]) == same(wanted)]
        if len(found) != 1:
            raise SystemExit(f"--root {wanted}: {len(found)} people match" + "".join(f"\n  {p['id']} {p['name']}" for p in found))
        return found[0]

    # writing

    def write(self, root, genitive=None):
        def save(rel, data):
            f = self.out / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=1) + "\n"
            f.write_text(text, encoding="utf-8")

        # titles of the source pages first: people link to them
        taken = set()
        for page in self.source_pages.values():
            base = title = safe(page["title"])[:100].strip() or "Source"
            n = 2
            while title.casefold() in taken:
                title, n = f"{base} ({n})", n + 1
            taken.add(title.casefold())
            page["page"] = title
            for m in page["files"]:
                self.media[m].update(page_cr_id=page["cr_id"], hand_page=True, folder="Scans")
                self.media[m]["title_ua"] = page["label"] or page["page"]

        link = lambda m: f"[[{self.source_pages[m[1]]['page']}]]"
        for owner in [*self.people.values(), *self.families.values()]:
            for x in [owner, *owner["events"]]:
                if x.get("notes"):
                    x["notes"] = [re.sub(r"\{source:([^}]*)\}", link, n) for n in x["notes"]]

        names = {}
        for m, info in self.media.items():
            source = Path(info.pop("source_file"))
            info["folder"] = info["folder"] or ("Scans" if any(u["event"] for u in info["used_by"]) else None)
            # build.py puts a picture where it belongs; one that nothing uses has to be placed here
            folder = info["folder"] or ("Photos" if info["form"] not in ("pdf",) else "Scans")
            names[m] = Path(info["file"]).name
            dst = self.out / folder / names[m]
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dst)
            info["folder"] = folder

        for page in self.source_pages.values():
            front = yaml(OrderedDict(
                cr_type="source", cr_id=page["cr_id"], title=page["page"],
                media=[f"[[{names[m]}]]" for m in page["files"]], source_repository_url=page["url"],
                transcribed="no", verified="no", tags=["source"]))
            body = [f"# {page['page']}"] + ([page["text"]] if page["text"] else [])
            if page["files"]:
                body += ["## Scan", *[f"![[{names[m]}]]" for m in page["files"]]]
            save(f"Sources/{page['page']}.md", front + "\n\n".join(body) + "\n")

        save("data/myheritage/people.json", self.people)
        save("data/myheritage/families.json", self.families)
        save("data/myheritage/media.json", self.media)
        save("data/myheritage/sources.json", {})
        save("data/corrections/facts.json", dict(facts=[], names={}, status=[], parents={},
             possible_parents=self.fix["possible_parents"], questions=self.fix["questions"], occupations={}, memories=[]))
        save("data/corrections/people.json", dict(people={}, families={}, merged_people={}, removed_people={}))
        save("data/corrections/media.json", dict(media={}, media_moves=[], duplicates={}, second_copies={},
             source_pages={}, source_titles={}))
        save("data/corrections/transcriptions.json", dict(transcriptions={}))
        save("data/places.json", dict(places=[], not_places=[]))
        save("data/views.json", dict(people="all", branches=[]))
        save("data/coverage.json", dict(read=[]))
        given = root["names"].get("GIVN") or root["name"]
        save("chyi-ty.json", dict(root=dict(id=root["id"], name=given, name_genitive=genitive or given)))
        for name in ("Questions for Relatives", "Search Log", "Branch Status"):
            save(f"{name}.md", f"# {name}\n")
        # rules for AI, Obsidian settings and plugin, historical events
        for f in (TOOLS / "template").rglob("*"):
            rel = f.relative_to(TOOLS / "template").as_posix()
            if f.is_file() and "__pycache__" not in f.parts:
                dst = self.out / (".gitignore" if rel == "gitignore" else rel)
                if not dst.exists():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(f, dst)
        if subprocess.run(["git", "-C", str(self.out), "rev-parse"], capture_output=True).returncode:
            subprocess.run(["git", "init", "-q", str(self.out)], check=True)


def is_uuid(s):
    return bool(re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", s))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("gedcom", type=Path)
    ap.add_argument("folder", type=Path, help="a new or empty folder for the tree")
    ap.add_argument("--root", help="record number or name of the person the tree is for")
    ap.add_argument("--root-genitive", help="their given name in the genitive, for Ukrainian text (\"шлях до …\")")
    ap.add_argument("--media", type=Path, help="folder with the pictures")
    args = ap.parse_args()
    for existing in ("data", "People", "Sources", "chyi-ty.json"):
        if (args.folder / existing).exists():
            raise SystemExit(f"{args.folder / existing} exists: the import only starts a new tree.")
    imp = Import(args.gedcom, args.folder, args.media)
    imp.convert()
    root = imp.root(args.root)
    imp.write(root, args.root_genitive)
    print(f"people {len(imp.people)}, families {len(imp.families)}, sources {len(imp.source_pages)}, files {len(imp.media)}")
    print(f"the tree is for {root['name']} ({root['id']}); to change, edit chyi-ty.json")
    if imp.kept_as_notes:
        print("kept as notes, no place of their own: " + ", ".join(f"{t} {n}" for t, n in imp.kept_as_notes.most_common()))
    if imp.broken:
        print(f"{imp.broken} lines are not GEDCOM, joined to the line before them")
    if imp.links:
        print(f"{len(imp.links)} pictures are web links, they stay links")
    if imp.missing:
        print(f"{len(imp.missing)} pictures not found (see --media), for example {imp.missing[0]}")
    print(f"Now run: cd {args.folder} && chyi-ty build")


if __name__ == "__main__":
    main()
