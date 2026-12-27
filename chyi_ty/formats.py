"""The shape of what is written by hand in data/: a wrong one would stop the build with a bare error,
or be silently left out. The shapes are described for the assistant in the skills of the template."""

PERSON = ("given", "surname", "sex")  # the facts of a new person are written on the pages
FAMILY = ("husband", "wife", "children", "remove_children")
PLACE = ("name", "match", "area", "coordinates", "source", "note", "records")
RECORDS = ("parish", "source", "books", "older", "missing")


def fields(where, entry, known, required=()):
    if not isinstance(entry, dict):
        return [f"{where}: must be an object"]
    return ([f"{where}: {k} is missing" for k in required if entry.get(k) in (None, "")] +
            [f"{where}: unknown field {k}" for k in entry if k not in known])


def lists(where, entry, keys):
    return [f"{where}: {k} must be a list" for k in keys if k in entry and not isinstance(entry[k], list)]


def corrections_errors(fixes):
    """fixes: data/corrections as load_corrections gives it."""
    out = []
    for i, p in fixes.get("people", {}).items():
        out += fields(f"people {i}", p, PERSON, ("given", "sex"))
    for f, fam in fixes.get("families", {}).items():
        out += fields(f"families {f}", fam, FAMILY) or lists(f"families {f}", fam, FAMILY)
    for m, media in fixes.get("media", {}).items():
        if not isinstance(media, dict) or not media.get("file"):
            out.append(f"media {m}: file is missing")
    return [f"data/corrections: {e}" for e in out]


def places_errors(places):
    """places: the list in data/places.json."""
    out = []
    for n, p in enumerate(places, 1):
        where = p.get("name", f"place {n}") if isinstance(p, dict) else f"place {n}"
        out += fields(where, p, PLACE, ("name", "match"))
        if not isinstance(p, dict):
            continue
        out += lists(where, p, ("match",))
        if "records" not in p:
            continue
        where, r = f"{where}, records", p["records"]
        out += fields(where, r, RECORDS, ("parish", "source"))
        if not isinstance(r, dict):
            continue
        out += lists(where, r, ("books", "older", "missing"))
        for key in ("books", "older"):
            for row in r.get(key) if isinstance(r.get(key), list) else []:
                if not (isinstance(row, list) and len(row) == 4 and all(isinstance(x, str) for x in row)):
                    out.append(f"{where}: a row of {key} is not [years, content, case, online]")
    return [f"data/places.json: {e}" for e in out]
