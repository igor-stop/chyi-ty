#!/usr/bin/env python3
"""The next free number of a person (N), a family (FN) and a scan or other media (N0000).

    chyi-ty next-id

Looks at the files here and at every branch on origin, so numbers taken by open pull requests are counted.
"""
import json, re, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_changes import MEDIA_DIRS, ROOT, corrections, git, tree
from corrections import load_corrections

SHAPES = {"people": r"N([1-9]\d*)", "families": r"FN([1-9]\d*)", "media": r"N(\d{4})"}


def numbers(fix, files):
    """{kind: numbers taken} in one version: its corrections and the names of its scans."""
    found = {kind: list(fix.get(kind, {})) for kind in SHAPES}
    found["media"] += [Path(f).stem for f in files]
    return {kind: {int(m[1]) for x in found[kind] if (m := re.fullmatch(shape, x))} for kind, shape in SHAPES.items()}


def free(versions):
    taken = {kind: max((n for v in versions for n in v[kind]), default=0) + 1 for kind in SHAPES}
    return {"people": f"N{taken['people']}", "families": f"FN{taken['families']}", "media": f"N{taken['media']:04d}"}


def main():
    try:
        if b"origin" in git("remote").split():
            git("fetch", "--quiet", "--prune", "origin")
    except subprocess.CalledProcessError as e:
        print(f"WARNING: cannot fetch, branches pushed since the last fetch are not counted: {e.stderr.decode().strip()}")
    here = [f for d in MEDIA_DIRS for f in (ROOT / d).glob("**/*")]
    versions = [numbers(load_corrections(ROOT), here)]
    refs = git("for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes/origin").decode().split()
    for ref in refs:
        try:
            versions.append(numbers(corrections(ref), tree(ref, *MEDIA_DIRS)))
        except (subprocess.CalledProcessError, json.JSONDecodeError):
            print(f"WARNING: {ref} is not counted, its corrections cannot be read")
    n = free(versions)
    print(f"person: {n['people']}\nfamily: {n['families']}\nscan or media: {n['media']}")


if __name__ == "__main__":
    main()
