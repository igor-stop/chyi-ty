#!/usr/bin/env python3
"""What is missing for the tree to work: git, GitHub, Obsidian plugins and settings.

    chyi-ty doctor

Changes nothing. Says what to turn on and where; the text can be pasted to an AI assistant, it holds
no names from the tree. Obsidian writes its settings down when they change, so look again after a change.
"""
import argparse, json, shutil, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from update import installed_ref
from vault import ROOT, settings

PLUGINS = {  # id: (name, what does not work without it)
    "chronos": ("Chronos Timeline", "timelines"),
    "chyi-ty-timeline": ("Chyi Ty Timeline", "timelines and tree"),
    "charted-roots": ("Charted Roots", "interactive tree"),
    "maps": ("Maps", "maps"),
}
SNIPPET = "timeline"


def read(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def git(root, *args):
    """The output of git, or None when it failed. It never stops to ask for a password."""
    try:
        r = subprocess.run(["git", "-C", str(root), "-c", "credential.interactive=false", *args], capture_output=True,
                           text=True, timeout=30, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def check_git(root):
    if not shutil.which("git"):
        return [(False, "git is not installed: https://git-scm.com/downloads")]
    if git(root, "rev-parse", "-q", "--verify", "HEAD") is None:
        return [(False, 'nothing is committed yet, so changes cannot be compared: git add -A, git commit -m "First version"')]
    out = [(True, "git: the tree is committed")]
    if git(root, "remote", "get-url", "origin"):
        reached = git(root, "ls-remote", "origin", "HEAD") is not None
        out.append((reached, "GitHub: the repository answers" if reached else
                    "GitHub does not show the repository. Look which account is active: gh auth status; "
                    "change it: gh auth switch, then gh auth setup-git"))
    return out


def check_obsidian(root):
    folder = root / ".obsidian"
    enabled = read(folder / "community-plugins.json", [])
    out = []
    for i, (name, what) in PLUGINS.items():
        manifest = read(folder / "plugins" / i / "manifest.json", None)
        if manifest is None:
            fix = "chyi-ty update" if i == "chyi-ty-timeline" else "Settings > Community plugins > Browse"
            out.append((False, f"{name} is not installed, no {what}: {fix}"))
        elif i not in enabled:
            out.append((False, f"{name} is not enabled, no {what}: Settings > Community plugins"))
        else:
            out.append((True, f"{name} {manifest.get('version', '')}".strip()))
    if SNIPPET in read(folder / "appearance.json", {}).get("enabledCssSnippets", []):
        out.append((True, f"CSS snippet {SNIPPET}"))
    else:
        out.append((False, f"the CSS snippet {SNIPPET} is off, names of historical periods cover each other: "
                           "Settings > Appearance > CSS snippets"))
    core = read(folder / "core-plugins.json", {})
    if isinstance(core, dict) and core.get("bases") is False:
        out.append((False, "Bases is off, no maps: Settings > Core plugins"))
    return out


def main():
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    settings()  # stops outside a tree
    print(f"chyi-ty {installed_ref()[:7]}, Python {sys.version.split()[0]}")
    found = check_git(ROOT) + check_obsidian(ROOT)
    for ok, text in found:
        print(("ok       " if ok else "MISSING  ") + text)
    missing = sum(not ok for ok, _ in found)
    print(f"missing: {missing}")
    sys.exit(bool(missing))


if __name__ == "__main__":
    main()
