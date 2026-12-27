"""What was learned on top of the export: data/corrections/*.json read as one, open questions in
data/questions.json, verdicts on sources in data/verdicts/*.json."""
import json, re
from pathlib import Path

FOLDER = "data/corrections"


def merge(files):
    """files: {name: text}. A section may be split between files, for example facts by family line:
    lists are joined, objects must not repeat a key."""
    out, where = {}, {}
    for name, text in sorted(files.items()):
        for key, value in json.loads(text).items():
            if key.startswith("_"):
                continue
            if key not in out:
                out[key] = value
                where[key] = name
            elif isinstance(value, list) and isinstance(out[key], list):
                out[key] += value
            elif isinstance(value, dict) and isinstance(out[key], dict) and not out[key].keys() & value.keys():
                out[key].update(value)
            else:
                raise ValueError(f"{key} of {where[key]} and {name} repeat each other")
    return out


def load_corrections(root):
    out = merge({f.name: f.read_text(encoding="utf-8") for f in (Path(root) / FOLDER).glob("*.json")})
    if "questions" in out:  # not in merge(): older versions of a tree are read with it too
        raise ValueError("questions are kept in data/questions.json, move them there")
    return out


# ---------- open questions and the facts that answer them ----------

# data/questions.json holds one list. One entry is one matter and has any of these texts:
#   "about": "I133", "open": "..."                  the person's page and Open Questions
#   "ask": {"who": "...", "text": "..."}            Questions for Relatives
#   "gap": {"line": "...", "text": "..."}           the last column of Branch Status
# "closes" names the facts that would answer it, as "<id> <fact>": the number of a person or family, then
# "name", "parents" or an event (BIRT, DEAT, MARR, BURI or the name of another event of theirs).
# "lines" are the rows of Branch Status: {"group", "line", "proven", "assumed"}.
COMMON_EVENTS = ("BIRT", "DEAT", "MARR", "BURI")
VERDICTS = ("ruled out", "unclear")


def load_questions(root):
    f = Path(root) / "data/questions.json"
    data = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    return {"lines": [], "questions": []} | data


def load_verdicts(root):
    """{name of the line: {"log": page of its search log, "verdicts": [...]}}"""
    return {f.stem: json.loads(f.read_text(encoding="utf-8"))
            for f in sorted((Path(root) / "data/verdicts").glob("*.json"))}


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


def question_errors(fix, data, people, families):
    """data: data/questions.json."""
    out, lines = [], {x["line"] for x in data["lines"]}
    for n, q in enumerate(data["questions"], 1):
        where = f"questions.json, question {n}"
        if not ("ask" in q or "gap" in q or "open" in q):
            out.append(f"{where}: no text")
        if "open" in q and q.get("about") not in people:
            out.append(f"{where}: an open question needs \"about\", a person of the tree")
        if "gap" in q and q["gap"]["line"] not in lines:
            out.append(f"{where}: there is no line {q['gap']['line']!r}")
        for ref in q.get("closes", []):
            try:
                if proven(ref, fix, people, families):
                    out.append(f"{where}: {ref} is proven, close the question or ask what is still unknown")
            except ValueError as e:
                out.append(f"{where}: {e}")
    return out


def verdict_errors(verdicts, people):
    out, seen = [], {}
    for name, line in verdicts.items():
        for n, v in enumerate(line["verdicts"], 1):
            where = f"verdicts/{name}.json, verdict {n}"
            missing = [k for k in ("verdict", "source", "for", "why", "date") if not v.get(k)]
            if missing:
                out.append(f"{where}: no {', '.join(missing)}")
                continue
            if v["verdict"] not in VERDICTS:
                out.append(f"{where}: verdict is one of {', '.join(VERDICTS)}")
            if not re.fullmatch(r"\d{4}-\d\d-\d\d", v["date"]):
                out.append(f"{where}: date is YYYY-MM-DD")
            people_of = v["for"] if isinstance(v["for"], list) else []
            out += [f"{where}: there is no person {i}" for i in people_of if i not in people]
            for i in people_of:
                if seen.setdefault((v["source"], i), v["verdict"]) != v["verdict"]:
                    out.append(f"{where}: the same source is both ruled out and unclear for {i}")
    return out
