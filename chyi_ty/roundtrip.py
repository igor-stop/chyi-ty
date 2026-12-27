#!/usr/bin/env python3
"""Compare two GEDCOM files made by gedcom.py: the second one from a tree imported out of the first.

    chyi-ty compare BEFORE.ged AFTER.ged

Everything in the first file has to be in the second: people, names, facts, families, sources, files, notes.
"""
import re, sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_gedcom import find, first, read, walk


def content(path):
    """{what: value} of a file, with record numbers replaced by the permanent ids of people."""
    records = read(path)
    by_xref = {r[3]: r for r in records if r[3]}
    ref = {r[3]: first(r, "REFN") for r in records if r[0] in ("INDI", "SOUR")}
    out, texts = Counter(), {}
    for r in records:
        kind = r[0]
        if kind == "FAM":
            members = tuple(sorted((c[0], ref[c[1].strip("@")]) for c in r[2] if c[0] in ("HUSB", "WIFE", "CHIL")))
            key = "FAM " + " ".join(f"{t}={x}" for t, x in members)
        elif kind in ("INDI", "SOUR"):
            key = f"{kind} {ref[r[3]]}"
        else:
            continue
        out[key] += 1
        for c in r[2]:
            if c[0] in ("NAME", "SEX", "TITL", "PUBL"):
                out[f"{key}: {c[0]} {c[1]} " + " ".join(f"{s[0]}={s[1]}" for s in c[2])] += 1
            elif find(c, "DATE") or find(c, "PLAC") or c[0] in ("BIRT", "DEAT", "EVEN", "OCCU", "RESI", "RELI"):
                facts = " ".join(f"{s[0]}={s[1]}" for s in c[2]
                                 if s[0] in ("TYPE", "DATE", "PLAC", "AGE", "CAUS", "ADDR", "EMAIL"))
                out[f"{key}: {c[0]} {c[1]} {facts}"] += 1
        for n in walk(r):
            if n[0] == "FILE":
                out[f"{key}: file {Path(n[1]).name}"] = 1
            elif n[0] == "SOUR" and n is not r and n[1].strip("@") in by_xref:
                out[f"{key}: cites {ref[n[1].strip('@')]}"] = 1
        # the line of evidence names sources by labels, which may differ; the sources are compared above
        text = "\n".join(n[1] for n in walk(r) if n[0] in ("NOTE", "TEXT"))
        text = re.sub(r"^Докази: .*$", lambda m: " ".join(re.findall(r"https?://\S+", m[0])), text, flags=re.M)
        texts[key] = Counter(re.findall(r"\w+", text))
    return out, texts


def differences(before, after):
    (a, a_text), (b, b_text) = content(before), content(after)
    out = [f"lost: {k}" for k in (a - b)]
    out += [f"added: {k}" for k in (b - a) if ": cites " not in k]  # a source may get named in one more place
    for key, text in a_text.items():
        if lost := text - b_text.get(key, Counter()):
            out.append(f"words lost: {key}: " + " ".join(list(lost)[:12]))
    return out


if __name__ == "__main__":
    found = differences(*sys.argv[1:3])
    print("\n".join(found[:60]))
    print(f"differences: {len(found)}")
    sys.exit(bool(found))
