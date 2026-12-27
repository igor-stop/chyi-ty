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

// A part of the tree: cards, lines and how far each row reaches. Its own person stands at x = 0.
class Part {
  constructor() {
    Object.assign(this, { cards: [], lines: [], rows: new Map() });
  }

  reserve(row, from, to) {
    const [min, max] = this.rows.get(row) || [Infinity, -Infinity];
    this.rows.set(row, [Math.min(min, from), Math.max(max, to)]);
  }

  put(id, row, role) {
    this.cards.push({ id, x: 0, row, role });
    this.reserve(row, -CARD.w / 2, CARD.w / 2);
    return this;
  }

  // How far to the right another part has to move to stand to the right of this one.
  room(other) {
    let shift = -Infinity;
    for (const [row, [min]] of other.rows) {
      if (this.rows.has(row)) shift = Math.max(shift, this.rows.get(row)[1] + CARD.gapX - min);
    }
    return shift;
  }

  add(other, dx) {
    for (const card of other.cards) this.cards.push({ ...card, x: card.x + dx });
    for (const points of other.lines) this.lines.push(points.map(([x, y]) => [x + dx, y]));
    for (const [row, [min, max]] of other.rows) this.reserve(row, min + dx, max + dx);
  }
}

// Places the cards around one person: ancestors above, brothers and sisters to the left,
// spouses to the right, descendants below. `opened` holds what the reader has opened besides that:
// "siblings ID", "family ID" (spouses and children) and "parents ID".
// Returns { cards, lines, width, height, focus }.
function layout(all, focusId, up, down, opened = new Set()) {
  const { w, h, gapX, gapY } = CARD;
  const step = h + gapY;
  const beside = w + gapX;
  const top = (row) => row * step;
  const isOpen = (what, id) => opened.has(`${what} ${id}`);

  // the person and the descendants
  const downwards = (id, row, depth, role, withSpouses = isOpen("family", id)) => {
    const part = new Part().put(id, row, role);
    if (depth > 0 || isOpen("family", id)) {
      const children = new Part();
      const at = [];
      for (const child of all.get(id).children) {
        const next = downwards(child, row + 1, depth - 1, "descendant");
        const x = at.length ? children.room(next) : 0;
        children.add(next, x);
        at.push(x);
      }
      const middle = at.length ? (at[0] + at[at.length - 1]) / 2 : 0;
      part.add(children, -middle);
      const bar = top(row + 1) - gapY / 2;
      for (const x of at) part.lines.push([[0, top(row) + h], [0, bar], [x - middle, bar], [x - middle, top(row + 1)]]);
    }
    if (withSpouses) {
      all.get(id).spouses.forEach((spouse, i) => {
        part.add(new Part().put(spouse, row, "spouse"), (i + 1) * beside);
        part.lines.push([[w / 2 + i * beside, top(row) + h / 2], [w / 2 + i * beside + gapX, top(row) + h / 2]]);
      });
    }
    return part;
  };

  // Adds the brothers and sisters on one side (-1 left, 1 right), each with an opened family.
  const siblings = (part, id, row, side) => {
    const person = all.get(id);
    const ids = side < 0 ? [...person.siblings].reverse() : person.siblings;
    for (const sibling of ids) {
      const other = all.get(sibling);
      const half = other.father !== person.father || other.mother !== person.mother;
      const next = downwards(sibling, row, 0, half ? "half" : "sibling");
      const x = side < 0 ? -next.room(part) : part.room(next);
      part.add(next, x);
      part.lines.push([[x, top(row)], [x, top(row) - gapY / 2], [0, top(row) - gapY / 2], [0, top(row)]]);
    }
  };

  // Puts the parents, with all that is above and beside them, over a part whose person is `id`.
  const parents = (part, id, row, depth) => {
    if (depth <= 0 && !isOpen("parents", id)) return;
    const person = all.get(id);
    const sides = person.parents.map((parent) => (parent === person.mother ? 1 : -1));
    const above = person.parents.map((parent, i) => {
      const next = new Part().put(parent, row - 1, "ancestor");
      next.reserve(row, 0, 0); // the line down to the child
      if (isOpen("siblings", parent)) siblings(next, parent, row - 1, sides[i]);
      parents(next, parent, row - 1, depth - 1);
      return next;
    });
    const out = above.map((next, i) => Math.max(0, sides[i] < 0 ? next.room(part) : part.room(next)));
    if (above.length === 2) {
      const apart = Math.max(beside / 2, ...out, above[0].room(above[1]) / 2);
      out.fill(apart);
    } else if (above.length && out[0] <= beside / 2 + 1) {
      // The person itself is below, not beside: a lone parent stands right above when nothing is in the way.
      const free = [...above[0].rows].every(([r, [min, max]]) => r < row || (r === row && min === 0 && max === 0));
      if (free) out[0] = 0;
    }
    const bar = top(row) - gapY / 2;
    above.forEach((next, i) => {
      const x = sides[i] * out[i];
      part.add(next, x);
      part.lines.push([[x, top(row - 1) + h], [x, bar], [0, bar], [0, top(row)]]);
    });
  };

  const tree = downwards(focusId, 0, down, "focus", false);
  // The parents of a spouse may be opened too, so spouses come after everything on their left.
  const spouses = all.get(focusId).spouses.map((id) => {
    const part = new Part().put(id, 0, "spouse");
    if (isOpen("siblings", id)) siblings(part, id, 0, 1);
    parents(part, id, 0, 0);
    return part;
  });
  if (up > 0) siblings(tree, focusId, 0, -1);
  parents(tree, focusId, 0, up);
  let last = 0;
  for (const part of spouses) {
    const x = tree.room(part);
    tree.add(part, x);
    tree.lines.push([[last + w / 2, h / 2], [x - w / 2, h / 2]]);
    last = x;
  }

  const left = Math.min(...tree.cards.map((c) => c.x)) - w / 2;
  const first = Math.min(...tree.cards.map((c) => c.row));
  const cards = tree.cards.map((c) => ({ id: c.id, role: c.role, x: c.x - w / 2 - left, y: top(c.row - first) }));
  return {
    cards,
    lines: tree.lines.map((points) => points.map(([x, y]) => [x - left, y - top(first)])),
    width: Math.max(...cards.map((c) => c.x)) + w,
    height: Math.max(...cards.map((c) => c.y)) + h,
    focus: { x: -left, y: h / 2 - top(first) },
  };
}

