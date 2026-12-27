// The interactive family tree. It only reads the properties of the pages and never writes to them.
const CARD = { w: 150, h: 64, gapX: 16, gapY: 56 };
const SCALE = { min: 0.25, max: 1.6 };

const list = (value) => (value == null ? [] : Array.isArray(value) ? value : [value]).map(String);

function year(value) {
  const text = String(value || "");
  const found = text.match(/\d{4}/);
  if (!found) return "";
  const prefix = /^ABT/.test(text) ? "бл. " : /^BEF/.test(text) ? "до " : /^AFT/.test(text) ? "після " : "";
  return prefix + found[0];
}

function years(person) {
  const [born, died] = [year(person.born), year(person.died)];
  if (born && died) return `${born} – ${died}`;
  if (born) return `нар. ${born}`;
  return died ? `пом. ${died}` : "";
}

// people: [{ id, name, sex, born, died, father, mother, spouses, children, path, ... }]
function index(people) {
  const all = new Map(people.map((p) => [p.id, { ...p, children: new Set(p.children), spouses: new Set(p.spouses) }]));
  // A relationship may be written on one of the two pages only.
  for (const p of all.values()) {
    for (const parent of [p.father, p.mother]) if (all.has(parent)) all.get(parent).children.add(p.id);
    for (const spouse of p.spouses) if (all.has(spouse)) all.get(spouse).spouses.add(p.id);
  }
  const born = (id) => Number((String(all.get(id).born || "").match(/\d{4}/) || [9999])[0]);
  const known = (ids) => [...ids].filter((id) => all.has(id));
  const byAge = (ids) => known(ids).sort((a, b) => born(a) - born(b));
  for (const p of all.values()) {
    p.children = byAge(p.children);
    p.spouses = known(p.spouses);
    p.parents = known([p.father, p.mother].filter(Boolean));
  }
  for (const p of all.values()) {
    p.siblings = byAge(new Set(p.parents.flatMap((id) => all.get(id).children))).filter((id) => id !== p.id);
  }
  return all;
}

// Places the cards around one person: ancestors above, brothers and sisters to the left,
// spouses to the right, descendants below. Returns { cards, lines, width, height, focus }.
function layout(all, focusId, up, down) {
  const { w, h, gapX, gapY } = CARD;
  const cards = [];
  const lines = [];
  const step = h + gapY;
  const put = (id, x, y, role) => cards.push({ id, x, y, role });

  const span = (id, next, depth) => {
    const ids = depth > 0 ? next(id) : [];
    return Math.max(w, ids.reduce((sum, i) => sum + span(i, next, depth - 1), 0) + gapX * Math.max(0, ids.length - 1));
  };
  const spread = (ids, center, next, depth, place) => {
    const widths = ids.map((id) => span(id, next, depth));
    let x = center - (widths.reduce((a, b) => a + b, 0) + gapX * (ids.length - 1)) / 2;
    return ids.map((id, i) => {
      const middle = x + widths[i] / 2;
      place(id, middle);
      x += widths[i] + gapX;
      return middle;
    });
  };
  const parentsOf = (id) => all.get(id).parents;
  const childrenOf = (id) => all.get(id).children;

  const ancestors = (id, center, y, depth) => {
    if (depth <= 0 || !parentsOf(id).length) return;
    const middles = spread(parentsOf(id), center, parentsOf, depth - 1, (parent, middle) => {
      put(parent, middle - w / 2, y - step, "ancestor");
      ancestors(parent, middle, y - step, depth - 1);
    });
    const bar = y - gapY / 2;
    for (const middle of middles) lines.push([[middle, y - step + h], [middle, bar], [center, bar], [center, y]]);
  };
  const descendants = (id, center, y, depth) => {
    if (depth <= 0 || !childrenOf(id).length) return;
    const middles = spread(childrenOf(id), center, childrenOf, depth - 1, (child, middle) => {
      put(child, middle - w / 2, y + step, "descendant");
      descendants(child, middle, y + step, depth - 1);
    });
    const bar = y + h + gapY / 2;
    for (const middle of middles) lines.push([[center, y + h], [center, bar], [middle, bar], [middle, y + step]]);
  };

  const focus = all.get(focusId);
  put(focusId, -w / 2, 0, "focus");
  ancestors(focusId, 0, 0, up);
  descendants(focusId, 0, 0, down);

  focus.spouses.forEach((id, i) => {
    const x = w / 2 + gapX + i * (w + gapX);
    put(id, x, 0, "spouse");
    lines.push([[x - gapX, h / 2], [x, h / 2]]);
  });
  if (up > 0) {
    [...focus.siblings].reverse().forEach((id, i) => {
      const x = -w / 2 - (i + 1) * (w + gapX);
      const other = all.get(id);
      const half = other.father !== focus.father || other.mother !== focus.mother;
      put(id, x, 0, half ? "half" : "sibling");
      lines.push([[x + w / 2, 0], [x + w / 2, -gapY / 2], [0, -gapY / 2]]);
    });
  }

  const left = Math.min(...cards.map((c) => c.x));
  const top = Math.min(...cards.map((c) => c.y));
  for (const c of cards) { c.x -= left; c.y -= top; }
  return {
    cards,
    lines: lines.map((points) => points.map(([x, y]) => [x - left, y - top])),
    width: Math.max(...cards.map((c) => c.x)) + w,
    height: Math.max(...cards.map((c) => c.y)) + h,
    focus: { x: -left, y: h / 2 - top },
  };
}

