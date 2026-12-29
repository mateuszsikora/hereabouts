// Tests of the scripts in script.blood and map.blood, with a small DOM of our own: `node --test web/*/*_tests.mjs`.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const read = (name) => readFileSync(new URL(name, import.meta.url), "utf8");
const [, SCRIPT] = read("script.blood").match(/const SCRIPT: str = r##"(.*)"##/s);
const [, MAP] = read("map.blood").match(/const MAP: str = r##"(.*)"##/s);
const [, STYLE] = read("style.blood").match(/const STYLE: str = r##"(.*)"##/s);
const [, SETTINGS] = read("../settings.blood").match(/const SETTINGS: str = r##"(.*)"##/s);
const ANSWER = read("../testdata/servers.json");
const [WARNINGS, SERVERS] = read("testdata/servers.html").split("\n");

const escape = (text) =>
  text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

// Only what the script may use. There is no `innerHTML`, so a script that needs it fails.
class Element {
  constructor(page, tag) {
    Object.assign(this, { page, tag, attributes: new Map(), childNodes: [] });
  }
  get children() {
    return this.childNodes.filter((node) => node instanceof Element);
  }
  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }
  getAttribute(name) {
    return this.attributes.get(name) ?? null;
  }
  append(...nodes) {
    this.childNodes.push(...nodes.map((node) => (node instanceof Element ? node : String(node))));
  }
  replaceChildren(...nodes) {
    this.page.changes += 1;
    this.childNodes = [];
    this.append(...nodes);
  }
  cloneNode() {
    const copy = new Element(this.page, this.tag);
    copy.attributes = new Map(this.attributes);
    return copy;
  }
  get inner() {
    return this.childNodes.map((node) => (node instanceof Element ? node.outer : escape(node))).join("");
  }
  get outer() {
    const attributes = [...this.attributes].map(([name, value]) => ` ${name}="${escape(value)}"`);
    return `<${this.tag}${attributes.join("")}>${this.inner}</${this.tag}>`;
  }
  isEqualNode(other) {
    return this.outer === other.outer;
  }
  get textContent() {
    return this.childNodes.map((node) => node.textContent ?? node).join("");
  }
  set textContent(text) {
    this.childNodes = text === "" ? [] : [text];
  }
  get all() {
    return this.childNodes.filter((node) => node instanceof Element).flatMap((node) => [node, ...node.all]);
  }
  contains(node) {
    return node === this || this.all.includes(node);
  }
  querySelectorAll(tag) {
    return this.all.filter((node) => node.tag === tag);
  }
  focus() {
    this.page.document.activeElement = this;
  }
}

const settled = () => new Promise((resolve) => setImmediate(resolve));

// A page with the script in it, a clock that the test moves, and answers that the test gives.
function open({ hidden = false } = {}) {
  const page = { changes: 0, requests: [], timers: new Map(), now: 0 };
  const places = Object.fromEntries(["outdated", "warnings", "servers"].map((id) => [id, new Element(page, "div")]));
  let changed;
  let last = 0;
  page.document = {
    hidden,
    activeElement: new Element(page, "body"),
    createElement: (tag) => new Element(page, tag),
    getElementById: (id) => places[id],
    addEventListener: (name, listener) => {
      assert.equal(name, "visibilitychange");
      changed = listener;
    },
  };
  vm.runInNewContext(SCRIPT, {
    AbortController,
    document: page.document,
    fetch: (path, { signal }) => {
      const request = { path, signal };
      page.requests.push(request);
      return new Promise((resolve, reject) => {
        request.answer = (body, status = 200) =>
          resolve({ ok: status === 200, status, json: async () => JSON.parse(body) });
        request.fail = () => reject(new Error("no connection"));
        signal.addEventListener("abort", () => reject(signal.reason));
      });
    },
    setTimeout: (run, after) => {
      page.timers.set(++last, { run, at: page.now + after });
      return last;
    },
    clearTimeout: (id) => page.timers.delete(id),
  });
  return Object.assign(page, places, {
    async wait(ms) {
      page.now += ms;
      for (const [id, { run, at }] of [...page.timers]) {
        if (at <= page.now && page.timers.delete(id)) run();
      }
      await settled();
    },
    async show(visible) {
      page.document.hidden = !visible;
      changed();
      await settled();
    },
    async answer(...answer) {
      page.requests.at(-1).answer(...answer);
      await settled();
    },
    async fail() {
      page.requests.at(-1).fail();
      await settled();
    },
  });
}

test("the script builds the HTML of the server, and hostile text stays text", async () => {
  const page = open();
  await page.wait(10000);
  assert.equal(page.requests[0].path, "/api/v1/servers");
  await page.answer(ANSWER);
  assert.equal(page.warnings.inner, WARNINGS);
  assert.equal(page.servers.inner, SERVERS);
  assert.equal(page.servers.querySelectorAll("script").length, 0);
  assert.ok(page.servers.querySelectorAll("a").every((link) => /^https?:/.test(link.getAttribute("href"))));
});

test("it asks every 10 seconds, one request at a time", async () => {
  const page = open();
  await page.wait(9999);
  assert.equal(page.requests.length, 0);
  await page.wait(1);
  assert.equal(page.requests.length, 1);
  await page.wait(4000);
  assert.equal(page.requests.length, 1);
  await page.answer(ANSWER);
  await page.wait(10000);
  assert.equal(page.requests.length, 2);
});

test("the same list does not touch the page", async () => {
  const page = open();
  await page.wait(10000);
  await page.answer(ANSWER);
  const { changes } = page;
  await page.wait(10000);
  await page.answer(ANSWER);
  assert.equal(page.requests.length, 2);
  assert.equal(page.changes, changes);
});

test("a new list keeps the focus on the same link", async () => {
  const page = open();
  await page.wait(10000);
  await page.answer(ANSWER);
  const link = page.servers.querySelectorAll("a")[1];
  link.focus();
  await page.wait(10000);
  await page.answer(ANSWER.replace("healthy", "unhealthy"));
  const { activeElement } = page.document;
  assert.notEqual(activeElement, link);
  assert.equal(activeElement.getAttribute("href"), link.getAttribute("href"));
  assert.ok(page.servers.contains(activeElement));
});

test("a new list keeps the focus on the same server when another one has the same link", async () => {
  const page = open();
  const twin = (digit) => ({
    id: digit.repeat(32), name: "raspberrypi", url: "http://dash.example.lan", self: false, status: "available",
    last_seen_seconds: 0, services: [{ name: "notes", urls: ["http://notes.example.lan"], state: "running" }],
  });
  const update = async (servers) => {
    await page.wait(10000);
    await page.answer(JSON.stringify({ servers, warnings: [] }));
  };
  const place = () => page.servers.children.findIndex((section) => section.contains(page.document.activeElement));
  for (const link of [0, 1]) {
    await update([twin("a"), twin("b")]);
    page.servers.children[1].querySelectorAll("a")[link].focus();
    await update([twin("0"), twin("a"), twin("b")]);
    assert.equal(place(), 2);
    assert.equal(page.document.activeElement, page.servers.children[2].querySelectorAll("a")[link]);
    // It is gone, and the same link is still somewhere.
    await update([twin("0"), twin("a")]);
    assert.equal(place(), 0);
  }
});

test("a server appears, dies and comes back without a reload", async () => {
  const page = open();
  const data = JSON.parse(ANSWER);
  const all = data.servers;
  const other = all.at(-2);
  const step = async (servers) => {
    await page.wait(10000);
    await page.answer(JSON.stringify({ servers, warnings: [] }));
    return page.servers.childNodes.find((section) => section.getAttribute("data-id") === other.id);
  };
  const alive = { ...other, status: "available", last_seen_seconds: 3, services: other.services.map((one) => ({ ...one, state: "running" })) };
  assert.equal(await step([all[0]]), undefined);
  assert.equal((await step([all[0], alive])).getAttribute("data-status"), "available");
  const dead = await step([all[0], other]);
  assert.equal(dead.getAttribute("data-status"), "dead");
  assert.match(dead.textContent, /offline, last seen 2 h ago.*unknown/);
  assert.equal(dead.querySelectorAll("a").length, 2);
  const back = await step([all[0], alive]);
  assert.equal(back.getAttribute("data-status"), "available");
  assert.doesNotMatch(back.textContent, /offline|unknown/);
});

test("it stops while the tab is hidden and asks at once when it is shown again", async () => {
  const page = open();
  await page.show(false);
  await page.wait(60000);
  assert.equal(page.requests.length, 0);
  await page.show(true);
  assert.equal(page.requests.length, 1);
  await page.answer(ANSWER);

  // Hidden while a request runs: its answer does not start the clock again.
  await page.wait(10000);
  await page.show(false);
  await page.answer(ANSWER);
  await page.wait(60000);
  assert.equal(page.requests.length, 2);

  const background = open({ hidden: true });
  await background.wait(60000);
  assert.equal(background.requests.length, 0);
});

test("a tab that is shown again does not wait for an old request", async () => {
  const page = open();
  await page.wait(10000);
  await page.show(false);
  await page.show(true);
  assert.equal(page.requests.length, 2);
  assert.ok(page.requests[0].signal.aborted);
  assert.equal(page.outdated.textContent, "");
  await page.answer(ANSWER);
  assert.equal(page.servers.inner, SERVERS);
  await page.wait(10000);
  assert.equal(page.requests.length, 3);
});

test("without an answer the list stays, and the page says that it is not up to date", async () => {
  const failures = [
    (page) => page.fail(),
    (page) => page.answer("", 502),
    (page) => page.answer("<html>"),
    (page) => page.answer("{}"),
    (page) => page.answer('{"warnings": [], "servers": [{"name": "server-a", "services": [{}]}]}'),
    (page) => page.wait(5000),
  ];
  for (const failure of failures) {
    const page = open();
    await page.wait(10000);
    await page.answer(ANSWER);
    await page.wait(10000);
    await failure(page);
    assert.equal(page.outdated.textContent, "This page is not up to date: the dashboard does not answer.");
    assert.equal(page.warnings.inner, WARNINGS);
    assert.equal(page.servers.inner, SERVERS);
    await page.wait(10000);
    await page.answer(ANSWER);
    assert.equal(page.outdated.textContent, "");
  }
});

// The map draws with WebGL, which Node does not have. What it decides before that is tested here.
function openMap({ scripting = true } = {}) {
  const page = { contexts: 0 };
  const root = { dataset: {} };
  const context = vm.createContext({
    document: {
      documentElement: root,
      getElementById: () => null,
      createElement: (tag) => Object.assign(new Element(page, tag), { getContext: () => void (page.contexts += 1) }),
    },
    matchMedia: (query) => ({ matches: query === "(scripting: enabled)" && scripting }),
  });
  vm.runInContext(MAP, context);
  return { ...context, root, page };
}

const server = (name, count, status = "available") => ({
  name,
  status,
  services: Array.from({ length: count }, (_, i) => ({ name: `service-${i}`, state: "healthy" })),
});

test("without WebGL the list gets the whole page", () => {
  const map = openMap();
  assert.equal(map.page.contexts, 1);
  assert.equal(map.root.dataset.map, "none");
});

test("a browser that does not know the query of the style gets no map", () => {
  const map = openMap({ scripting: false });
  assert.equal(map.page.contexts, 0);
  assert.equal(map.root.dataset.map, "none");
  assert.ok(STYLE.includes("@media (scripting: enabled)"));
});

// A map that draws into nothing, on a page whose style comes later than the script, as in WebKit.
function drawMap(titles) {
  const page = { styled: false, uniforms: [], listeners: {} };
  const nothing = () => {};
  class Part extends Element {
    dataset = {};
    style = {};
    classes = new Set();
    classList = {
      add: (name) => this.classes.add(name),
      toggle: (name, on) => (on ? this.classes.add(name) : this.classes.delete(name)),
    };
    addEventListener = nothing;
    prepend = nothing;
    getContext = () => gl;
    getBoundingClientRect = () => ({ width: page.styled ? 5000 : 10, height: 20, right: 0 });
  }
  const gl = new Proxy({}, {
    get: (_, name) => (name === "uniform3fv" ? (_place, colour) => page.uniforms.push(...colour) : () => ({})),
  });
  const part = (tag, ...content) => {
    const made = new Part(page, tag);
    made.append(...content);
    return made;
  };
  const sections = titles.map((title) => {
    const heading = part("h2", title);
    heading.firstChild = { textContent: title };
    return Object.assign(part("section"), {
      dataset: { status: "available" },
      querySelector: (selector) => (selector === "h2" ? heading : null),
    });
  });
  const list = Object.assign(part("div"), { querySelectorAll: () => sections });
  const root = part("html");
  class Observer {
    observe = nothing;
  }
  vm.runInNewContext(MAP, {
    document: {
      documentElement: root,
      body: part("body"),
      fonts: { ready: Promise.resolve() },
      getElementById: (id) => (id === "servers" ? list : null),
      createElement: (tag) => {
        const made = part(tag);
        if (tag === "span") (page.signs ??= []).push(made);
        return made;
      },
      addEventListener: nothing,
    },
    matchMedia: () => ({ matches: true, addEventListener: nothing }),
    getComputedStyle: () => ({
      getPropertyValue: () => (page.styled ? " #102030" : ""),
      bottom: page.styled ? "30px" : "auto",
    }),
    addEventListener: (name, listener) => (page.listeners[name] = listener),
    requestAnimationFrame: (run) => (page.draw = run),
    performance: { now: () => 0 },
    devicePixelRatio: 1,
    ResizeObserver: Observer,
    MutationObserver: Observer,
  });
  assert.equal(root.dataset.map, undefined);
  return page;
}

test("the map reads the style again when that comes after the script", async () => {
  const page = drawMap(["cellar", "garage"]);
  await settled();
  page.styled = true;
  page.signs = [];
  page.uniforms = [];
  page.listeners.load();
  await settled();
  page.draw(1000);
  assert.ok(page.uniforms.length > 0);
  assert.ok(page.uniforms.every(Number.isFinite), "the colours");
  // Two names of 5000 pixels do not have room next to each other.
  assert.equal(page.signs.filter(({ classes }) => classes.has("shown")).length, 1, "the sizes of the names");
});

test("a very long list does not take for ever", () => {
  let steps = 0;
  const points = Array.from({ length: 1000 }, (_, i) => ({ x: i, z: 0 }));
  openMap().spread(points, () => (steps += 1), () => {});
  assert.ok(steps < 3e6, `${steps} steps`);
});

test("all scripts fit into one page", () => {
  // In one page they share the names at the top level, so one that is there twice is an error.
  assert.doesNotThrow(() => new vm.Script(`${SETTINGS}\n${SCRIPT}\n${MAP}`));
});

test("the same servers always give the same islands", () => {
  const servers = [server("server-a", 9), server("server-b", 3), server("<b>", 1)];
  const [first, second] = [openMap(), openMap()].map((map) => JSON.stringify(map.layIslands(servers)));
  assert.equal(first, second);
});

test("islands are apart, and every light is on dry land", () => {
  const map = openMap();
  for (const counts of [[0], [1], [40], [9, 6, 3, 4], [6, 10, 14, 18, 22, 26], Array(12).fill(5)]) {
    const islands = map.layIslands(counts.map((count, i) => server(`server-${i}`, count)));
    for (const [i, one] of islands.entries()) {
      assert.equal(one.lights.length, counts[i]);
      for (const other of islands.slice(i + 1)) {
        assert.ok(Math.hypot(one.x - other.x, one.z - other.z) > one.radius + other.radius);
      }
      for (const light of one.lights) assert.ok(map.heightAt(light.x, light.z, islands)[0] > 0, `${counts}: ${light.service.name}`);
    }
  }
});

test("nothing breaks the land: no servers, equal names, strange states", () => {
  const map = openMap();
  assert.ok(map.heightAt(0, 0, map.layIslands([]))[0] < 0);
  assert.ok(map.reach([]) > 0);
  const twins = map.layIslands([server("raspberrypi", 2), server("raspberrypi", 2)]);
  assert.ok(Math.hypot(twins[0].x - twins[1].x, twins[0].z - twins[1].z) > twins[0].radius + twins[1].radius);
  for (const state of ["stopped", "unknown", "", "constructor", "__proto__"]) assert.equal(map.lightKind(state), 3);
  assert.ok(Number.isFinite(map.heightAt(0, 0, map.layIslands([server("server-a", 1, "constructor")]))[1]));
});

test("no sign of a server covers another one, and an address goes before a name", () => {
  const { placeSigns } = openMap();
  const sign = (x, y = 100) => ({ x, y, short: [100, 24], full: [200, 40] });
  const sizes = (...signs) => Array.from(placeSigns(signs), (one) => one?.size);
  assert.deepEqual(sizes(sign(0)), ["full"]);
  assert.deepEqual(sizes(sign(0), sign(300)), ["full", "full"]);
  // Room for one address, and for none.
  assert.deepEqual(sizes(sign(0), sign(180)), ["full", "short"]);
  assert.deepEqual(sizes(sign(0), sign(120)), ["short", "short"]);
  // Both would have one name, and the first one keeps it. The third has room because the second is gone.
  assert.deepEqual(sizes(sign(0), sign(80)), ["full", undefined]);
  assert.deepEqual(sizes(sign(0), sign(80), sign(160)), ["full", undefined, "short"]);
  // Above each other.
  assert.deepEqual(sizes(sign(0), sign(0, 130)), ["full", "short"]);
});

test("the map finds each of its colours in the style, by day and by night", () => {
  const [, names] = MAP.match(/const COLOURS = \[(.*?)\]/);
  for (const [name] of names.matchAll(/\w+/g)) {
    assert.equal([...STYLE.matchAll(new RegExp(`--${name}: #[0-9a-f]{6};`, "g"))].length, 3, name);
  }
});
