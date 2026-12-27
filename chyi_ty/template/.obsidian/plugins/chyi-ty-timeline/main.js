const { MarkdownRenderChild, MarkdownRenderer, MarkdownView, Notice, Plugin, WorkspaceLeaf } = require("obsidian");

const CHARTED = "charted-roots";
const CHARTED_VIEW = "canvas-roots-family-chart";

// Obsidian loads a plugin without a module folder of its own, so history.js is read and run here.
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

module.exports = class ChyiTyTimeline extends Plugin {
  async onload() {
    const module = { exports: {} };
    new Function("module", await this.app.vault.adapter.read(`${this.manifest.dir}/history.js`))(module);
    const { expand } = module.exports;

    this.registerMarkdownCodeBlockProcessor("life", async (source, el, context) => {
      const { events } = JSON.parse(await this.app.vault.adapter.read("data/history.json"));
      const child = new MarkdownRenderChild(el);
      context.addChild(child);
      const block = "```chronos\n" + expand(source, events) + "\n```";
      await MarkdownRenderer.render(this.app, block, el, context.sourcePath, child);
      reveal(el, child);
    });
    await this.loadChart();
  }

  // The family tree is drawn by the plugin Charted Roots, which can only show it in a tab of its own.
  // Here it gets into a page as a ```charted-roots``` block, and a button at the top of every page opens it.
  async loadChart() {
    const { root } = JSON.parse(await this.app.vault.adapter.read("chyi-ty.json"));
    this.rootId = root && root.id;

    this.registerMarkdownCodeBlockProcessor(CHARTED, (source, el, context) => this.addChart(el, context));

    // On the page of a person the chart stands under the block "Родина", without a word about it in the file.
    this.registerMarkdownPostProcessor((el, context) => {
      const page = this.app.metadataCache.getCache(context.sourcePath);
      if (!page || !page.frontmatter || page.frontmatter.cr_type !== "person") return;
      const title = el.querySelector('.callout[data-callout="info"] .callout-title-inner');
      if (!title || title.textContent.trim() !== "Родина") return;
      const chart = el.createDiv({ cls: "is-person" });
      // While a page is edited, a click on the block above opens its text. A click on the chart should not.
      for (const event of ["mousedown", "click"]) chart.addEventListener(event, (e) => e.stopPropagation());
      this.addChart(chart, context);
    });

    const buttons = new WeakSet();
    const addButtons = () => this.app.workspace.iterateAllLeaves(({ view }) => {
      if (!(view instanceof MarkdownView) || buttons.has(view)) return;
      buttons.add(view);
      const button = view.addAction("git-fork", "Показати в дереві", () => this.openChart(view.file));
      this.register(() => button.remove());
    });
    this.app.workspace.onLayoutReady(addButtons);
    this.registerEvent(this.app.workspace.on("layout-change", addButtons));
  }

  // Draws the chart when it comes into sight, and not in a preview of a link or in another page.
  addChart(el, context) {
    const child = new MarkdownRenderChild(el);
    context.addChild(child);
    el.addClass("chyi-ty-charted");
    const seen = new IntersectionObserver((entries) => {
      if (!entries.some((entry) => entry.isIntersecting)) return;
      seen.disconnect();
      if (el.closest(".hover-popover, .markdown-embed")) el.remove();
      else this.showChart(el, child, context.sourcePath);
    }, { rootMargin: "200px" });
    child.register(() => seen.disconnect());
    this.app.workspace.onLayoutReady(() => seen.observe(el));
  }

  // The view of Charted Roots gets a leaf that stands in the page and not among the tabs.
  async showChart(el, child, path) {
    if (!this.app.plugins.plugins[CHARTED]) {
      el.addClass("is-missing");
      el.setText("Щоб побачити дерево, встанови й увімкни плагін Charted Roots.");
      return;
    }
    const leaf = new WorkspaceLeaf(this.app);
    child.register(() => {
      leaf.detach();
      leaf.containerEl.remove();
    });
    el.appendChild(leaf.containerEl);
    await leaf.setViewState({
      type: CHARTED_VIEW,
      state: { rootPersonId: this.personOf(path), ancestryDepth: el.hasClass("is-person") ? 2 : 3, progenyDepth: 2 },
    });
    // The chart keeps its size when the window changes, so it is fitted again.
    let width = el.clientWidth;
    let timer;
    const resize = new ResizeObserver(() => {
      if (!el.clientWidth || el.clientWidth === width) return;
      width = el.clientWidth;
      window.clearTimeout(timer);
      timer = window.setTimeout(() => leaf.view.fitToView && leaf.view.fitToView(), 300);
    });
    resize.observe(el);
    child.register(() => {
      resize.disconnect();
      window.clearTimeout(timer);
    });
  }

  openChart(file) {
    const charted = this.app.plugins.plugins[CHARTED];
    if (charted) charted.activateFamilyChartView(this.personOf(file ? file.path : ""));
    else new Notice("Щоб побачити дерево, встанови й увімкни плагін Charted Roots.");
  }

  // cr_id of the person of a page; on other pages, of the person the tree is built for
  personOf(path) {
    const properties = (file) => (this.app.metadataCache.getFileCache(file) || {}).frontmatter || {};
    const files = this.app.vault.getMarkdownFiles();
    const page = files.find((file) => file.path === path);
    if (page && properties(page).cr_type === "person") return String(properties(page).cr_id);
    for (const file of files) {
      const { cr_id: id, myheritage_id: other } = properties(file);
      if (id && (id === this.rootId || other === this.rootId)) return String(id);
    }
    return undefined;
  }
};