// host: { people() -> index, root, open(person), portrait(person) -> url or null }
class Tree {
  constructor(el, host, id, onFocus = () => {}) {
    Object.assign(this, { el, host, id, onFocus, up: 3, down: 2, past: [] });
    el.classList.add("chyi-ty-tree");
    this.bar = this.make("div", "chyi-ty-tree-bar", el);
    this.window = this.make("div", "chyi-ty-tree-window", el);
    this.canvas = this.make("div", "chyi-ty-tree-canvas", this.window);
    this.back = this.button("←", "Назад", () => this.past.length && this.focus(this.past.pop(), false));
    this.button("⌂", "До головної людини дерева", () => this.focus(host.root));
    this.counter("Предки", "up");
    this.counter("Нащадки", "down");
    this.button("−", "Зменшити", () => this.zoom(1 / 1.25));
    this.button("+", "Збільшити", () => this.zoom(1.25));
    this.button("Усе", "Показати все дерево", () => this.fit(SCALE.min));
    this.listen();
    this.draw();
  }

  make(tag, className, parent, text) {
    const el = parent.ownerDocument.createElement(tag);
    if (className) el.className = className;
    if (text) el.textContent = text;
    parent.appendChild(el);
    return el;
  }

  button(text, title, action, parent = this.bar) {
    const el = this.make("button", "", parent, text);
    el.setAttribute("aria-label", title);
    el.addEventListener("click", action);
    return el;
  }

  counter(name, key) {
    const box = this.make("span", "chyi-ty-tree-counter", this.bar);
    const show = (change) => {
      this[key] = Math.min(8, Math.max(0, this[key] + change));
      value.textContent = `${name}: ${this[key]}`;
      if (change) this.draw();
    };
    this.button("−", `${name}: менше поколінь`, () => show(-1), box);
    const value = this.make("span", "", box);
    this.button("+", `${name}: більше поколінь`, () => show(1), box);
    show(0);
  }

  focus(id, remember = true) {
    if (id === this.id || !this.host.people().has(id)) return;
    if (remember) this.past.push(this.id);
    this.id = id;
    this.onFocus(id);
    this.draw();
  }

  draw() {
    const all = this.host.people();
    this.canvas.replaceChildren();
    this.back.disabled = !this.past.length;
    if (!all.has(this.id)) {
      this.plan = null;
      this.make("p", "chyi-ty-tree-empty", this.canvas, "Людину не знайдено.");
      return;
    }
    this.plan = layout(all, this.id, this.up, this.down);
    const { cards, lines, width, height } = this.plan;
    const svg = this.canvas.ownerDocument.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("width", width);
    svg.setAttribute("height", height);
    for (const points of lines) {
      const line = svg.ownerDocument.createElementNS(svg.namespaceURI, "polyline");
      line.setAttribute("points", points.map((p) => p.join(",")).join(" "));
      svg.appendChild(line);
    }
    this.canvas.appendChild(svg);
    const shown = new Set(cards.map((c) => c.id));
    for (const place of cards) this.card(all.get(place.id), place, shown);
    this.fit(0.5);
  }

