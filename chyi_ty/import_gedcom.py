#!/usr/bin/env python3
"""Start a new family tree from a GEDCOM file of any genealogy program or site.

    chyi-ty import FILE.ged NEW_FOLDER [--root ID] [--media FOLDER] [--download]
    cd NEW_FOLDER && chyi-ty build

NEW_FOLDER gets data/ in the format the tools read, chyi-ty.json, the pictures the GEDCOM points to
and a page for every source record. Other people's trees (Smart Matching, FamilySearch Family Tree and the
like) are not evidence: they are listed in "Other Trees.md" instead of becoming sources. A folder that already holds a tree is never touched.

--root   whom the tree is for: a record number (I1) or a name as written in the file. Default: the first person.
--root-genitive  the root's given name in the genitive, for "Шлях до …" on the pages.
--media  where the pictures are, when they are not next to the GEDCOM. A picture given as a web link is
         found there by its MyHeritage number (_PHOTO_RIN), for example P500001.jpg.
--download  fetch the pictures given as web links. Without it they stay links. The links of MyHeritage
         expire, so do it soon after the export.

Nothing is dropped silently: what has no place of its own is kept as a note, and the report counts it.
"""
import argparse, hashlib, html, json, re, shutil, subprocess, sys, tempfile, uuid
import http.client, urllib.request
from collections import Counter, OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pages import MEDIA_DIRS, STATUS, safe, yaml
from update import sync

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
# names of events that MyHeritage writes in English
EVENT_NAMES = {
    "Military Service": "Військова служба", "Military Award": "Військова нагорода",
    "Military Discharge": "Звільнення з війська", "Funeral": "Похорон", "Comment": "Коментар",
    "MARR": "Шлюб", "MYHERITAGE:REL_OTHER": "Інший звʼязок",
}
TREE_TYPES = {"Smart Matching", "Discovery"}  # _TYPE of a MyHeritage source that is somebody else's tree
TREE_TITLES = ("FamilySearch Family Tree", "Geni World Family Tree")
BOILERPLATE = r"(Додано|Особа додана|Added via)[^\n<]{0,30}(Smart Match|Person Discovery)"
MAX_DOWNLOAD = 100 * 1024 * 1024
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


