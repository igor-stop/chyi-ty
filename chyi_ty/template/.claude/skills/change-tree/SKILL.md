---
name: change-tree
description: Where each kind of change goes and which formats it needs. Read before adding or changing a person, a relationship, a fact, a source, a scan or an open question.
---
# Changing the tree

## Pages
- Do not rename pages of people by hand: `chyi-ty build` renames a page with all links to it when the name or a year in its title changes.
- Before accepting a relationship from records, name the other person it could be and where you looked for them, or say that you did not look.
- Copies, indexes and trees made from one record are one witness, not several. For a memory note who told it and whether they saw it or heard it.
- Record a relationship on both pages: in the properties (`father`, `mother`, `spouse`, `children` and the matching `*_id`) and in the "Родина" block. `*_id` equals the other person's `cr_id`.
- Dates in properties: `YYYY-MM-DD`, `YYYY`, `ABT 1880` or `BEF 1900`.
- A new source page needs `cr_type: source`, the scan, what it supports, and a transcription in the original spelling.

## `data/corrections/`: everything learned after the import
- The files in `data/` grow large: do not read one whole. Find the entry with grep and read only the lines around it.
- `facts-<line>.json`: changed facts and names, statuses, estates and occupations of one family line; `facts.json`: the same for people of no line, and memories.
- `people.json`: people and families found in documents, merged and removed people. People in `removed_people` were taken out on purpose; do not bring them back.
- `media.json`: new and moved scans, duplicates, source titles. `transcriptions.json`: transcriptions.
- A new person in `people.json`: `"people": {"N1": {"given": "...", "surname": "...", "sex": "F"}}` and a family such as `"families": {"FN1": {"husband": ["I4"], "wife": ["N1"], "children": []}}`, nothing else. Their dates, places and events are written on their pages.
- A second candidate for a parent goes to `possible_parents`: the tree keeps one father and one mother per person.
- A woman's birth surname is her father's: the generator fills it when it is missing. A different surname proven by a document goes to `names` in `facts.json`.
- A new number (`N26`, `FN9`, `N0020`) comes from `chyi-ty next-id`, which counts the branches not merged yet.

## Places and timelines
- `data/places.json`: places, their spellings, coordinates and books of records. Coordinates need a source; do not guess them.
- A place is `{"name": "...", "match": ["spellings"]}`, with `coordinates` (`[lat, lon]`), `source`, `note`, `area` and `records` when known. `records` of a village:

  ```json
  {"parish": "...", "source": "where this is known from",
   "books": [["1880-1890", "church or content", "case", "what is online"]], "older": [], "missing": ["..."]}
  ```

- `data/views.json`: who gets timelines and which branch pages exist. `data/history.json`: historical events behind the timelines.

## Open questions
- They are one list, `data/questions.json`. An entry has any of: `about` and `open` (the person's page and Open Questions), `ask` with `who` and `text` (Questions for Relatives, the first ones matter most), `gap` with `line` and `text` (last column of Branch Status, the other columns are in `lines`). These pages are made from it: do not edit them. When a question is settled, remove or reword its entry and update the row in `lines`.
- A question names the fact that would answer it, so that the check fails once that fact is proven: `"closes": ["I133 BIRT"]`. The fact is `name`, `parents` or an event.

## Afterwards
- Run `chyi-ty mentions ID` after changing a fact: it lists what was written by hand about the person and may now be out of date.
- If the build prints "manual edits conflict with new data", update that page by hand, then run `chyi-ty build --keep "PAGE"`. `--media FOLDER` takes new pictures from a folder.