  card(person, { x, y, role }, shown) {
    const el = this.make("div", `chyi-ty-tree-card is-${role} is-${person.sex || "unknown"}`, this.canvas);
    Object.assign(el.style, { left: `${x}px`, top: `${y}px`, width: `${CARD.w}px`, height: `${CARD.h}px` });
    const url = this.host.portrait(person);
    if (url) this.make("img", "", el).src = url;
    const text = this.make("div", "chyi-ty-tree-text", el);
    this.make("div", "chyi-ty-tree-name", text, person.name);
    this.make("div", "chyi-ty-tree-years", text, years(person));
    el.setAttribute("aria-label", role === "focus" ? "Відкрити сторінку" : `${person.name}: показати в центрі`);
    el.addEventListener("click", () => {
      if (this.moved) return;
      if (role === "focus") this.host.open(person);
      else this.focus(person.id);
    });
    if (role !== "focus") {
      const open = this.button("↗", "Відкрити сторінку", (event) => {
        event.stopPropagation();
        this.host.open(person);
      }, el);
      open.className = "chyi-ty-tree-open";
    }
    // Relatives that do not fit into this view: a click on the card shows them.
    if (person.parents.some((id) => !shown.has(id))) this.make("span", "chyi-ty-tree-more is-up", el, "▲");
    if (person.children.some((id) => !shown.has(id))) this.make("span", "chyi-ty-tree-more is-down", el, "▼");
  }

  fit(least) {
    const { clientWidth, clientHeight } = this.window;
    if (!this.plan || !clientWidth) return;
    const { width, height, focus } = this.plan;
    const margin = 24;
    const scale = Math.min(1, (clientWidth - margin) / width, (clientHeight - margin) / height);
    this.scale = Math.max(least, scale);
    // Everything is centred when it fits, otherwise the person is.
    const at = (size, room, point) => (size * this.scale <= room ? (room - size * this.scale) / 2
      : Math.min(margin / 2, Math.max(room - size * this.scale - margin / 2, room / 2 - point * this.scale)));
    this.x = at(width, clientWidth, focus.x);
    this.y = at(height, clientHeight, focus.y);
    this.move();
  }

  zoom(factor, px = this.window.clientWidth / 2, py = this.window.clientHeight / 2) {
    if (!this.plan) return;
    const scale = Math.min(SCALE.max, Math.max(SCALE.min, this.scale * factor));
    this.x = px - ((px - this.x) * scale) / this.scale;
    this.y = py - ((py - this.y) * scale) / this.scale;
    this.scale = scale;
    this.move();
  }

  move() {
    this.canvas.style.transform = `translate(${this.x}px, ${this.y}px) scale(${this.scale})`;
  }

  listen() {
    let from = null;
    this.window.addEventListener("pointerdown", (e) => {
      this.moved = false;
      if (e.button === 0) from = { x: e.clientX - this.x, y: e.clientY - this.y, startX: e.clientX, startY: e.clientY };
    });
    this.window.addEventListener("pointermove", (e) => {
      if (!from || !e.buttons) { from = null; return; }
      if (!this.moved && Math.hypot(e.clientX - from.startX, e.clientY - from.startY) < 5) return;
      if (!this.moved) this.window.setPointerCapture(e.pointerId);
      this.moved = true;
      this.x = e.clientX - from.x;
      this.y = e.clientY - from.y;
      this.move();
    });
    this.window.addEventListener("pointerup", () => { from = null; });
    // A plain wheel scrolls the page; with Ctrl or Cmd (or a pinch on a touchpad) it zooms the tree.
    this.window.addEventListener("wheel", (e) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      const box = this.window.getBoundingClientRect();
      this.zoom(Math.exp(-e.deltaY / 200), e.clientX - box.left, e.clientY - box.top);
    }, { passive: false });
    this.resize = new ResizeObserver(() => this.fit(0.5));
    this.resize.observe(this.window);
  }

  destroy() {
    this.resize.disconnect();
  }
}

module.exports = { index, layout, list, years, Tree };