def plain_text(s):
    """A note written as HTML, as plain text. Some text is escaped twice: &amp;lt;br&amp;gt;."""
    seen = None
    while s != seen:  # only entities closed by ";", so that "&copy=1" in a link stays
        seen, s = s, re.sub(r"&(#\d+|#x[0-9a-fA-F]+|\w+);", lambda m: html.unescape(m[0]), s)
    if not re.search(r"</?(p|br|a|span|div|b|i|u|em|strong|font|ul|ol|li|h[1-6])\b[^<>]*>", s, re.I):
        return s.replace("\xa0", " ")
    def anchor(m):
        url, text = m[2], m[3].strip()
        return url if not text or text == url else f"{text} ({url})"
    s = re.sub(r"""<a\b[^<>]*?href=(["'])(.*?)\1[^<>]*>(.*?)</a>""", anchor, s, flags=re.I | re.S)
    s = re.sub(r"\s*<br\b[^<>]*>[ \t]*\n?", "\n", s, flags=re.I)
    s = re.sub(r"<li\b[^<>]*>", "\n- ", s, flags=re.I)
    s = re.sub(r"</?(p|div|ul|ol|h[1-6])\b[^<>]*>", "\n\n", s, flags=re.I)
    s = re.sub(r"</?(a|span|b|i|u|em|strong|font|li)\b[^<>]*>", "", s, flags=re.I).replace("\xa0", " ")
    s = re.sub(r"[ \t]*\n[ \t]*", "\n", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def clean_notes(node):
    if node.tag in ("NOTE", "TEXT"):
        node.value = plain_text(node.value)
    for c in node.children:
        clean_notes(c)


# ---------- pictures on the web ----------

def is_link(value):
    return bool(re.match(r"https?://", value))


def file_names(obje, url):
    """Names a picture given as a link may have as a file: the MyHeritage number and the format."""
    number = re.sub(r"^MH:", "", obje.get("_PHOTO_RIN").strip())
    if not re.fullmatch(r"[NP]\d+", number):
        number = "web-" + hashlib.md5(url.encode()).hexdigest()[:12]
    file = next(iter(obje.all("FILE")), None)
    form = (obje.get("FORM") or (file.get("FORM") if file else "")).lower()
    if form not in PICTURES:
        form = Path(url.split("?")[0]).suffix[1:].lower()
    forms = [form] if form in PICTURES else sorted(PICTURES)
    if form in ("jpg", "jpeg"):
        forms = ["jpg", "jpeg"]
    return [f"{number}.{f}" for f in forms]


def fetch(url, target):
    """Save one picture; False when the link does not give one (an expired link gives a page or an error)."""
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "chyi-ty"})
        with urllib.request.urlopen(request, timeout=60) as r:
            if r.headers.get_content_type() == "text/html":
                return False
            data = r.read(MAX_DOWNLOAD + 1)
    except (OSError, ValueError, http.client.HTTPException):
        return False
    if not data or len(data) > MAX_DOWNLOAD:
        return False
    target.write_bytes(data)
    return True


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
        self.downloaded, self.cutouts = {}, {}  # link → file, number of a cutout → number of the whole photo
        self.trees = OrderedDict()  # (title, author) of another tree → {person or family: what was taken}
        if not self.own:
            for r in self.records:
                clean_notes(r)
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

    def local_copy(self, obje, url):
        """The file of a linked picture, when the folders already have it under its MyHeritage number."""
        for name in file_names(obje, url):
            for candidate in (name, f"media/{name}"):
                if found := self.find_file(candidate):
                    return found
        return None

    def download(self, folder):
        """Fetch every linked picture that the folders do not have. Returns the number of links that failed."""
        wanted = {}

        def walk(node):
            if node.tag == "OBJE" and not pointer(node.value):
                file = next(iter(node.all("FILE")), None)
                url = file.value if file else node.value
                if is_link(url) and not self.local_copy(node, url):
                    wanted[url] = Path(folder) / file_names(node, url)[0]
            for c in node.children:
                walk(c)
        for r in self.records:
            walk(r)
        print(f"downloading {len(wanted)} pictures", flush=True)
        with ThreadPoolExecutor(8) as pool:
            for url, ok in zip(wanted, pool.map(fetch, wanted, wanted.values())):
                if ok:
                    self.downloaded[url] = wanted[url]
        return len(wanted) - len(self.downloaded)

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
        if is_link(value):
            found = self.local_copy(obje, value) or self.downloaded.get(value)
            if not found:
                self.links.append(value)
                notes.append(f"{title or 'Файл'}: {value}")
                return None
        else:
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
        if whole := re.sub(r"^MH:", "", obje.get("_PARENTRIN").strip()):
            self.cutouts[m] = whole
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

    def tree_of(self, xref):
        """(title, author) when a source record is somebody else's tree, not a document."""
        record = self.by_xref[xref]
        title = record.get("TITL").strip()
        if record.get("_TYPE") not in TREE_TYPES and title not in TREE_TITLES:
            return None
        return title or f"Source {self.number(xref)}", record.get("AUTH").strip()

    def citation(self, node, media, owner):
        """A SOUR under a person or an event: the text to keep, or None when nothing is to be written."""
        ref = pointer(node.value)
        if ref in self.by_xref and (tree := self.tree_of(ref)):
            found = self.trees.setdefault(tree, OrderedDict()).setdefault(owner, OrderedDict())
            data = next(iter(node.all("DATA")), None)
            text = "\n".join(x.value for x in data.all("TEXT")) if data else ""
            for part in [node.get("PAGE"), re.sub(BOILERPLATE, "", text), *[self.note_text(n) for n in node.all("NOTE")]]:
                if part.strip():
                    found[part.strip()] = None
            return None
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
            label = EVENT_NAMES.get(label, label) or OTHER_EVENTS.get(node.tag, node.tag)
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
        notes += [t for t in (self.citation(c, media, owner) for c in citations) if t]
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
        notes += [t for t in (self.citation(c, event_media, i) for c in citations) if t]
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
            fam["notes"] += [t for t in (self.citation(c, fam["media"], f) for c in citations) if t]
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
                if tree := self.tree_of(r.xref):
                    self.trees.setdefault(tree, OrderedDict())
                else:
                    self.source_page(r.xref)
            elif r.tag == "OBJE" and r.xref:
                self.add_media(r, [])
        for m, whole in self.cutouts.items():
            if whole != m and whole in self.media:
                self.media[m]["cutout_of"] = whole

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

    def other_trees(self):
        """The page about other people's trees: what they were matched with, so that it can be checked."""
        def name(owner):
            if owner in self.people:
                return self.people[owner]["name"] or owner
            fam = self.families[owner]
            return " і ".join(self.people[i]["name"] for i in fam["husband"] + fam["wife"]) or owner
        out = ["# Other Trees", "Чужі родинні дерева та автоматичні збіги з GEDCOM. Це не докази: "
               "лише підказки, де шукати документи."]
        for (title, author), matched in self.trees.items():
            out.append(f"## {title}" + (f" ({author})" if author else ""))
            lines = []
            for owner, parts in matched.items():
                lines.append(f"- {name(owner)} ({owner})")
                lines += ["  - " + " ".join(part.split()) for part in parts]
            if lines:
                out.append("\n".join(lines))
        return "\n\n".join(out) + "\n"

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
             possible_parents=self.fix["possible_parents"], occupations={}, memories=[]))
        save("data/questions.json", dict(lines=[], questions=[
            dict(about=i, open=text) for i, texts in self.fix["questions"].items() for text in texts]))
        save("data/corrections/people.json", dict(people={}, families={}, merged_people={}, removed_people={}))
        save("data/corrections/media.json", dict(media={}, media_moves=[], duplicates={}, second_copies={},
             source_pages={}, source_titles={}))
        save("data/corrections/transcriptions.json", dict(transcriptions={}))
        save("data/places.json", dict(places=[], not_places=[]))
        save("data/views.json", dict(people="all", branches=[]))
        save("data/coverage.json", dict(read=[]))
        given = root["names"].get("GIVN") or root["name"]
        save("chyi-ty.json", dict(root=dict(id=root["id"], name=given, name_genitive=genitive or given)))
        save("Search Log.md", "# Search Log\n")
        if self.trees:
            save("Other Trees.md", self.other_trees())
        # rules for AI, Obsidian settings and plugin, checks on GitHub, historical events
        sync(self.out)
        if subprocess.run(["git", "-C", str(self.out), "rev-parse"], capture_output=True).returncode:
            subprocess.run(["git", "init", "-q", str(self.out)], check=True)
            # the checks on GitHub run on main, whatever git calls the first branch on this computer
            subprocess.run(["git", "-C", str(self.out), "symbolic-ref", "HEAD", "refs/heads/main"], check=True)