// host: { people() -> index, root, open(person), portrait(person) -> url or null }
class Tree {
  constructor(el, host, id, onFocus = () => {}) {
    Object.assign(this, { el, host, id, onFocus, up: 3, down: 2, past: [], opened: new Set() });
    el.classList.add("chyi-ty-tree");
    this.bar = this.make("div", "chyi-ty-tree-bar", el);
    this.window = this.make("div", "chyi-ty-tree-window", el);
    this.canvas = this.make("div", "chyi-ty-tree-canvas", this.window);
    this.back = this.button("←", "Назад", () => this.past.length && this.focus(this.past.pop(), false));
    this.button("⌂", "До головної людини дерева", () => {
      this.opened.clear();
      if (this.id === host.root) this.draw();
      else this.focus(host.root);
    });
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

  // Opens or closes relatives of one card, which stays where it is on the screen.
  toggle(what, { id, x, y }) {
    const key = `${what} ${id}`;
    if (!this.opened.delete(key)) this.opened.add(key);
    const screen = [this.x + x * this.scale, this.y + y * this.scale];
    this.draw(false);
    const now = this.plan.cards.filter((c) => c.id === id)
      .sort((a, b) => Math.hypot(a.x - x, a.y - y) - Math.hypot(b.x - x, b.y - y))[0];
    if (!now) return;
    this.x = screen[0] - now.x * this.scale;
    this.y = screen[1] - now.y * this.scale;
    this.move();
  }

  draw(fit = true) {
    const all = this.host.people();
    this.canvas.replaceChildren();
    this.back.disabled = !this.past.length;
    if (!all.has(this.id)) {
      this.plan = null;
      this.make("p", "chyi-ty-tree-empty", this.canvas, "Людину не знайдено.");
      return;
    }
    this.plan = layout(all, this.id, this.up, this.down, this.opened);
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
    if (fit) this.fit(0.5);
  }

  card(person, place, shown) {
    const { x, y, role } = place;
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
    // Relatives that are not shown yet, and those opened before.
    const more = (what, side, sign, title, ids) => {
      const open = this.opened.has(`${what} ${person.id}`);
      const hidden = ids.filter((id) => !shown.has(id)).length;
      if (!open && !hidden) return;
      const button = this.button(open ? "−" : sign || `+${hidden}`, `${open ? "Сховати" : "Показати"} ${title}`, (event) => {
        event.stopPropagation();
        this.toggle(what, place);
      }, el);
      button.className = `chyi-ty-tree-more is-${side}`;
    };
    const { spouses } = this.host.people().get(this.id);
    const beside = role === "spouse" && spouses.includes(person.id) && y === this.plan.focus.y - CARD.h / 2;
    const isMother = [...shown].some((id) => this.host.people().get(id).mother === person.id);
    const side = beside || isMother ? "right" : "left";
    if (role === "ancestor" || beside) {
      more("siblings", side, "", "братів і сестер", person.siblings);
      more("parents", "up", "▲", "батьків", person.parents);
    }
    if (["sibling", "half", "descendant"].includes(role)) {
      more("family", "down", "▼", "сімʼю", [...person.spouses, ...person.children]);
    }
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
