"""The corrections on top of the export: data/corrections/*.json, one file per kind of change, read as one."""
import json, re
from pathlib import Path

FOLDER = "data/corrections"


def merge(files):
    """files: {name: text}. A section lives in one file only."""
    out, where = {}, {}
    for name, text in sorted(files.items()):
        for key, value in json.loads(text).items():
            if key in out:
                raise ValueError(f"{key} is in both {where[key]} and {name}")
            out[key], where[key] = value, name
    return out


def load_corrections(root):
    return merge({f.name: f.read_text(encoding="utf-8") for f in (Path(root) / FOLDER).glob("*.json")})


# ---------- open questions and the facts that answer them ----------

# A question names the facts that would answer it, as "<id> <fact>": the number of a person or family, then
# "name", "parents" or an event (BIRT, DEAT, MARR, BURI or the name of another event of theirs).
# In data/corrections/facts.json: {"text": "...", "closes": ["I133 BIRT"]} instead of a plain string.
# On a page written by hand: %%closes: I133 BIRT, I134 BIRT%% (Obsidian does not show it).
MARKER = re.compile(r"%%closes:([^%]*)%%")
COMMON_EVENTS = ("BIRT", "DEAT", "MARR", "BURI")


def question_text(q):
    return q["text"] if isinstance(q, dict) else q


def proven(ref, fix, people, families):
    """Whether the fact is proven by now. ValueError when ref names nothing."""
    owner, _, fact = ref.strip().partition(" ")
    record = people.get(owner) or families.get(owner)
    if record is None:
        raise ValueError(f"{ref!r}: there is no person or family {owner}")
    status = {s["event"] for s in fix["status"] if s["id"] == owner and s["status"] == "proven"}
    if fact == "name":
        return fix["names"].get(owner, {}).get("status") == "proven"
    if fact == "parents" and owner in people:
        # a proven birth record names the parents, unless they are still marked as assumed
        return bool("BIRT" in status and record["parents_family"]
                    and owner not in fix["parents"] and owner not in fix.get("possible_parents", {}))
    events = [e for e in record["events"] if fact in (e["type"], e.get("label"))]
    if not events and fact not in COMMON_EVENTS:
        raise ValueError(f"{ref!r}: {owner} has no fact {fact!r}")
    return bool(status & ({fact} | {e["type"] for e in events} | {e.get("label") for e in events}))


def question_errors(fix, pages, people, families):
    """pages: {name: text} of the pages written by hand."""
    linked = [(f"questions of {i}", ref) for i, qs in fix["questions"].items()
              for q in qs if isinstance(q, dict) for ref in q["closes"]]
    linked += [(f"{name}:{n}", ref) for name, text in pages.items()
               for n, line in enumerate(text.splitlines(), 1)
               for refs in MARKER.findall(line) for ref in refs.split(",")]
    out = []
    for where, ref in linked:
        try:
            if proven(ref, fix, people, families):
                out.append(f"{where}: {ref.strip()} is proven, close the question or ask what is still unknown")
        except ValueError as e:
            out.append(f"{where}: {e}")
    return out