def check_new(folder):
    for existing in ("data", "People", "Sources", "chyi-ty.json"):
        if (folder / existing).exists():
            raise SystemExit(f"{folder / existing} exists: this only starts a new tree.")


def is_uuid(s):
    return bool(re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", s))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("gedcom", type=Path)
    ap.add_argument("folder", type=Path, help="a new or empty folder for the tree")
    ap.add_argument("--root", help="record number or name of the person the tree is for")
    ap.add_argument("--root-genitive", help="their given name in the genitive, for Ukrainian text (\"шлях до …\")")
    ap.add_argument("--media", type=Path, help="folder with the pictures")
    ap.add_argument("--download", action="store_true", help="fetch the pictures given as web links")
    args = ap.parse_args()
    check_new(args.folder)
    imp = Import(args.gedcom, args.folder, args.media)
    with tempfile.TemporaryDirectory() as downloads:
        failed = 0
        if args.download:
            failed = imp.download(downloads)
        imp.convert()
        root = imp.root(args.root)
        imp.write(root, args.root_genitive)
    print(f"people {len(imp.people)}, families {len(imp.families)}, sources {len(imp.source_pages)}, files {len(imp.media)}")
    print(f"the tree is for {root['name']} ({root['id']}); to change, edit chyi-ty.json")
    if not args.root_genitive:
        print('pages say "Шлях до <name>": set name_genitive in chyi-ty.json to the genitive (or use --root-genitive)')
    if imp.trees:
        print(f"{len(imp.trees)} trees of other people are not sources, see Other Trees.md")
    if imp.kept_as_notes:
        print("kept as notes, no place of their own: " + ", ".join(f"{t} {n}" for t, n in imp.kept_as_notes.most_common()))
    if imp.broken:
        print(f"{imp.broken} lines are not GEDCOM, joined to the line before them")
    if imp.links:
        hint = f"{failed} downloads failed, the links may have expired" if args.download else \
               "see --download and --media"
        print(f"{len(imp.links)} pictures are web links, they stay links ({hint})")
    if imp.missing:
        print(f"{len(imp.missing)} pictures not found (see --media), for example {imp.missing[0]}")
    print(f"Now run: cd {args.folder} && chyi-ty build")


if __name__ == "__main__":
    main()
