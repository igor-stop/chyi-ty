"""Timelines (Chronos plugin), geography (place pages and the Maps plugin) and branch pages.

Everything here is made from the tree, data/history.json and data/places.json. Used by build.py.
"""
import json, re
from collections import OrderedDict
from datetime import date, timedelta

# sections of a person page made here; the GEDCOM export skips them, they repeat the facts
GENERATED = ("Таймлайн", "Географія")
MONTHS = dict(JAN=1, FEB=2, MAR=3, APR=4, MAY=5, JUN=6, JUL=7, AUG=8, SEP=9, OCT=10, NOV=11, DEC=12)
QUALIFIERS = {"ABT": ("бл.", "c."), "EST": ("бл.", "c."), "CAL": ("бл.", "c."),
              "BEF": ("до", "before"), "AFT": ("після", "after")}
# how long the historical background goes on when the date of death is unknown
UNKNOWN_SPAN = 70
# this many events starting within so many years do not fit one timeline: they get a row each below it
DENSE_COUNT, DENSE_YEARS = 8, 7
# event types that never go on a timeline or into the geography
SKIP = {"RELI"}
PLACE_WORDS = {"BIRT": "народження", "BAPM": "хрещення", "MARR": "шлюб", "DEAT": "смерть", "BURI": "поховання",
               "RESI": "проживання", "OCCU": "праця", "Military Service": "призов на службу",
               "Примусова праця (Ostarbeiter)": "примусова праця", "Полон": "полон", "Проживання": "проживання",
               "Military Award": "нагорода", "Military Discharge": "звільнення зі служби", "MARR_LABEL": "шлюб"}
ROW_COLORS = ["blue", "green", "cyan", "purple", "orange", "yellow", "pink", "red"]


def point(s):
    """(YYYY[-MM[-DD]], qualifier) of one GEDCOM date, or None."""
    m = re.fullmatch(r"(?:(ABT|EST|CAL|BEF|AFT|FROM|TO) )?(?:(\d{1,2}) )?(?:([A-Z]{3}) )?(\d{4})", (s or "").strip())
    if not m or (m[3] and m[3] not in MONTHS):
        return None
    iso = m[4] + (f"-{MONTHS[m[3]]:02}" if m[3] else "") + (f"-{int(m[2]):02}" if m[2] and m[3] else "")
    return iso, m[1]


def span(s):
    """(start, end or None, qualifier) of a GEDCOM date, or None."""
    m = re.fullmatch(r"(?:BET (.+) AND (.+)|FROM (.+) TO (.+))", s or "")
    if m:
        a, b = point(m[1] or m[3]), point(m[2] or m[4])
        return (a[0], b[0], None) if a and b else None
    one = point(s)
    return (one[0], None, one[1]) if one else None


def year_of(iso):
    return int(iso[:4])


