const { Plugin, MarkdownRenderChild, MarkdownRenderer } = require("obsidian");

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
  }
};
