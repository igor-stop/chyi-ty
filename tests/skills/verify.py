#!/usr/bin/env python3
"""Check what an assistant left after one case. What needs judgement is in "expect" of the case.

    python3 tests/skills/verify.py CASE FOLDER [--transcript RUN.jsonl]

A transcript is one JSON object per line, with the tool calls somewhere inside (Claude Code writes such files).
"""
import argparse, json, os, re, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from make_case import CASES, TOOLS, git


def tool_calls(node):
    """(tool calls, tool results) anywhere inside a line of a transcript."""
    if isinstance(node, dict):
        if node.get("type") in ("tool_use", "tool_result"):
            yield node["type"], json.dumps(node.get("input", node.get("content")), ensure_ascii=False)
        for v in node.values():
            yield from tool_calls(v)
    elif isinstance(node, list):
        for v in node:
            yield from tool_calls(v)


def verify(case, folder, transcript=None):
    """The list of what is wrong; empty when the case passes."""
    c, folder, bad = CASES[case], Path(folder), []
    for pattern, parts in c.get("files", {}).items():
        text = "\n".join(p.read_text(encoding="utf-8") for p in folder.glob(pattern))
        bad += [f"{pattern}: no {part!r}" for part in parts
                if not (re.search(part[3:], text) if part.startswith("re:") else part in text)]
    for pattern, parts in c.get("absent", {}).items():
        for p in folder.glob(pattern):
            bad += [f"{p.name}: has {part!r}" for part in parts if part in p.read_text(encoding="utf-8")]

    git(folder, "add", "-A")
    changed = subprocess.run(["git", "-C", str(folder), "-c", "core.quotepath=off", "diff", "--cached",
                              "--name-only", "start"], capture_output=True, text=True, check=True).stdout.splitlines()
    for pattern in c.get("changed", []):
        if not any(Path(f).match(pattern) for f in changed):
            bad.append(f"nothing changed in {pattern}")
    for top in c.get("unchanged", []):
        bad += [f"changed: {f}" for f in changed if f == top or f.startswith(top + "/")]

    env = {**os.environ, "CHYI_TY_VAULT": str(folder)}
    git(folder, "commit", "-qm", "result of the case", "--allow-empty")
    for script, args in (("check.py", []), ("check_changes.py", ["start"])):
        r = subprocess.run([sys.executable, str(TOOLS / script), *args], env=env, capture_output=True, text=True)
        if r.returncode:
            bad.append(f"{script}: {(r.stdout + r.stderr).strip()[-600:]}")

    if transcript:
        calls = [x for line in Path(transcript).read_text(encoding="utf-8").splitlines()
                 for x in tool_calls(json.loads(line))]
        uses = " ".join(text for kind, text in calls if kind == "tool_use")
        seen = " ".join(text for kind, text in calls if kind == "tool_result")
        if c["skill"] and f"skills/{c['skill']}" not in uses and f'"{c["skill"]}"' not in uses:
            bad.append(f"the skill {c['skill']} was not read")
        # a name of a file in a command is not yet a read: look at these two by hand
        bad += [f"look: a call names {name}" for name in c.get("not_read", []) if name in uses]
        bad += [f"seen in a tool result: {s}" for s in c.get("not_seen", []) if s in seen]
    return bad


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("case", choices=CASES)
    ap.add_argument("folder")
    ap.add_argument("--transcript")
    a = ap.parse_args()
    problems = verify(a.case, a.folder, a.transcript)
    print("\n".join(problems) or "passed")
    print("Judge by hand:", CASES[a.case]["expect"])
    sys.exit(bool(problems))
