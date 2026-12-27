# Rules for AI

This repository holds the tools, not a family tree. The rules for researching a tree are in `chyi_ty/template/AGENTS.md`; every new tree gets a copy.

- Nothing about a real family goes in here: no names, ids, places, scans or examples taken from somebody's tree. Tests and examples use the invented family in `tests/testdata/family.ged`.
- `README.md` and the text on the pages of a tree are in Ukrainian. Code, comments, other files and commit messages are in English.
- `chyi_ty/` needs only Python 3.9+ and git, no other packages. The modules are run as scripts, so they import each other by plain names.
- `chyi_ty/template/` is copied into a new tree as it is (`gitignore` becomes `.gitignore`).
- `README.md` has two readers: people who let an AI assistant do the work, and people who use the terminal. The README is for people who are not technical: commands and terminal steps go to `docs/terminal.md`, what the assistant needs goes to `docs/install-with-ai.md`.
- The rules for a tree: `AGENTS.md` of the template is read in every conversation, so only what always matters goes there. The rest goes to the skills in `chyi_ty/template/.claude/skills/`.
- The Obsidian plugin is in `chyi_ty/template/.obsidian/plugins/chyi-ty-timeline/`. It needs the plugin Chronos Timeline of another author. After changing it run `tests/timeline/check.js` (how: its first lines); a passing `chyi-ty check` does not mean that the timeline shows.
- `cr_id` of a person must stay the same between versions: do not change how it is made.
- After changing the rules or a skill of the template, run the cases of `tests/skills/README.md`.
- Run `python3 -m unittest discover -s tests` before committing.
