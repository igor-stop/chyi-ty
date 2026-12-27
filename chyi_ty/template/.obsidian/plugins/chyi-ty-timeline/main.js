const { ItemView, MarkdownRenderChild, MarkdownRenderer, MarkdownView, Plugin } = require("obsidian");

const VIEW = "chyi-ty-tree";
const ICON = "git-fork";

// Obsidian loads a plugin without a module folder of its own, so history.js and tree.js are read and run here.
// Chronos (5.3.0) can leave a timeline that has a default view drawn but hidden until its width changes:
// change the width by a pixel until it shows. The timeline looks at its size about once a second.
function reveal(el, child, tries = 8) {
  const step = () => {
    const timeline = el.querySelector(".vis-timeline");
    if (!tries || (timeline && timeline.style.visibility !== "hidden")) {
      el.style.width = "";
      return;
    }
    el.style.width = el.style.width ? "" : "calc(100% - 1px)";
    tries -= 1;
    wait();
  };
  const wait = () => {
    const timer = window.setTimeout(step, 1200);
    child.register(() => window.clearTimeout(timer));
  };
  wait();
}

// The family tree in a tab of its own.
class TreeView extends ItemView {
  constructor(leaf, plugin) {
    super(leaf);
    this.plugin = plugin;
  }

  getViewType() { return VIEW; }
  getDisplayText() { return "Дерево"; }
  getIcon() { return ICON; }
  getState() { return { id: this.id }; }

  async setState(state, result) {
    this.id = state.id || this.plugin.root();
    this.contentEl.addClass("chyi-ty-tree-view");
    this.plugin.closeTree(this.tree);
    this.contentEl.empty();
    this.tree = this.plugin.showTree(this.contentEl.createDiv(), this.id, "tab", (id) => { this.id = id; });
    await super.setState(state, result);
  }

  async onClose() {
    this.plugin.closeTree(this.tree);
  }
}

module.exports = class ChyiTyTimeline extends Plugin {
  async loadModule(file) {
    const module = { exports: {} };
    new Function("module", await this.app.vault.adapter.read(`${this.manifest.dir}/${file}`))(module);
    return module.exports;
  }

  async onload() {
    const { expand } = await this.loadModule("history.js");
    await this.loadTree();

    this.registerMarkdownCodeBlockProcessor("life", async (source, el, context) => {
      const { events } = JSON.parse(await this.app.vault.adapter.read("data/history.json"));
      const child = new MarkdownRenderChild(el);
      context.addChild(child);
      const block = "```chronos\n" + expand(source, events) + "\n```";
      await MarkdownRenderer.render(this.app, block, el, context.sourcePath, child);
      reveal(el, child);
    });
  }

  async loadTree() {
    this.kin = await this.loadModule("tree.js");
    this.settings = JSON.parse(await this.app.vault.adapter.read("chyi-ty.json"));
    this.trees = new Set();
    this.registerView(VIEW, (leaf) => new TreeView(leaf, this));

    // ```family``` shows the person of the page; on other pages, or with "root" inside, the root person.
    this.registerMarkdownCodeBlockProcessor("family", (source, el, context) => {
      const child = new MarkdownRenderChild(el);
      const tree = this.showTree(el, source.trim() === "root" ? this.root() : this.personOf(context.sourcePath), false);
      child.register(() => this.closeTree(tree));
      context.addChild(child);
    });

    this.addRibbonIcon(ICON, "Родинне дерево", () => this.openTree(this.app.workspace.getActiveFile()));
    this.addCommand({ id: "open-tree", name: "Родинне дерево", callback: () => this.openTree(this.app.workspace.getActiveFile()) });
    // A button in the header of every person's page.
    const buttons = new WeakSet();
    const addButtons = () => this.app.workspace.iterateAllLeaves(({ view }) => {
      if (!(view instanceof MarkdownView) || buttons.has(view)) return;
      buttons.add(view);
      const button = view.addAction(ICON, "Показати в дереві", () => this.openTree(view.file));
      this.register(() => button.remove());
    });
    this.app.workspace.onLayoutReady(addButtons);
    this.registerEvent(this.app.workspace.on("layout-change", addButtons));

    // The pages are indexed a moment after the start, and they change.
    this.registerEvent(this.app.metadataCache.on("resolved", () => {
      const before = this.people;
      this.people = null;
      if (this.trees.size && JSON.stringify([...(before || [])]) !== JSON.stringify([...this.getPeople()])) {
        for (const tree of this.trees) {
          tree.id = tree.id || this.root();
          tree.draw();
        }
      }
    }));
  }

  getPeople() {
    if (this.people) return this.people;
    const people = [];
    for (const file of this.app.vault.getMarkdownFiles()) {
      const page = this.app.metadataCache.getFileCache(file);
      const fm = page && page.frontmatter;
      if (!fm || fm.cr_type !== "person" || !fm.cr_id) continue;
      const portrait = (page.embeds || [])
        .map((embed) => this.app.metadataCache.getFirstLinkpathDest(embed.link, file.path))
        .find((image) => image && image.path.startsWith("Portraits/"));
      people.push({
        id: String(fm.cr_id), other: String(fm.myheritage_id || ""), name: String(fm.name || file.basename),
        sex: fm.sex, born: fm.born, died: fm.died, father: fm.father_id, mother: fm.mother_id,
        spouses: this.kin.list(fm.spouse_id), children: this.kin.list(fm.children_id),
        path: file.path, portrait: portrait && portrait.path,
      });
    }
    this.people = this.kin.index(people);
    return this.people;
  }

  root() {
    const { id } = this.settings.root;
    for (const person of this.getPeople().values()) if (person.id === id || person.other === id) return person.id;
    return null;
  }

  personOf(path) {
    for (const person of this.getPeople().values()) if (person.path === path) return person.id;
    return this.root();
  }

  showTree(el, id, newLeaf, onFocus) {
    const plugin = this;
    const tree = new this.kin.Tree(el, {
      people: () => this.getPeople(),
      get root() { return plugin.root(); },
      open: (person) => this.app.workspace.openLinkText(person.path, "", newLeaf),
      portrait: ({ portrait }) => {
        const file = portrait && this.app.vault.getAbstractFileByPath(portrait);
        return file ? this.app.vault.getResourcePath(file) : null;
      },
    }, id, onFocus);
    this.trees.add(tree);
    return tree;
  }

  closeTree(tree) {
    if (!tree) return;
    tree.destroy();
    this.trees.delete(tree);
  }

  async openTree(file) {
    const leaf = this.app.workspace.getLeavesOfType(VIEW)[0] || this.app.workspace.getLeaf("tab");
    await leaf.setViewState({ type: VIEW, active: true, state: { id: this.personOf(file ? file.path : "") } });
    this.app.workspace.revealLeaf(leaf);
  }
};
