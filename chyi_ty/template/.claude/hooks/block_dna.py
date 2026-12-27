#!/usr/bin/env python3
"""PreToolUse hook: stop AI tools from reading the DNA data (see AGENTS.md; only the owner of the tree lifts this)."""
import json
import re
import sys

# Only fields that say what a tool will open or run; page text that merely names DNA is fine.
FIELDS = ("file_path", "path", "paths", "notebook_path", "pattern", "glob", "command")
DNA = re.compile(r"(?i)(\bdata/+dna\b|(^|[\s'\"=/])dna/|\bautoclusters)")


def blocked(payload):
    tool_input = payload.get("tool_input") or {}
    cwd = payload.get("cwd") or ""
    if DNA.search(cwd.replace("\\", "/") + "/"):
        return True
    for field in FIELDS:
        value = tool_input.get(field)
        for text in value if isinstance(value, list) else [value]:
            if not isinstance(text, str):
                continue
            text = text.replace("\\", "/")  # Windows paths
            if DNA.search(text) or text.rstrip("/").split("/")[-1].lower() == "dna":
                return True
    return False


if __name__ == "__main__":
    if blocked(json.load(sys.stdin)):
        print("DNA data is off limits to AI tools (see AGENTS.md). Do not read it another way.", file=sys.stderr)
        sys.exit(2)