class Views:
    def __init__(self, vault, data):
        self.v, self.t = vault, vault.t
        load = lambda name: json.loads((data / name).read_text(encoding="utf-8"))
        places = load("places.json")
        self.config = load("views.json")
        # words for the events a tree names itself, {"label of the event": "слово"}
        self.words = PLACE_WORDS | self.config.get("event_words", {})
        for b in self.config["branches"]:
            if b["root"] not in self.t.P:
                raise SystemExit(f"data/views.json: branch {b['title']!r} starts at {b['root']}, who is not in the tree. "
                                 "Choose another root or remove the branch.")
        self.coverage = load("coverage.json")["read"]
        self.match, self.ignored = {}, {self.key(x) for x in places["not_places"]}
        for p in places["places"]:
            for spelling in p["match"]:
                self.match[self.key(spelling)] = p
        who = self.config["people"]
        self.people = set(self.t.ids) if who == "all" else set(who) & set(self.t.ids)
        self.used = OrderedDict()  # places that need a page
        # for the map popups: {place name: ["page that shows the map|what happened there", ...]}
        self.shown = OrderedDict()

    @staticmethod
    def key(spelling):
        return spelling.strip(" .").casefold()

    def place(self, spelling):
        """The entry of places.json, a new unnamed one for an unknown spelling, or None for "not a place"."""
        if not spelling or self.key(spelling) in self.ignored:
            return None
        return self.match.get(self.key(spelling)) or {"name": spelling.strip(" .")}

    # ---------- what happened to a person ----------

    def events(self, i):
        """(owner, event, spouse) of everything that has a date or a place."""
        return [x for x in self.v.facts(i) if x[1]["type"] not in SKIP]

    def area(self, i):
        birth = next((e for e in self.t.P[i]["events"] if e["type"] == "BIRT" and e.get("place")), {})
        return (self.place(birth.get("place")) or {}).get("area")

    def given(self, i):
        return self.t.P[i]["names"].get("GIVN") or self.v.display(i)

    def own_items(self, i, lang="uk"):
        """Dated items of a life: (start, end, text, hover text), sorted."""
        t, out = self.t, OrderedDict()

        def add(date, text, hover=""):
            when = span(date)
            if not when:
                return
            start, end, q = when
            if q in QUALIFIERS:
                text += f" ({QUALIFIERS[q][lang != 'uk']})"
            out.setdefault((start, end, text), hover)

        for owner, e, other in self.events(i):
            name = self.v.event_name(e)
            if other and e["type"] == "MARR":
                name += f": {self.v.display(other)}"
            add(e.get("date"), name, (self.place(e.get("place")) or {}).get("name", ""))
        for f in t.P[i]["families"]:
            for c in t.F[f]["children"]:
                word = {"M": "син", "F": "донька"}.get(t.P[c]["sex"], "дитина")
                born = self.v.event(c, "BIRT")
                add(born.get("date"), f"{word.capitalize()}: {self.given(c)}",
                    (self.place(born.get("place")) or {}).get("name", ""))
        birth = point(self.v.event(i, "BIRT").get("date"))
        death = point(self.v.event(i, "DEAT").get("date"))
        relatives = [(p, "батько" if t.P[p]["sex"] == "M" else "мати") for p in t.parents(i)]
        relatives += [(s, "дружина" if t.P[s]["sex"] == "F" else "чоловік")
                      for f in t.P[i]["families"] for s in t.spouses(f) if s != i]
        for x, role in relatives:
            gone = point(self.v.event(x, "DEAT").get("date"))
            if gone and birth and year_of(birth[0]) <= year_of(gone[0]) and (not death or gone[0] <= death[0]):
                add(self.v.event(x, "DEAT").get("date"), f"Смерть ({role}): {self.given(x)}")
        return sorted(((s, e, text, hover) for (s, e, text), hover in out.items()), key=lambda x: x[0])

    # ---------- timeline ----------

    @staticmethod
    def history_line(first, last, areas):
        """Stands for the historical background: the chyi-ty-timeline plugin draws it from data/history.json."""
        return " ".join(["> HISTORY", str(first), str(last), *sorted(areas)])

    @staticmethod
    def dense(items):
        """The most crowded stretch of a life, or nothing if the timeline can show it."""
        best = []
        for first, _, _, _ in items:
            near = [x for x in items if 0 <= year_of(x[0]) - year_of(first) < DENSE_YEARS]
            if len(near) > len(best):
                best = near
        return best if len(best) >= DENSE_COUNT else []

    @staticmethod
    def rows(items):
        """A timeline with one row per kind of event and place, so nothing can cover anything."""
        def short(iso):
            return ".".join(reversed(iso.split("-")))

        def after(start):  # a single date still needs a bar, a point would draw a line across the rows
            if len(start) == 10:
                return str(date.fromisoformat(start) + timedelta(days=1))
            return start + ("-12-31" if len(start) == 4 else "-28")

        lines, names = [], set()
        for start, end, text, hover in items:
            name = f"{text}: {hover}" if hover and hover not in text else text
            name = name.replace("{", "(").replace("}", ")").replace("|", "/")
            names.add(name)
            label = short(start) + (f" – {short(end)}" if end else "")
            lines.append(f"- [{start}~{end or after(start)}] {{{name}}} {label}")
        first = year_of(items[0][0])
        last = max(year_of(e or s) for s, e, _, _ in items)
        head = [f"> DEFAULTVIEW {first}-01|{last + 3}-01", "> NOTODAY", f"> HEIGHT {70 + 41 * len(names)}"]
        return "```chronos\n" + "\n".join(head + lines) + "\n```"

    def timeline(self, i):
        items = self.own_items(i)
        birth, death = point(self.v.event(i, "BIRT").get("date")), point(self.v.event(i, "DEAT").get("date"))
        if not items:
            return ""
        first = year_of(birth[0]) if birth else year_of(items[0][0])
        last_known = max(year_of(e or s) for s, e, _, _ in items)
        last = year_of(death[0]) if death else min(max(first + UNKNOWN_SPAN, last_known), 2026)
        end = max(last, last_known)
        history = self.history_line(first, last, {self.area(i)} if self.area(i) else set())
        crowd = self.dense(items)
        if crowd:
            start = crowd[0][0]
            stop = max(e or s for s, e, _, _ in crowd)
            summary = (start, stop, "Докладно нижче", f"{year_of(start)}–{year_of(stop)}")
            items = sorted([x for x in items if x not in crowd] + [summary], key=lambda x: x[0])
        lines = [f"> DEFAULTVIEW {first - 3}|{end + max(8, (end - first) // 4)}", "> NOTODAY", "> HEIGHT 380", history]
        for start, end, text, hover in items:
            when = f"{start}~{end}" if end else start
            lines.append(f"- [{when}] {text.replace('|', '/')}" + (f" | {hover}" if hover else ""))
        out = ["## Таймлайн", "```life\n" + "\n".join(lines) + "\n```"]
        if crowd:
            out += [f"**Докладно, {year_of(crowd[0][0])}–{year_of(max(e or s for s, e, _, _ in crowd))}**", self.rows(crowd)]
        if not death:
            out.append(f"_Дата смерті невідома: історичний фон показано до {last} року, це не означає, що людина тоді жила._")
        return "\n\n".join(out)

    # ---------- geography ----------

    def places_of(self, i):
        """{name: (place, ["народження 1906", ...])} in the order of the facts."""
        out = OrderedDict()
        for _, e, _ in self.events(i):
            p = self.place(e.get("place"))
            if not p:
                continue
            label = e.get("label")
            word = self.words.get("MARR_LABEL" if label == "MARR" else label or e["type"]) or self.v.event_name(e).lower()
            when = span(e.get("date"))
            if when:
                q = f"{QUALIFIERS[when[2]][0]} " if when[2] in QUALIFIERS else ""
                word += f" {q}{when[0][:4]}" + (f"–{when[1][:4]}" if when[1] and when[1][:4] != when[0][:4] else "")
            words = out.setdefault(p["name"], (p, []))[1]
            if word not in words:
                words.append(word)
        return out

    def place_link(self, p):
        if "coordinates" not in p:
            return p["name"]
        self.used[p["name"]] = p
        lat, lon = p["coordinates"]
        url = f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=11/{lat}/{lon}"
        return f"[[{p['name']}]] ([OpenStreetMap]({url}))"

    def mark(self, page, places, who=""):
        """Remember what the map of this page says at each place."""
        for name, (p, words) in places.items():
            if "coordinates" in p:
                self.shown.setdefault(name, []).append(f"{page}|{who}{', '.join(words)}")

    @staticmethod
    def map_block(name):
        """Embedded base: the place pages this page links to, on a map (Maps plugin)."""
        here = 'this.file.name.replace(".md", "") + "|"'
        return "\n".join(["```base", "formulas:",
                          f"  events: 'note.map_events.filter(value.startsWith({here})).map(value.replace({here}, \"\"))'",
                          "properties:", "  note.name:", "    displayName: Місце", "  formula.events:", "    displayName: Події",
                          "filters:", "  and:", '    - file.inFolder("Places")', "    - this.file.hasLink(file)",
                          "views:", "  - type: map", f"    name: {name}", "    coordinates: note.location",
                          "    mapHeight: 350", "    order:", "      - note.name", "      - formula.events", "```"])

    def geography(self, i):
        places = self.places_of(i)
        if not places:
            return ""
        rows = [f"- {self.place_link(p)}: {', '.join(words)}" for p, words in places.values()]
        self.mark(self.v.title[i], places)
        out = ["## Географія", "\n".join(rows)]
        if any("coordinates" in p for p, _ in places.values()):
            out.append(self.map_block("Мапа"))
        return "\n\n".join(out)

    def place_page(self, p, cr_id, yaml):
        lat, lon = p["coordinates"]
        front = yaml(OrderedDict(cr_type="place", cr_id=cr_id(f"place:{p['name']}"), name=p["name"],
                                 place_category="real", coordinates_lat=lat, coordinates_long=lon,
                                 location=[lat, lon],
                                 map_events=self.shown.get(p["name"], []), tags=["place"]))
        source = f" Джерело координат: {p['source']}." if p.get("source") else ""
        source += f" {p['note']}" if p.get("note") else ""
        out = [f"# {p['name']}", f"Центр населеного пункту, приблизно: {lat}, {lon}.{source}",
               "Написання в документах:\n" + "\n".join(f"- {x}" for x in p["match"])]
        if "records" in p:
            out += self.records(p["records"], [r for r in self.coverage if r["place"] == p["name"]])
        return front + "\n\n".join(out) + "\n"

    def records(self, r, read):
        """The books of a village: what exists, where it is kept, what is online and what was read (coverage.json)."""
        def table(rows, what):
            head = [f"| Роки | {what} | Справа | Онлайн |", "|---|---|---|---|"]
            return "\n".join(head + ["| " + " | ".join(row) + " |" for row in rows])
        out = ["## Книги та записи", f"Парафія: {r['parish']}"]
        if r.get("books"):
            out += ["### Метричні книги", table(r["books"], "Церква або зміст")]
        if r.get("older"):
            out += ["### Інші та давніші джерела", table(r["older"], "Зміст")]
        if r.get("missing"):
            out += ["### Чого бракує або не встановлено", "\n".join(f"- {x}" for x in r["missing"])]
        out += self.read_table(read)
        return out + ["### Звідки відомості", r["source"]]

    @staticmethod
    def read_table(read):
        """What was already read in the books, so that nobody opens the same frames twice."""
        out = ["### Що вже прочитано"]
        if read:
            rows = ["| Книга | Кадри | Що саме | Кого шукали | Результат | Прізвища з дерева | Дата |", "|---|---|---|---|---|---|---|"]
            for r in read:
                section = r["section"] + (f" ({r['quality']})" if r.get("quality") else "")
                if r["how"] == "index":
                    images = names = "за покажчиком"
                else:
                    images, names = r["images"], r["surnames"]
                    names = "не виписували" if names is None else ", ".join(names) or "немає"
                rows.append("| " + " | ".join([r["book"], images, section, r["looked_for"], r["result"], names, r["date"]]) + " |")
            out.append("\n".join(rows))
        leads = [f"- {r['book']}. {x}" for r in read for x in r.get("leads", [])]
        if leads:
            out += ["Зачіпки, яких ще не перевіряли:", "\n".join(leads)]
        return out + ["Подробиці та перегляди, яких немає в таблиці: [[Search Log]]."]

    # ---------- branch page (Ukrainian, like people pages) ----------

    def members(self, root):
        """[(generation from the root, id)]: the root, the ancestors and their siblings."""
        out, level, gen = OrderedDict(), [root], 0
        while level:
            for i in level:
                out.setdefault(i, gen)
                for s, _ in self.t.siblings(i):
                    if s in self.t.inside:
                        out.setdefault(s, gen)
            level = [p for i in level for p in self.t.parents(i)]
            gen += 1
        return sorted(((g, i) for i, g in out.items()),
                      key=lambda x: (x[0], x[1] not in self.t.anc, self.v.years(x[1]).lstrip("bcd. ") or "9999"))

    def branch_page(self, branch, yaml):
        v, t = self.v, self.t
        members = self.members(branch["root"])
        lives, undated, areas, years = [], [], set(), []
        for gen, i in members:
            birth, death = point(v.event(i, "BIRT").get("date")), point(v.event(i, "DEAT").get("date"))
            areas.add(self.area(i))
            years += [year_of(x[0]) for x in (birth, death) if x]
            row = f"#{ROW_COLORS[gen % len(ROW_COLORS)]}"
            # the link goes into the hover text: in the bar it would show with its brackets
            name, link = v.display(i), f" | [[{v.title[i]}]]"
            if birth and death:
                lives.append(f"- [{birth[0]}~{death[0]}] {row} {name}{link}")
            elif birth or death:  # one date only: a dot, not a life of invented length
                lives.append(f"* [{(birth or death)[0]}] {name}{link}")
            else:
                undated.append(v.link_ua(i))
        out = [yaml(OrderedDict(tags=["navigation", "branch"])) + f"# {branch['title']}",
               f"{v.link_ua(branch['root'])}, усі предки, а також брати й сестри кожного з них."]
        if years:
            first, last = min(years), max(years)
            history = self.history_line(first, last, areas - {None})
            out += ["## Роки життя та історія", "```life\n" + "\n".join(
                [f"> DEFAULTVIEW {first - 5}|{last + 5}", "> NOTODAY", "> HEIGHT 650", history, *lives]) + "\n```",
                "Смуга показує життя від народження до смерті, кожне покоління має свій колір. Крапка означає, що відома лише одна з двох дат."]
            if undated:
                out.append("Без дат: " + ", ".join(undated))
        cell = lambda s: s.replace("|", "\\|")
        rows = ["| Людина | Роки | Місця |", "|---|---|---|"]
        used = OrderedDict()
        for _, i in members:
            places = self.places_of(i)
            years = self.v.years_ua(i)
            self.mark(branch["file"], places, f"{self.v.display(i)}{f' ({years})' if years else ''}: ")
            for p, _ in places.values():
                used.setdefault(p["name"], p)
            name = f"[[{v.title[i]}|{v.display(i)}]]"
            rows.append(f"| {cell(name)} | {v.years_ua(i)} | {cell(', '.join(places))} |")
        out += ["## Люди", "\n".join(rows)]
        if used:
            out += ["## Місця", "\n".join(f"- {self.place_link(p)}" for p in used.values())]
            if any("coordinates" in p for p in used.values()):
                out.append(self.map_block("Мапа"))
        out.append("## Фото й документи")
        for _, i in members:
            own = OrderedDict.fromkeys(t.canon(m) for m in t.P[i]["media"] if not t.M[m]["cutout_of"])
            face = v.portrait(i)
            if face:
                own = OrderedDict.fromkeys([face, *own])
            photos = [m for m in own if t.M[m]["form"] in ("jpg", "png") and (m == face or not v.is_document(m)) and m not in v.sources]
            docs = [m for m in own if m in v.sources]
            if not photos and not docs:
                continue
            out.append(f"### {v.link_ua(i)}")
            if photos:
                out.append(" ".join(v.embed(m, 180) for m in photos))
            if docs:
                out.append("\n".join(f"- {v.source_link_ua(m)}" for m in docs))
                pictures = [v.embed(m, 180) for m in docs if t.M[m]["form"] in ("jpg", "png")]
                if pictures:
                    out.append(" ".join(pictures))
        return "\n\n".join(out) + "\n"
