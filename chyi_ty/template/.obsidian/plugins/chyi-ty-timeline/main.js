const { Plugin, MarkdownRenderChild, MarkdownRenderer } = require("obsidian");

// Obsidian loads a plugin without a module folder of its own, so history.js is read and run here.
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
    });
  }
};
