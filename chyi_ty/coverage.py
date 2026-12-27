"""Rules for the rows of data/coverage.json: what was read in the books of each village."""
import re

REQUIRED = ("place", "book", "how", "section", "looked_for", "result", "date")
OPTIONAL = ("images", "surnames", "quality", "leads")


def coverage_errors(rows, villages):
    """Problems of the rows. villages: names of the places that have a records section."""
    out = []
    for n, r in enumerate(rows, 1):
        where = f"row {n} ({r.get('place')}, {r.get('book')})"
        out += [f"{where}: {k} is missing" for k in REQUIRED if not r.get(k)]
        out += [f"{where}: unknown field {k}" for k in r if k not in REQUIRED + OPTIONAL]
        if r.get("place") and r["place"] not in villages:
            out.append(f"{where}: the place has no records in places.json")
        if r.get("date") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", r["date"]):
            out.append(f"{where}: the date is not YYYY-MM-DD")
        if r.get("how") == "images":
            if not r.get("images"):
                out.append(f"{where}: images is missing")
            if "surnames" not in r:
                out.append(f"{where}: surnames is missing; use [] for none seen, null when nobody looked")
            elif not isinstance(r["surnames"], (list, type(None))):
                out.append(f"{where}: surnames is not a list")
        elif r.get("how") == "index":
            out += [f"{where}: {k} is only for how=images" for k in ("images", "surnames") if k in r]
        elif r.get("how"):
            out.append(f"{where}: how is neither images nor index")
    return out
