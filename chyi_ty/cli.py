"""The chyi-ty command: one name for all the tools. Run it inside the folder of a family tree.

    chyi-ty import FILE.ged NEW_FOLDER   start a tree from a GEDCOM file
    chyi-ty init NEW_FOLDER              start a tree without one, from the people you know
    chyi-ty update                       upgrade the tools and their files in the tree
    chyi-ty doctor                       what is missing in git, GitHub and Obsidian
    chyi-ty build                        make the pages from the data, manual edits are kept
    chyi-ty check                        links, relationships, numbers, books read
    chyi-ty check-changes COMMIT         what is lost compared with a commit, for example origin/main
    chyi-ty export                       GEDCOM into export/
    chyi-ty check-gedcom                 that the export loses nothing
    chyi-ty compare BEFORE.ged AFTER.ged  two exports with each other
    chyi-ty mentions ID                  where a person or family is written about by hand
    chyi-ty next-id                      free numbers for people, families and scans

chyi-ty COMMAND --help says more. CHYI_TY_VAULT points at a tree in another folder.
"""
import subprocess, sys
from pathlib import Path

COMMANDS = {"import": "import_gedcom", "init": "init", "update": "update",
            "doctor": "doctor", "build": "build", "check": "check", "check-changes": "check_changes",
            "export": "gedcom", "check-gedcom": "check_gedcom", "compare": "roundtrip", "next-id": "next_id",
            "mentions": "mentions"}


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return
    if args[0] == "--version":
        from chyi_ty import __version__
        from chyi_ty.update import installed_ref
        print(f"{__version__} ({installed_ref()[:7]})")
        return
    if args[0] not in COMMANDS:
        raise SystemExit(f"chyi-ty: no command {args[0]!r}\n\n{__doc__.strip()}")
    script = Path(__file__).resolve().parent / f"{COMMANDS[args[0]]}.py"
    sys.exit(subprocess.run([sys.executable, str(script), *args[1:]]).returncode)
