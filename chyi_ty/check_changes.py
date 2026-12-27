#!/usr/bin/env python3
"""Check what a change does to the previous version:

    chyi-ty check-changes origin/main

- no scan, photo or portrait is deleted, renamed or altered (removed duplicates must be listed in the corrections);
- new files are real pictures, not empty or broken;
- no relationship disappears unless the pull request has the label "relations-removed";
- new numbers of people, families and scans are not used by another open pull request.

Compares the commit HEAD with the given one. The last check and the label need GITHUB_REPOSITORY and GH_TOKEN;
CI sets them, without them these two are skipped.
"""
import json, os, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from corrections import FOLDER, merge
from pages import MEDIA_DIRS, MIRROR, ids, properties
from vault import ROOT

LABEL = "relations-removed"
MAGIC = {".jpg": (0, b"\xff\xd8\xff"), ".jpeg": (0, b"\xff\xd8\xff"), ".png": (0, b"\x89PNG"),
         ".pdf": (0, b"%PDF"), ".m4a": (4, b"ftyp"),
         ".ogg": (0, b"OggS")}


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, check=True).stdout


def api(path):
    out = subprocess.run(["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}"],
                         capture_output=True, check=True).stdout
    return json.loads(out)


def tree(commit, *paths):
    """{path: blob id}, without downloading the files."""
    out = git("ls-tree", "-rz", commit, "--", *paths).decode("utf-8")
    return {path: meta.split()[2] for meta, path in (x.split("\t", 1) for x in out.split("\0") if x)}


def read(blobs):
    """The text of many files in one git call."""
    out = subprocess.run(["git", "-C", str(ROOT), "cat-file", "--batch"], input="\n".join(blobs).encode(),
                         capture_output=True, check=True).stdout
    at = 0
    for _ in blobs:
        end = out.index(b"\n", at)
        size = int(out[at:end].split()[2])
        yield out[end + 1:end + 1 + size].decode("utf-8")
        at = end + size + 2


def corrections(commit):
    blobs = tree(commit, FOLDER)
    return merge(dict(zip(blobs, read(blobs.values()))))


def numbers(commit):
    """{(kind, number): contents} of everything numbered by hand."""
    fix = corrections(commit)
    out = {(kind, n): entry for kind in ("people", "families", "media") for n, entry in fix.get(kind, {}).items()}
    out.update({("file", Path(p).stem): blob for p, blob in tree(commit, *MEDIA_DIRS).items()})
    return out


def check_media(base, head):
    old, new = tree(base, *MEDIA_DIRS), tree(head, *MEDIA_DIRS)
    now = {Path(p).name: blob for p, blob in new.items()}
    duplicates = corrections(head).get("duplicates", {})
    errors = []
    for path, blob in old.items():
        name = Path(path).name
        if name not in now:
            if Path(name).stem not in duplicates:
                errors.append(f"{path}: file deleted or renamed")
        elif now[name] != blob:
            errors.append(f"{path}: contents changed")
    before = {Path(p).name for p in old}
    for path, blob in new.items():
        if Path(path).name not in before:
            at, magic = MAGIC.get(Path(path).suffix.lower(), (0, None))
            data = git("cat-file", "blob", blob)
            if not data:
                errors.append(f"{path}: new file is empty")
            elif magic and data[at:at + len(magic)] != magic:
                errors.append(f"{path}: new file is broken or is not a {Path(path).suffix}")
    print(f"scans, photos and portraits: {len(old)} before, {len(new)} now")
    return errors


def relations(commit):
    """{(person, role, other person)} by cr_id, and the page title of every cr_id."""
    found, titles = set(), {}
    pages = {path: blob for path, blob in tree(commit, "People").items() if path.endswith(".md")}
    for path, text in zip(pages, read(pages.values())):
        p = properties(text)
        titles[p.get("cr_id")] = Path(path).stem
        found |= {(p.get("cr_id"), role, other) for role in MIRROR for other in ids(p, role)}
    return found, titles


def check_relations(base, head, labels):
    git("diff", "--no-renames", "--numstat", base, head, "--", "People")  # downloads the old pages in one go
    (old, was), (new, now) = relations(base), relations(head)
    title = lambda i: now.get(i) or was.get(i) or i
    lost = sorted(f"{title(a)}: {role} {title(b)} removed" for a, role, b in old - new)
    print(f"relationships: {len(old)} before, {len(new)} now")
    if lost and LABEL in labels:
        print(f"removed relationships, confirmed with the label {LABEL}:", *lost, sep="\n  ")
        return []
    return lost + ([f'if this is intended, add the label "{LABEL}" to the pull request'] if lost else [])


def check_numbers(base, head, own):
    """Two branches that take the same number would turn two people into one after the merge."""
    old, new = numbers(base), numbers(head)
    mine = {k: v for k, v in new.items() if k not in old}
    errors = []
    for pr in api("pulls?state=open&per_page=100"):
        if not mine or pr["number"] in own:
            continue
        git("fetch", "--quiet", "--no-tags", "origin", f"refs/pull/{pr['number']}/head")
        try:
            theirs = numbers("FETCH_HEAD")
        except ValueError:
            print(f"#{pr['number']}: its {FOLDER} is broken, numbers not compared")
            continue
        errors += [f"{kind} {n} is also used in #{pr['number']}, take another number"
                   for (kind, n), entry in mine.items() if (kind, n) in theirs and theirs[kind, n] != entry]
    print(f"new numbers: {', '.join(sorted({n for _, n in mine})) or 'none'}")
    return errors


def main():
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        print("usage: chyi-ty check-changes COMMIT, for example HEAD or origin/main")
        sys.exit(0 if sys.argv[1:] in (["-h"], ["--help"]) else 2)
    base, head = sys.argv[1], "HEAD"
    for commit in (head, base):
        if subprocess.run(["git", "-C", str(ROOT), "rev-parse", "-q", "--verify", f"{commit}^{{commit}}"],
                          capture_output=True).returncode:
            raise SystemExit(f"chyi-ty check-changes: there is no commit {commit!r} here. "
                             "Commit the tree first (git add -A, git commit), then compare, for example with HEAD.")
    own, labels = set(), set()
    online = os.environ.get("GITHUB_REPOSITORY") and os.environ.get("GH_TOKEN")
    if online:
        number = os.environ.get("PR_NUMBER")
        # on main: the pull request that brought the commit there, none after a direct push
        prs = [api(f"pulls/{number}")] if number else api(f"commits/{git('rev-parse', head).decode().strip()}/pulls")
        own = {pr["number"] for pr in prs}
        labels = {label["name"] for pr in prs for label in pr["labels"]}
    errors = check_media(base, head) + check_relations(base, head, labels)
    if online:
        errors += check_numbers(base, head, own)
    print(f"errors: {len(errors)}", *errors, sep="\n")
    sys.exit(bool(errors))


if __name__ == "__main__":
    main()
