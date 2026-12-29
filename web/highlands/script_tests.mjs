// Tests of the script in script.blood, with a small DOM of our own: `node --test web/highlands/script_tests.mjs`.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const read = (name) => readFileSync(new URL(name, import.meta.url), "utf8");
const [, SCRIPT] = read("script.blood").match(/const SCRIPT: str = r##"(.*)"##/s);
const ANSWER = read("../testdata/servers.json");
const [WARNINGS, SERVERS] = read("testdata/servers.html").split("\n");

const escape = (text) =>
  text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

// Only what the script may use. There is no `innerHTML`, so a script that needs it fails.
class Element {
  constructor(page, tag) {
    Object.assign(this, { page, tag, attributes: new Map(), childNodes: [] });
  }
  hidden = false;
  value = "";
  get firstChild() {
    const first = this.childNodes[0];
    return typeof first === "string" ? { textContent: first } : first;
  }
  matches(selector) {
    return selector.split(", ").includes(this.tag);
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
  const places = Object.fromEntries(["outdated", "warnings", "servers", "search", "empty", "grid", "list", "refresh",
    "stations", "all", "issues", "count", "problems"].map((id) => [id, new Element(page, "div")]));
  places.search.tag = "input";
  page.controls = ["#refresh", ".bar", ".search"].map((selector) => {
    const control = new Element(page, selector);
    control.hidden = true;
    return control;
  });
  let changed;
  let last = 0;
  page.document = {
    hidden,
    documentElement: { dataset: {} },
    querySelectorAll: (selector) => page.controls.filter((control) => control.matches(selector)),
    activeElement: new Element(page, "body"),
    createElement: (tag) => new Element(page, tag),
    getElementById: (id) => places[id],
    addEventListener: (name, listener) => {
      if (name === "keydown") {
        page.keydown = listener;
        return;
      }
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

test("search and layout survive a refresh, including a change in matching addresses", async () => {
  const page = open();
  page.refresh.onclick();
  await page.answer(ANSWER);
  page.list.onclick();
  page.search.value = " PHOTOS ";
  page.search.oninput();
  const visible = () => page.servers.querySelectorAll("li").filter((item) => !item.hidden);
  assert.equal(visible().length, 1);
  assert.equal(page.empty.hidden, true);
  await page.wait(10000);
  await page.answer(ANSWER.replace("photos", "albums"));
  assert.equal(page.servers.className, "list");
  assert.equal(page.list.getAttribute("aria-pressed"), "true");
  assert.equal(visible().length, 0);
  assert.equal(page.empty.hidden, false);
  page.search.value = "";
  page.search.oninput();
  assert.equal(visible().length, 6);
  assert.equal(page.empty.hidden, true);
});

test("stations filter by server, survive reordering and reset when a server disappears", async () => {
  const page = open();
  const data = JSON.parse(ANSWER);
  data.servers = data.servers.slice(0, 3);
  const other = data.servers[1];
  other.status = "stale";
  other.last_seen_seconds = 1200;
  other.services.push({ name: "notes", state: "running", urls: [] });
  const update = async () => {
    await page.wait(10000);
    await page.answer(JSON.stringify(data));
  };
  await update();
  assert.equal(page.stations.children[0].children[1].textContent, "You are here · 4 services");
  assert.match(page.stations.inner, /&lt;img.*last seen 20 min ago/);
  page.stations.children[1].onclick();
  assert.equal(page.servers.children[0].hidden, true);
  assert.equal(page.problems.textContent, "1");
  page.issues.onclick();
  assert.equal(page.empty.textContent, "No services on " + other.name + " " + other.distinction + " need attention.");
  page.issues.onclick();
  page.search.value = "albums";
  page.search.oninput();
  assert.equal(page.count.textContent, "1");
  assert.ok(page.empty.textContent.includes(other.name));
  page.search.value = "";
  page.search.oninput();
  page.stations.children[1].focus();
  data.servers.reverse();
  await update();
  assert.equal(page.document.activeElement, page.stations.children[1]);
  assert.equal(page.servers.children[2].hidden, true);
  assert.equal(page.servers.children[1].hidden, false);
  data.servers.splice(1, 1);
  await update();
  assert.equal(page.servers.children[1].hidden, false);
  page.issues.onclick();
  assert.equal(page.problems.textContent, "1");
  const visible = page.servers.querySelectorAll("li").filter((item) => !item.hidden);
  assert.equal(visible.length, 1);
  assert.equal(visible[0].getAttribute("data-state"), "stopped");
  page.all.onclick();
  assert.ok(page.servers.children.every((section) => !section.hidden));
});

test("two servers with one name and one address have a station each", async () => {
  const page = open();
  const twin = (digit) => ({
    id: digit.repeat(32), name: "raspberrypi", distinction: `dash.example.lan, ID ${digit.repeat(8)}`, url: "http://dash.example.lan",
    self: false, status: "available", last_seen_seconds: 0, truncated: false, services: [{ name: "notes", urls: [], state: "running" }],
  });
  page.refresh.onclick();
  await page.answer(JSON.stringify({ servers: [twin("a"), twin("b")], warnings: [] }));
  assert.equal(page.stations.children[1].children[1].textContent, "dash.example.lan, ID bbbbbbbb · 1 service");
  page.stations.children[1].onclick();
  assert.deepEqual(page.servers.children.map((section) => section.hidden), [true, false]);
});

test("state search matches prefixes, while names and addresses match substrings", async () => {
  const page = open();
  page.refresh.onclick();
  await page.answer(ANSWER.replace('"running"', '"unhealthy"'));
  for (const [query, state] of [["healthy", "healthy"], ["UNH", "unhealthy"], ["iki", "stopped"], ["hotos", "healthy"]]) {
    page.search.value = query;
    page.search.oninput();
    const visible = page.servers.querySelectorAll("li").filter((item) => !item.hidden);
    assert.deepEqual(visible.map((item) => item.getAttribute("data-state")), [state]);
  }
});

test("controls appear and slash focuses search only outside editable fields", () => {
  const page = open();
  assert.ok(page.controls.every((control) => !control.hidden));
  let prevented = 0;
  const slash = () => page.keydown({ key: "/", preventDefault: () => prevented++ });
  slash();
  assert.equal(page.document.activeElement, page.search);
  assert.equal(prevented, 1);
  for (const tag of ["input", "textarea", "select", "div"]) {
    const field = page.document.createElement(tag);
    field.isContentEditable = tag === "div";
    field.focus();
    slash();
    assert.equal(page.document.activeElement, field);
  }
  assert.equal(prevented, 1);
});

test("a superseded refresh cannot clear the busy state", async () => {
  const page = open();
  page.refresh.onclick();
  page.refresh.onclick();
  await settled();
  assert.equal(page.refresh.getAttribute("aria-busy"), "true");
  await page.answer(ANSWER);
  assert.equal(page.refresh.getAttribute("aria-busy"), "false");
});
