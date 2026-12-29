// Tests of the script in settings.blood, with a small page of our own: `node --test web/*_tests.mjs`.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const source = readFileSync(new URL("settings.blood", import.meta.url), "utf8");
const [, SCRIPT] = source.match(/const SETTINGS: str = r##"(.*)"##/s);
const settled = () => new Promise((resolve) => setImmediate(resolve));

function open({ remembered = {} } = {}) {
  const listeners = {};
  const listen = (place) => (name, listener) => (listeners[`${place} ${name}`] = listener);
  const page = { listeners, requests: [], reloads: 0, focused: "", store: new Map(Object.entries(remembered)), root: { dataset: {} } };
  const radio = (name, value, checked) => ({ name, value, checked, defaultChecked: checked, focus: () => (page.focused = value) });
  page.themes = [radio("theme", "system", true), radio("theme", "dark", false)];
  page.designs = [radio("design", "one", true), radio("design", "two", false)];
  const chosen = (radios) => radios.find((one) => one.checked);
  const form = {
    button: true,
    addEventListener: listen("form"),
    querySelector: (what) =>
      what === "button" ? { remove: () => (form.button = false) } : what === "[name=design]:checked" ? chosen(page.designs) : assert.fail(what),
    querySelectorAll: (what) => (what === "[name=design]" ? page.designs : assert.fail(what)),
  };
  page.form = form;
  page.box = {
    open: false,
    inside: {},
    addEventListener: listen("box"),
    contains: (target) => target === page.box.inside,
    querySelector: (what) => (what === "form" ? form : { focus: () => (page.focused = what) }),
  };
  vm.runInNewContext(SCRIPT, {
    URLSearchParams,
    FormData: class {
      *[Symbol.iterator]() {
        yield ["theme", chosen(page.themes).value];
        yield ["design", chosen(page.designs).value];
      }
    },
    document: { documentElement: page.root, getElementById: () => page.box, addEventListener: listen("document") },
    fetch: (path) => new Promise((resolve, reject) => page.requests.push({ path, answer: resolve, fail: reject })),
    location: { reload: () => (page.reloads += 1) },
    sessionStorage: {
      getItem: (key) => page.store.get(key) ?? null,
      setItem: (key, value) => page.store.set(key, value),
      removeItem: (key) => page.store.delete(key),
    },
  });
  page.choose = async (radios, value) => {
    for (const one of radios) one.checked = one.value === value;
    listeners["form change"]({ target: chosen(radios) });
    await settled();
  };
  return page;
}

test("a theme shows at once and is saved without a reload", async () => {
  const page = open();
  assert.equal(page.form.button, false);
  await page.choose(page.themes, "dark");
  assert.equal(page.root.dataset.theme, "dark");
  assert.equal(page.requests[0].path, "/settings?theme=dark&design=one");
  page.requests[0].answer({ type: "opaqueredirect" });
  await settled();
  assert.equal(page.reloads, 0);
});

test("a design loads the page again, only after it was saved, and the settings stay open", async () => {
  const page = open();
  await page.choose(page.designs, "two");
  assert.equal(page.requests[0].path, "/settings?theme=system&design=two");
  assert.equal(page.reloads, 0);
  page.requests[0].answer({ type: "opaqueredirect" });
  await settled();
  assert.equal(page.reloads, 1);

  const next = open({ remembered: Object.fromEntries(page.store) });
  assert.ok(next.box.open);
  assert.equal(next.focused, "one");
  assert.equal(next.store.size, 0);
  assert.equal(open().box.open, false);
});

test("a design that could not be saved is not chosen", async () => {
  for (const end of [(one) => one.fail(new Error("no connection")), (one) => one.answer({ type: "basic", status: 500 })]) {
    const page = open();
    await page.choose(page.designs, "two");
    end(page.requests[0]);
    await settled();
    assert.equal(page.reloads, 0);
    assert.deepEqual(page.designs.map((one) => one.checked), [true, false]);
  }
});

test("choices are saved one after the other, also after one that failed", async () => {
  const page = open();
  await page.choose(page.themes, "dark");
  await page.choose(page.themes, "system");
  assert.equal(page.requests.length, 1);
  page.requests[0].fail(new Error("no connection"));
  await settled();
  assert.equal(page.requests[1].path, "/settings?theme=system&design=one");
});

test("Escape and a press outside close the settings", () => {
  const page = open();
  page.box.open = true;
  page.listeners["document pointerdown"]({ target: page.box.inside });
  assert.ok(page.box.open);
  page.listeners["document pointerdown"]({ target: {} });
  assert.equal(page.box.open, false);
  page.box.open = true;
  page.listeners["box keydown"]({ key: "Escape" });
  assert.equal(page.box.open, false);
  assert.equal(page.focused, "summary");
});
