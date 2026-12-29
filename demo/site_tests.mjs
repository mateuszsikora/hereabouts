// Tests of the site as it is published: `node --test demo/*_tests.mjs`. They build it, so they need Blood
// and `wasm-ld`.
import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, posix } from "node:path";
import { after, before, test } from "node:test";
import { ask, relativeHtml } from "./backend.mjs";
import { build } from "./build.mjs";
import { start, TRIES } from "./loader.mjs";

let site;
let module;
let designs;
const text = ({ body }) => new TextDecoder().decode(body);

before(async () => {
  site = mkdtempSync(join(tmpdir(), "hereabouts-demo-"));
  await build(site);
  module = await WebAssembly.compile(readFileSync(join(site, "demo.wasm")));
  designs = JSON.parse(text(await ask(module, { path: "/designs" })));
});
after(() => rmSync(site, { recursive: true, force: true }));

/** Every address in a file of the site that a browser would load or go to. */
function addresses(name, content) {
  if (name.endsWith(".css")) return [...content.matchAll(/url\(["']?([^"')]+)/g)].map(([, address]) => address);
  if (name.endsWith(".js")) return [...content.matchAll(/"((?:\.\/)?[\w-]+\.(?:css|js|wasm))"/g)].map(([, address]) => address);
  if (name.endsWith(".html")) return [...content.matchAll(/\b(?:href|src|action)="([^"]*)"/g)].map(([, address]) => address);
  return [];
}

test("no address leads outside the site, and every file that is named exists", async () => {
  assert.ok(designs.length > 1);
  const read = (name) => [name, readFileSync(join(site, name), "utf8")];
  const pages = ["index.html", "dashboard.html", "loader.js"].map(read);
  for (const design of designs) {
    const page = relativeHtml(text(await ask(module, { path: "/", design, visit_ms: 60_000 })));
    assert.ok(page.includes(`designs/${design}/`), `${design} is not the design of its own page`);
    // The loader puts its list of addresses after the form, and an address into the field.
    for (const id of ["add", "address"]) assert.ok(page.includes(` id="${id}"`), `${design} has no ${id}`);
    pages.push([`${design}.html`, page]);
  }
  const styles = readdirSync(site, { recursive: true }).filter((name) => name.endsWith(".css"));
  assert.ok(styles.length > designs.length);
  pages.push(...styles.map(read));

  let files = 0;
  for (const [name, content] of pages) {
    for (const address of addresses(name, content)) {
      assert.ok(!address.startsWith("/"), `${name} names ${address}`);
      // The forms are for the loader. The links with a host go to services, or to the repository.
      if (["peers", "settings"].includes(address) || /^(#|(https?|data):)/.test(address)) continue;
      const path = posix.join(posix.dirname(name), address);
      assert.ok(!path.startsWith(".."), `${name} names ${address}`);
      assert.ok(existsSync(join(site, path)), `${name} names ${address}, which does not exist`);
      files += 1;
    }
  }
  assert.ok(files > 2 * designs.length);
});

test("a script names no file from the root of the host, except for fetch", () => {
  const scripts = readdirSync(site, { recursive: true }).filter((name) => name.endsWith(".js"));
  assert.ok(scripts.length > designs.length);
  for (const name of scripts) {
    const script = readFileSync(join(site, name), "utf8");
    // The loader answers `fetch`. Nobody makes an address in `import` or `new Worker` relative.
    for (const [, call, address] of script.matchAll(/(\bfetch\(\s*)?["'`](\/(?:designs\/[^"'`]*|settings\.js))["'`]/g)) {
      assert.ok(call, `${name} names ${address}`);
    }
  }
});

test("the pages of the demo load nothing from another host", () => {
  for (const name of ["index.html", "dashboard.html"]) {
    const page = readFileSync(join(site, name), "utf8");
    for (const [, address] of page.matchAll(/<(?:link|script|iframe|img)\b[^>]*\b(?:href|src)="([^"]*)"/g)) {
      assert.doesNotMatch(address, /^(https?:)?\/\//);
    }
  }
});

test("a font comes with its licence", () => {
  const names = readdirSync(join(site, "designs"), { recursive: true });
  for (const font of names.filter((name) => name.endsWith(".woff2"))) {
    assert.ok(names.includes(join(font, "..", "font-license.txt")), font);
  }
});

test("every address to try does what its hint says", async () => {
  const codes = [];
  for (const [address] of TRIES) {
    const { status, location } = await ask(module, { method: "POST", path: "/peers", body: String(new URLSearchParams({ address })) });
    assert.equal(status, 303);
    codes.push(location.replace("/?add=", ""));
  }
  assert.deepEqual(codes, ["added", "self", "https", "not-a-dashboard", "unreachable", "invalid"]);
});

test("a refresh takes under 100 ms, also at the slowest point", async (t) => {
  const added = [{ address: TRIES[0][0], at_ms: 0 }];
  const times = [];
  // The replay is the longest at the end of a cycle, and longer with one more server.
  for (let i = 0; i < 25; i += 1) {
    const began = performance.now();
    const answer = await ask(module, { path: "/api/v1/servers", visit_ms: 149_999, added });
    times.push(performance.now() - began);
    assert.equal(JSON.parse(text(answer)).servers.length, 5);
  }
  // The best one: the others say what else the computer had to do.
  const best = Math.min(...times);
  t.diagnostic(`${best.toFixed(1)} ms`);
  assert.ok(best < 100, `${best} ms`);
});

test("what the module cannot read is an error and not an answer", async () => {
  await assert.rejects(ask(module, {}), /the module ended with 1/);
  assert.equal((await ask(module, { path: "/healthz" })).status, 404);
});

// The loader, with a small page of our own around it and the real module.

const BASE = "https://demo.example/hereabouts/";

/** A browser that goes to other pages, and keeps what the loader stores. */
class Browser {
  now = 1_000_000;
  stores = { sessionStorage: new Map(), localStorage: new Map() };
  went = [];
  keeps = true;
  // The page with the bar, around the frame of the dashboard.
  bar = { body: {}, link: {} };
  frame = { ownerDocument: this.bar };
  wasm = () => new Response(readFileSync(join(site, "demo.wasm")));

  async open(search = "") {
    this.written = "";
    this.listeners = {};
    this.timers = [];
    this.asked = [];
    this.frameFocused = false;
    const made = (tag) => {
      const element = { tag, attributes: {}, children: [], listeners: {} };
      element.setAttribute = (name, value) => (element.attributes[name] = value);
      element.append = (...children) => element.children.push(...children);
      element.addEventListener = (name, listener) => (element.listeners[name] = listener);
      return element;
    };
    this.field = { value: "", focus: () => (this.focused = true) };
    this.root = { dataset: {} };
    this.head = made("head");
    this.body = made("body");
    const storage = (name) => ({
      getItem: (key) => this.stores[name].get(key) ?? null,
      setItem: (key, value) => {
        if (!this.keeps) throw new Error("no storage");
        this.stores[name].set(key, value);
      },
    });
    const document = {
      documentElement: this.root,
      head: this.head,
      body: this.body,
      open: () => (this.listeners = {}),
      write: (html) => (this.written += html),
      close: () => {},
      createElement: made,
      getElementById: (id) => (id === "address" ? this.field : { after: (element) => (this.tries = element) }),
      addEventListener: (name, listener) => (this.listeners[name] = listener),
    };
    const location = new URL(`${BASE}dashboard.html${search}`);
    location.assign = (address) => this.went.push(address);
    this.window = {
      document,
      location,
      sessionStorage: storage("sessionStorage"),
      localStorage: storage("localStorage"),
      Date: { now: () => this.now },
      FormData: class {
        constructor(form) {
          return form.fields;
        }
      },
      setTimeout: (run) => this.timers.push(run),
      clearTimeout: () => {},
      focus: () => (this.frameFocused = true),
      frameElement: this.frame,
      console: { error: (error) => (this.error = error) },
      fetch: async (address) => {
        this.asked.push(address);
        return address === "demo.wasm" ? this.wasm() : new Response("file");
      },
    };
    await start(this.window);
    return this;
  }
  fetch(...request) {
    return this.window.fetch(...request);
  }
  async servers() {
    return (await (await this.fetch("/api/v1/servers", {})).json()).servers.map(({ name, status }) => `${name} ${status}`).join(", ");
  }
  async submit(action, fields) {
    const event = { target: { getAttribute: () => action, fields }, preventDefault: () => (event.prevented = true) };
    await this.listeners.submit(event);
    return event;
  }
  click(href, { button = 0, defaultPrevented = false, name = "click" } = {}) {
    const link = href && new URL(href, BASE);
    const event = { button, defaultPrevented, prevented: false, target: { closest: () => link }, preventDefault: () => (event.prevented = true) };
    this.listeners[name](event);
    return event.prevented;
  }
  get notice() {
    return this.body.children.find(({ attributes }) => attributes.id === "demo-notice").textContent;
  }
}

const FIRST = "cellar available, garage stale, living-room available, summer-house dead";

test("the dashboard takes the focus, but not from a visitor who is in the bar", async () => {
  const browser = new Browser();
  for (const [active, taken] of [[browser.bar.body, true], [browser.frame, true], [browser.bar.link, false]]) {
    browser.bar.activeElement = active;
    await browser.open();
    assert.equal(browser.frameFocused, taken);
  }
  // Opened without the bar.
  browser.frame = null;
  assert.equal((await browser.open()).error, undefined);
});

test("the page comes from the module and refreshes itself without a server", async () => {
  const browser = await new Browser().open();
  assert.equal(browser.error, undefined);
  assert.match(browser.written, /^<!DOCTYPE html>/);
  assert.ok(browser.written.includes('src="settings.js"') && browser.written.includes("designs/highlands/"));
  const answer = await browser.fetch("/api/v1/servers", {});
  assert.ok(answer.ok);
  assert.equal(await browser.servers(), FIRST);
  browser.now += 60_000;
  assert.equal(await browser.servers(), FIRST.replace("stale", "available").replace("dead", "available"));
  assert.deepEqual(browser.asked, ["demo.wasm"]);
  await browser.fetch("/designs/new/more.js");
  assert.equal(browser.asked.at(-1), "designs/new/more.js");
});

test("a choice stays, and the visit goes on where it was", async () => {
  const browser = await new Browser().open();
  browser.now += 60_000;
  const before = await browser.servers();
  // What `settings.js` takes as saved.
  assert.equal((await browser.fetch("/settings?theme=dark&design=archipelago", { redirect: "manual" })).type, "opaqueredirect");
  await browser.open();
  assert.ok(browser.written.includes('data-theme="dark"') && browser.written.includes("designs/archipelago/"));
  assert.equal(await browser.servers(), before);
  // One alone, and as the form sends it.
  await browser.submit("settings", new URLSearchParams({ theme: "light" }));
  assert.deepEqual(browser.went, ["/hereabouts/dashboard.html"]);
  await browser.open();
  assert.ok(browser.written.includes('data-theme="light"') && browser.written.includes("designs/archipelago/"));
  // Another tab has the choice, but a visit of its own.
  browser.stores.sessionStorage.clear();
  await browser.open();
  assert.ok(browser.written.includes("designs/archipelago/"));
  assert.equal(await browser.servers(), FIRST);
});

test("a choice that cannot be kept is not saved", async () => {
  const browser = new Browser();
  browser.keeps = false;
  await browser.open();
  assert.equal(await browser.servers(), FIRST);
  assert.notEqual((await browser.fetch("/settings?design=archipelago", {})).type, "opaqueredirect");
  await browser.submit("peers", new URLSearchParams({ address: TRIES[0][0] }));
  assert.deepEqual(browser.went, []);
  assert.match(browser.notice, /keeps nothing/);
});

test("the form adds a server, which is there after the page comes again", async () => {
  const browser = await new Browser().open();
  browser.now += 3_000;
  const event = await browser.submit("peers", new URLSearchParams({ address: " Dashboard.Workshop.example.lan" }));
  assert.ok(event.prevented);
  assert.deepEqual(browser.went, ["?add=added"]);
  await browser.open("?add=added");
  assert.ok(browser.written.includes('data-code="added"'));
  assert.equal(await browser.servers(), `${FIRST}, workshop available`);
  browser.now += 24 * 60 * 60 * 1000;
  await browser.open();
  assert.ok((await browser.servers()).endsWith("workshop available"));

  await browser.submit("peers", new URLSearchParams({ address: "my server" }));
  assert.equal(browser.went.at(-1), "?add=invalid");
  assert.equal(JSON.parse(browser.stores.sessionStorage.get("hereabouts-demo")).added.length, 1);
});

test("an address to try goes into the field", async () => {
  const browser = await new Browser().open();
  const list = browser.tries.children.find(({ tag }) => tag === "ul");
  assert.equal(list.children.length, TRIES.length);
  list.children[1].children[0].listeners.click();
  assert.equal(browser.field.value, TRIES[1][0]);
  assert.ok(browser.focused);
});

test("a click on a service stays here and says why", async () => {
  const browser = await new Browser().open();
  assert.ok(browser.click("http://gallery.example.lan/"));
  assert.match(browser.notice, /^gallery\.example\.lan does not exist/);
  browser.timers.at(-1)();
  assert.equal(browser.notice, "");
  assert.ok(browser.click("http://dashboard.garage.example.lan/", { button: 1, name: "auxclick" }));
  assert.match(browser.notice, /garage/);
  // The menu of the right button, a link inside the page, a turned map, and no link.
  assert.ok(!browser.click("http://gallery.example.lan/", { button: 2, name: "auxclick" }));
  assert.ok(!browser.click("#servers"));
  assert.ok(!browser.click("http://gallery.example.lan/", { defaultPrevented: true }));
  assert.ok(!browser.click(null));
});

test("when the module does not load, the page keeps its sentence and shows it at once", async () => {
  for (const wasm of [() => new Response("", { status: 404 }), () => new Response("not a module"), () => Promise.reject(new Error("offline"))]) {
    const browser = new Browser();
    browser.wasm = wasm;
    await browser.open();
    assert.equal(browser.written, "");
    assert.equal(browser.root.dataset.failed, "true");
  }
});
