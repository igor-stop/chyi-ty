# Rules for AI

This folder is a family tree, kept as an Obsidian vault and researched with the `chyi-ty` tools. It holds data about living people: never send it anywhere else, and never make the repository public.

## Language
- People pages (`People/`), branch pages (`Branches/`) and place pages (`Places/`) are in Ukrainian. File names, property names and commit messages are in English.
- Data stays in its own language everywhere: names of people and places, quotes, transcriptions, notes.

## Layout
- `chyi-ty.json`: the person the tree is built for.
- `People/*.md`, `Sources/*.md`: the pages. Edit them directly, they are the primary version.
- `data/myheritage/`: the tree as it was imported, from whatever program. Do not edit.
- `data/corrections/`: everything learned after the import. `facts.json`: changed facts and names, statuses, estates and occupations, memories. A large file may be split, for example `facts-<line>.json`. `people.json`: people and families found in documents, merged and removed people. `media.json`: new and moved scans, duplicates, source titles. `transcriptions.json`: transcriptions. A second candidate for a parent goes to `possible_parents`: the tree keeps one father and one mother per person. People in `removed_people` were taken out on purpose; do not bring them back.
- `data/places.json`: places, their spellings, coordinates and books of records. `data/views.json`: who gets timelines and which branch pages exist. `data/history.json`: historical events behind the timelines. `Branches/` and `Places/` are made from them. Coordinates need a source; do not guess them.
- `chyi-ty update` brings newer versions of these rules, the timeline plugin and the checks on GitHub; changes made here are merged. `.chyi-ty/` is its memory, do not edit.
- `.generated/`: last generated version of the pages, used as the merge base. Do not edit.

## DNA data
- Never read DNA data: `data/dna/`, AutoClusters reports, DNA match pages. It is about other living people too. `.claude/settings.json` blocks the files in Claude Code; do not work around it. Only the owner of the tree lifts this rule.

## Facts and evidence
- Never invent. Mark an assumption as one and say what it rests on.
- Use `✅ доведено` only after the document has been read and supports the fact. An attached scan alone gives `📄 є доказ, ще не звірено`.
- Other people's trees, automatic matches (Smart Matches, FamilySearch Family Tree) and AI biographies are not evidence. They can only hint where to look.
- A woman's birth surname is her father's: the generator fills it when it is missing. A different surname proven by a document goes to `names` in `data/corrections/facts.json`.
- Check that a linked record is about the same person. Tell namesakes apart by years and ids.
- For an assumed relationship say three things separately: is the record read correctly, is it the same person, is the relationship shown. Say what would change the conclusion.
- Dates before 1918 are as written in the registers, usually Old Style. Do not convert them.
- A fact should show its scan and its link when they exist. Never delete or rename scans.
- Open questions are one list, `data/questions.json`. An entry has any of: `about` and `open` (the person's page and Open Questions), `ask` with `who` and `text` (Questions for Relatives), `gap` with `line` and `text` (Branch Status, whose rows are `lines`). These pages are made from it: do not edit them. When a question is settled, remove or reword its entry.
- A question names the fact that would answer it, so that the check fails once that fact is proven: `"closes": ["I133 BIRT"]`. The fact is `name`, `parents` or an event.

## Searching
- Read `docs/Access Notes.md` first: it says how the sites behave and what their rules allow.
- Before a search read the page of the village in `Places/` and find the surname in `Search Log.md`.
- Record every source you looked at in `Search Log.md`: the link, whom you looked for, the result, the date. Keep "ruled out", "unclear" and "not found" apart. For a ruled out source say what exactly does not match, and do not consider it again. A ruled out or unclear source goes to `data/verdicts/<line>.json` as `{"log": "Search Log", "verdicts": [{"verdict": "ruled out", "source": "...", "for": ["I133"], "why": "...", "date": "2026-01-31"}]}`; `chyi-ty build` puts it on `Search Log/Verdicts - <line>.md`.
- Before "not found", check the channels that apply and name the ones checked: the site of the archive, Wikimedia Commons by the case number, Wikisource, FamilySearch (records, catalog, full-text search), the neighbouring parishes.
- What records of a village exist goes to `records` of the village in `data/places.json`. After reading a book or searching its index, add a row to `data/coverage.json`: book, frames, section and years, whom you looked for, result, surnames of the tree seen, leads.
- When reading a register page by page, note every surname of the tree, not only the person sought, so the book is not read twice. This costs a lot of tokens: ask the owner first.
- Stop rule: after two checks of a hypothesis that bring no new lead, change the route or stop, and record what would justify coming back.

## Reading handwriting
- Compare a doubtful letter with clear words by the same clerk.
- Read a decisive name a second time on a fresh crop, without the expected answer in mind. A second reading is not a second source. Mark what stays unclear.

## Making changes
- Record a relationship on both pages: in the properties (`father`, `mother`, `spouse`, `children` and the matching `*_id`) and in the "Родина" block. `*_id` equals the other person's `cr_id`; never change a `cr_id`.
- Dates in properties: `YYYY-MM-DD`, `YYYY`, `ABT 1880` or `BEF 1900`.
- A new source page needs `cr_type: source`, the scan, what it supports, and a transcription in the original spelling.
- A new number (`N26`, `FN9`, `N0020`) comes from `chyi-ty next-id`.
- After changing a fact run `chyi-ty mentions ID`: it lists what was written by hand about the person and may now be out of date.
- After changes run `chyi-ty build` and `chyi-ty check`; after committing, `chyi-ty check-changes` with the commit to compare with. If the build prints "manual edits conflict with new data", update that page by hand, then run `chyi-ty build --keep "PAGE"`.
- A relationship disappears only when the owner has agreed to it.

Priority: direct ancestors and their siblings.
