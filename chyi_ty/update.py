#!/usr/bin/env python3
"""Bring a family tree up to date with the newest tools.

    chyi-ty update [--no-upgrade]

Upgrades the chyi-ty command (when it was installed with `uv tool`), then updates the rules for AI, the
Obsidian plugin and the checks on GitHub in the tree. Your own changes to these files are kept: they are
merged with the new version, and when that is not possible your file stays as it is and the new one is put
into .chyi-ty/new/ to compare. A file you deleted is not brought back.

--no-upgrade  only update the files of the tree, with the version of the tools you have
"""
import argparse, json, re, shutil, subprocess, sys, tempfile
from importlib import metadata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vault import ROOT, TOOLS, settings

TEMPLATE = TOOLS / "template"
STATE = ".chyi-ty/template.json"  # what the tools put into the tree last time, the base of the next merge
NEW = ".chyi-ty/new"              # new versions that could not be merged
WORKFLOW = ".github/workflows/check.yml"
ONCE = {"data/history.json", ".obsidian/app.json"}  # data and settings of the owner: only created, never updated


def installed_ref():
    """The commit the command was installed from, so that GitHub checks the tree with the same version."""
    try:
        info = json.loads(metadata.distribution("chyi-ty").read_text("direct_url.json") or "{}")
    except (metadata.PackageNotFoundError, ValueError):
        return "main"
    return info.get("vcs_info", {}).get("commit_id") or "main"


def templates(ref):
    """{path in the tree: text} of everything a tree gets from the tools."""
    out = {}
    for f in sorted(TEMPLATE.rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts and f.name != ".DS_Store":
            rel = f.relative_to(TEMPLATE).as_posix()
            out[".gitignore" if rel == "gitignore" else rel] = f.read_text(encoding="utf-8").replace("{{ref}}", ref)
    return out


def merge(current, base, new):
    """The changes from base to new applied to current, or None when both changed the same place."""
    with tempfile.TemporaryDirectory() as tmp:
        files = [Path(tmp) / name for name in ("current", "base", "new")]
        for f, text in zip(files, (current, base, new)):
            f.write_bytes(text.encode("utf-8"))
        r = subprocess.run(["git", "merge-file", "-p", *map(str, files)], capture_output=True)
    return r.stdout.decode("utf-8") if r.returncode == 0 else None


def pin(text, ref):
    """The workflow with this version of the tools. The tools own that line, so it is never a conflict."""
    return re.sub(r"(igor-stop/chyi-ty@)\S+", lambda m: m[1] + ref, text)


def valid(rel, text):
    if rel.endswith(".json"):
        try:
            json.loads(text)
        except ValueError:
            return False
    return True


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def sync(tree, ref=None):
    """Install or update the files of the template in a tree. Returns {what happened: [paths]}."""
    tree = Path(tree)
    ref = ref or installed_ref()
    state = tree / STATE
    before = json.loads(state.read_text(encoding="utf-8"))["files"] if state.is_file() else {}
    done = {"added": [], "updated": [], "merged": [], "kept": []}
    files = templates(ref)
    for rel, new in files.items():
        dst, aside = tree / rel, tree / NEW / rel
        base = before.get(rel)
        result = None
        if not dst.exists():
            if base is not None:
                continue  # the owner deleted it, it stays deleted
            result, what = new, "added"
        elif rel not in ONCE:
            current = disk = dst.read_text(encoding="utf-8")
            if rel == WORKFLOW:
                current, base = pin(current, ref), base and pin(base, ref)
            if current != new and new != base:
                if current == base:
                    result, what = new, "updated"
                else:
                    merged = merge(current, base, new) if base is not None else None
                    if merged is not None and valid(rel, merged):
                        if merged != disk:
                            result, what = merged, "merged"
                    else:
                        write(aside, new)
                        done["kept"].append(rel)
                        continue
            elif current != disk:  # only the version of the tools has moved
                result, what = current, "updated"
        if result is not None:
            write(dst, result)
            done[what].append(rel)
        if aside.is_file() and dst.read_text(encoding="utf-8") == new:
            aside.unlink()
    write(state, json.dumps(dict(ref=ref, files=files), ensure_ascii=False, indent=1) + "\n")
    return done


def upgrade():
    """Upgrade the command and run the update again with the new code. False when there is nothing to upgrade."""
    if not (Path(sys.prefix) / "uv-receipt.toml").is_file() or not shutil.which("uv"):
        print("The command was not installed with `uv tool`, so it is not upgraded here.")
        return False
    if subprocess.run(["uv", "tool", "upgrade", "chyi-ty"]).returncode:
        raise SystemExit("The upgrade failed. Run `uv tool upgrade chyi-ty` yourself, then `chyi-ty update --no-upgrade`.")
    sys.exit(subprocess.run([sys.executable, str(Path(__file__).resolve()), "--no-upgrade"]).returncode)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-upgrade", action="store_true", help="do not upgrade the command itself")
    args = ap.parse_args()
    settings()  # stops outside a tree
    if not args.no_upgrade:
        upgrade()
    done = sync(ROOT)
    for what, title in (("added", "added"), ("updated", "updated"), ("merged", "merged with your changes")):
        if done[what]:
            print(f"{title}: {', '.join(done[what])}")
    for rel in done["kept"]:
        print(f"WARNING: {rel} was left as it is, you changed it too. Compare it with {NEW}/{rel}")
    if not any(done.values()):
        print("the files of the tree are up to date")
    else:
        print("Now run: chyi-ty build, look at what changed and commit")


if __name__ == "__main__":
    main()
