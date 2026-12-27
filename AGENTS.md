# Rules for AI

This repository holds the tools, not a family tree. The rules for researching a tree are in `chyi_ty/template/AGENTS.md`; every new tree gets a copy.

- Nothing about a real family goes in here: no names, ids, places, scans or examples taken from somebody's tree. Tests and examples use the invented family in `tests/testdata/family.ged`.
- `README.md` and the text on the pages of a tree are in Ukrainian. Code, comments, other files and commit messages are in English.
- `chyi_ty/` needs only Python 3.9+ and git, no other packages. The modules are run as scripts, so they import each other by plain names.
- `chyi_ty/template/` is copied into a new tree as it is (`gitignore` becomes `.gitignore`).
- `cr_id` of a person must stay the same between versions: do not change how it is made.
- Run `python3 -m unittest discover -s tests` before committing.
