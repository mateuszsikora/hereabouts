// Tests of the script in script.blood, with a small DOM of our own: `node --test web/script_tests.mjs`.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const read = (name) => readFileSync(new URL(name, import.meta.url), "utf8");
const [, SCRIPT] = read("script.blood").match(/const SCRIPT: str = r##"(.*)"##/s);
const ANSWER = read("testdata/servers.json");
const [WARNINGS, SERVERS] = read("testdata/servers.html").split("\n");

const escape = (text) =>
  text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

// Only what the script may use. There is no `innerHTML`, so a script that needs it fails.
class Element {
  constructor(page, tag) {
    Object.assign(this, { page, tag, attributes: new Map(), childNodes: [] });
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
