---
name: search-records
description: How to look for a person in archives, church registers and online databases and record the result. Read before any search, before saying "not found", and before opening an archive site.
---
# Searching records

## Before
- Read `docs/Access Notes.md`: it says how the sites behave and what their rules allow.
- Read the page of the village in `Places/` (its books and what was already read) and, in `Search Log/`, the verdicts (`Verdicts - ...`) and the log of the line; `Search Log.md` says which log covers which line and how to record a source. Do not read the other logs, find a surname in them with grep. Do not search again what is ruled out or already read.

## During
- Search by name in every index there is before turning pages: FamilySearch records and full-text search, the collections named in `docs/Access Notes.md`, the leads left in `data/coverage.json`. An index noted as not searched yet comes first.
- Before a long search (page turning, many cases), tell the owner how much there is to look through and about how long it will take.
- Before "not found", check the channels that apply and name the ones checked: the site of the archive, Wikimedia Commons by the case number, Wikisource, FamilySearch (records, catalog by DGS number, images, full-text search), the neighbouring parishes.
- Reading a register page by page costs a lot of tokens: ask the owner first. While reading, note every surname of the tree, not only the person sought, so the book is not read twice.
- Stop rule: after two checks of a hypothesis that bring no new lead, change the route or stop, and record in the log of the line what would justify coming back.

## Asking an archive
- When a book is not online, draft a request for the owner to send: the institution, the settlement and parish, the kind of record and the years, the person and known relatives, what was already checked and the case number if known. Ask for a copy of the whole entry with the page headings, and for the cost before paid work starts.

## After
- Record every source you looked at in the log of the line: the link, whom you looked for, the result, the date. Keep "ruled out", "unclear" and "not found" apart.
- A ruled out or unclear source goes to `data/verdicts/<line>.json`; `why` says what exactly does not match. `chyi-ty build` puts it on `Search Log/Verdicts - <line>.md`:

  ```json
  {"log": "Search Log", "verdicts": [{"verdict": "ruled out", "source": "...", "for": ["I133"], "why": "...", "date": "2026-01-31"}]}
  ```

- What records of a village exist (parish, archive case, years, what is online) is written once, in `records` of the village in `data/places.json` (its shape is in the skill about changes). Mark a case number taken from a machine-read inventory. Do not repeat the list of books in the logs.
- After reading a book or searching its index, add a row to `data/coverage.json`: book, frames, section and years, whom you looked for, result, surnames of the tree seen (`surnames`), leads. `chyi-ty check` checks the rows, `chyi-ty build` shows them on the page of the village. Findings and searches outside the books of a village go to the log of the line.
