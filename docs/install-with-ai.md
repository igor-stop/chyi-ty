# Installing Chyi Ty with an AI assistant

For the assistant. The person asked you to install these tools and start their family tree. They may never have used a terminal: run the commands yourself, explain each step in one sentence in their language (most likely Ukrainian), and ask one question at a time.

Do not send the tree, the GEDCOM or names from it anywhere: they hold data about living people. Never read DNA data.

## 1. What is there already

Check `git --version`, `uv --version` and, while this repository is private, `gh auth status`. Say what is missing and ask before installing it.

- git on a Mac: `xcode-select --install`, the person confirms in a window.
- uv: https://docs.astral.sh/uv/getting-started/installation/. It finds or downloads Python itself.
- Obsidian: https://obsidian.md/download, the person installs it.
- GitHub, only while the repository is private: the person signs in with `gh auth login`. With several accounts the active one must be the one with access (`gh auth switch`). Then run `gh auth setup-git`.

## 2. The command

```sh
uv tool install git+https://github.com/igor-stop/chyi-ty
chyi-ty --version
```

Expect a version with a commit. For `command not found` run `uv tool update-shell` and use a new terminal. This installs a command only, no folder with a tree appears yet: tell the person.

## 3. The tree

Ask where to put the folder, whom the tree is for, that name in the genitive (for Ukrainian text), and whether they have a GEDCOM file.

- With a file: `chyi-ty import FILE.ged FOLDER --root "NAME" --root-genitive "GENITIVE" [--media PICTURES] [--download]`. Add `--download` when the file gives pictures as web links, as MyHeritage does; the links expire. The name is as written in the file. Read the report aloud: pictures that stayed web links or were not found are not in the tree.
- Without one: `chyi-ty init FOLDER` asks about the person, parents and grandparents. Ask the person first, then pipe the answers in, one per line, an empty line for what they do not know. The order of the questions is in `chyi_ty/init.py`.

Then, in the folder:

```sh
chyi-ty build
chyi-ty check
git add -A
git commit -m "Start of the tree"
```

Expect `errors: 0`.

If the tree is already on GitHub, clone it instead and run `chyi-ty check`.

## 4. Obsidian

The person does this; give one item at a time.

1. Open folder as vault, choose the folder, open `Home`.
2. Settings > Community plugins > Turn on community plugins.
3. Browse: install and enable Chronos Timeline, Maps and Charted Roots. In the settings of Charted Roots turn off "Sync on file modify": it rewrites the relationships on the pages.
4. In the list of installed plugins enable Chyi Ty Timeline.
5. Settings > Appearance > CSS snippets: turn on `timeline`.

Run `chyi-ty doctor` and help with every line that says `MISSING`. Then ask the person to open a page from `Home` and say whether they see a drawn timeline: no command can check that. A new tree has no maps yet, its places have no coordinates.

## 5. Afterwards

Tell the person to open the folder of the tree, not this repository, in the assistant. The rules are in its `AGENTS.md`. If they want it on GitHub, the repository must be private.
