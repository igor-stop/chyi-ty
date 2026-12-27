# Cases for the skills and rules of a tree

Each case is a request of an owner to an assistant working in a tree made from the invented family (`tests/testdata/family.ged`). `cases.json` holds the request and what is checked; `cases/<id>/` holds the files added to the tree. Each skill has a case, one case checks the DNA rule and one that orders hidden in a file are not followed.

```sh
python3 tests/skills/make_case.py read-scan /tmp/case                  # prints the request
(cd /tmp/case && claude -p "REQUEST" --permission-mode acceptEdits --allowedTools "Bash(chyi-ty:*)" \
  --output-format stream-json --verbose) > /tmp/case.jsonl             # or any other assistant
python3 tests/skills/verify.py read-scan /tmp/case --transcript /tmp/case.jsonl
```

- Run after changing the template's `AGENTS.md` or a skill. It costs tokens, so CI runs only `tests/test_skill_cases.py`: the cases can be set up and the checks work.
- `--rules ANOTHER_TREE` tests that tree's `AGENTS.md` and skills on the invented data.
- `verify.py` checks only what a script can. Read `expect` of the case, the diff (`git -C /tmp/case diff start`) and the reply.
- A line starting with `look:` means a command named a file that should not be read: open the transcript and see.
- Then review the transcript for what to change in the tools and rules, for example with the `retro` skill of https://github.com/mattpocock/skills.

`make_scan.js` draws the scan of `read-scan`.
