// Does a timeline of a built tree really show? The real Chronos Timeline draws it in a browser with a
// minimal stand-in for Obsidian.
//
//   node tests/timeline/check.js TREE CHRONOS_FOLDER [screenshot.png]
//
// CHRONOS_FOLDER holds main.js and styles.css of a Chronos release. Needs the npm package playwright.
const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright");

const [tree, chronos, screenshot] = process.argv.slice(2);
const read = (...parts) => fs.readFileSync(path.join(...parts), "utf8");
const plugin = path.join(tree, ".obsidian/plugins/chyi-ty-timeline");

// the timeline that starts earliest, it has the most history behind it
function lifeBlock() {
  const found = [];
  for (const name of fs.readdirSync(path.join(tree, "People"))) {
    const m = read(tree, "People", name).match(/```life\n([\s\S]*?)\n```/);
    const first = m && m[1].includes("DEFAULTVIEW") && m[1].match(/^> HISTORY (\d{4})/m);
    if (first) found.push([first[1], m[1]]);
  }
  if (!found.length) throw new Error("no page with a timeline");
  return found.sort()[0][1];
}

// runs in the page: what the two plugins use of Obsidian
function obsidian() {
  const el = HTMLElement.prototype;
  el.createEl = function (tag, o = {}, done) {
    const e = document.createElement(tag);
    if (typeof o === "string") o = { cls: o };
    if (o.cls) e.className = [].concat(o.cls).join(" ");
    if (o.text) e.textContent = o.text;
    for (const k in o.attr || {}) e.setAttribute(k, o.attr[k]);
    this.appendChild(e);
    if (done) done(e);
    return e;
  };
  el.createDiv = function (o, done) { return this.createEl("div", o, done); };
  el.createSpan = function (o, done) { return this.createEl("span", o, done); };
  el.addClass = function (...c) { this.classList.add(...c); };
  el.removeClass = function (...c) { this.classList.remove(...c); };
  el.toggleClass = function (c, on) { this.classList.toggle(c, on); };
  el.hasClass = function (c) { return this.classList.contains(c); };
  el.empty = function () { this.innerHTML = ""; };
  el.setText = function (t) { this.textContent = t; };
  el.setAttr = function (k, v) { this.setAttribute(k, v); };
  el.find = function (s) { return this.querySelector(s); };
  el.findAll = function (s) { return [...this.querySelectorAll(s)]; };
  el.detach = function () { this.remove(); };
  el.setCssProps = function (o) { for (const k in o) this.style.setProperty(k, o[k]); };
  el.setCssStyles = function (o) { Object.assign(this.style, o); };
  Node.prototype.instanceOf = UIEvent.prototype.instanceOf = function (c) { return this instanceof c; };
  window.activeDocument = document;
  window.activeWindow = window;

  // anything else a plugin asks for: a class, a function or an object that does nothing
  const nothing = () => new Proxy(function () {}, {
    get: (t, k) => k === "prototype" ? t.prototype : k === Symbol.toPrimitive ? () => "" : k === "then" ? undefined : nothing(),
    apply: () => nothing(),
    construct: () => nothing(),
  });
  const blocks = {};
  class Plugin {
    constructor(app, manifest) { this.app = app; this.manifest = manifest; }
    registerMarkdownCodeBlockProcessor(language, draw) { blocks[language] = draw; }
    async loadData() { return null; }
    async saveData() {}
  }
  for (const name of ["addCommand", "addSettingTab", "addRibbonIcon", "register", "registerEvent", "registerDomEvent",
    "registerInterval", "registerView", "registerExtensions", "registerEditorExtension", "registerEditorSuggest",
    "registerBasesView", "registerHoverLinkSource", "registerMarkdownPostProcessor", "registerObsidianProtocolHandler"]) {
    Plugin.prototype[name] = () => {};
  }
  class MarkdownRenderChild { constructor(el) { this.containerEl = el; } register() {} }
  const MarkdownRenderer = {
    async render(app, text, el, sourcePath, child) {
      const m = text.match(/^```(\w+)\n([\s\S]*)\n```$/);
      await blocks[m[1]](m[2], el.createDiv(), { sourcePath, addChild() {}, getSectionInfo: () => null });
    },
  };
  const module = new Proxy({ Plugin, MarkdownRenderChild, MarkdownRenderer, Platform: { isDesktop: true, isMobile: false } }, {
    get(known, name) {
      if (!(name in known)) known[name] = function () { this && (this.containerEl = document.createElement("div")); };
      return known[name];
    },
  });

  window.start = async (code, id, files) => {
    const m = { exports: {} };
    new Function("module", "exports", "require", code)(m, m.exports, (name) => name === "obsidian" ? module : nothing());
    const app = {
      workspace: { on() {}, onLayoutReady() {}, getActiveFile: () => null, getLeavesOfType: () => [] },
      metadataCache: { on() {} },
      plugins: { plugins: {}, getPluginFolder: () => ".obsidian/plugins" },
      vault: { on() {}, configDir: ".obsidian", adapter: {
        exists: async (f) => f in files, read: async (f) => files[f] || "{}", write: async () => {}, mkdir: async () => {} } },
    };
    const p = new (m.exports.default || m.exports)(app, { id, dir: `.obsidian/plugins/${id}` });
    await p.onload();
  };
  window.draw = (source) => blocks.life(source, document.getElementById("page"), { sourcePath: "page.md", addChild() {} });
}

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 760, height: 480 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.setContent('<div id="page" style="width: 700px"></div>');
  await page.addStyleTag({ content: read(chronos, "styles.css") });
  await page.evaluate(obsidian);
  await page.evaluate(([code]) => start(code, "chronos", {}), [read(chronos, "main.js")]);
  await page.evaluate(([code, files]) => start(code, "chyi-ty-timeline", files), [read(plugin, "main.js"), {
    ".obsidian/plugins/chyi-ty-timeline/history.js": read(plugin, "history.js"),
    "data/history.json": read(tree, "data/history.json"),
  }]);
  const source = lifeBlock();
  await page.evaluate((s) => draw(s), source);
  let shown = true;
  await page.waitForFunction(() => {
    const t = document.querySelector(".vis-timeline");
    return t && getComputedStyle(t).visibility === "visible" && t.offsetHeight > 100;
  }, null, { timeout: 15000 }).catch(() => { shown = false; });
  const text = await page.evaluate(() => document.getElementById("page").innerText);
  const background = await page.locator(".vis-item.vis-background").count();
  if (screenshot) await page.screenshot({ path: screenshot });
  await browser.close();

  const event = source.split("\n").find((l) => l.startsWith("- [")).replace(/^- \[[^\]]*\] /, "").split(" | ")[0];
  if (!shown) errors.push("the timeline stays hidden");
  if (!text.includes(event)) errors.push(`the event ${JSON.stringify(event)} is not on it`);
  if (!background) errors.push("no historical periods behind it");
  console.log(errors.length ? errors.join("\n") : `the timeline shows, ${background} periods behind it`);
  process.exit(errors.length ? 1 : 0);
})();
