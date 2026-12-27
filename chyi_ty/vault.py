"""Where the family tree is and whom it is built for. The tools live outside the folder with the data.

The folder is $CHYI_TY_VAULT, or the nearest one with chyi-ty.json, going up from the current folder.
chyi-ty.json names the root person.
"""
import json, os
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
MARK = "chyi-ty.json"


def find(start):
    """The tree that start is in, or start itself."""
    return next((d for d in (start, *start.parents) if (d / MARK).is_file()), start)


ROOT = Path(os.environ["CHYI_TY_VAULT"]).resolve() if os.environ.get("CHYI_TY_VAULT") else find(Path.cwd().resolve())


def settings(root=ROOT):
    f = Path(root) / MARK
    if not f.is_file():
        raise SystemExit(f"{f} is missing. Run the command inside the folder of a family tree. "
                         "To start a tree: chyi-ty import FILE.ged NEW_FOLDER, or chyi-ty init NEW_FOLDER")
    return json.loads(f.read_text(encoding="utf-8"))
