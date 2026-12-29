// Puts the dashboard into this page, with the WebAssembly module in place of its server. The scripts of the
// page run as they are. What a server would do for them happens here: `fetch`, the two forms, and what
// the browser remembers.
import { ask, relativeHtml } from "./backend.mjs";

/** The name of what we keep. Other pages of the same host share its storage. */
const KEY = "hereabouts-demo";
const NOTICE_MS = 8000;

/** What somebody can type into the form, each with the rest of a sentence about it. */
export const TRIES = [
  ["dashboard.workshop.example.lan", "is another server"],
  ["dashboard.cellar.example.lan", "is this dashboard itself"],
  ["https://dashboard.workshop.example.lan", "has the wrong scheme"],
  ["gallery.example.lan", "is a service, not a dashboard"],
  ["dashboard.balcony.example.lan", "does not answer"],
  ["my server", "is not an address"],
];

export async function start(window) {
  const { document, location } = window;
  const fetchFile = window.fetch.bind(window);
  try {
    const file = await fetchFile("demo.wasm");
    if (!file.ok) throw new Error(`demo.wasm: status ${file.status}`);
    // Not `compileStreaming`, because some static servers do not know the type of the file.
    const module = await WebAssembly.compile(await file.arrayBuffer());

    const visit = openVisit(window);
    const answer = (request) =>
      ask(module, { ...visit.choice(), visit_ms: visit.now(), added: visit.added(), ...request });
    const page = await answer({ path: "/", query: location.search.slice(1) });
    if (page.status !== 200) throw new Error(`the page: status ${page.status}`);

    window.fetch = (address, options) => answerFetch(window, visit, answer, fetchFile, address, options);
    // Only once per page: a second time the scripts would declare their names again.
    document.open();
    document.write(relativeHtml(new TextDecoder().decode(page.body)));
    document.close();
    const say = addNotes(document, window);
    document.addEventListener("click", (event) => stay(event, location, say));
    document.addEventListener("auxclick", (event) => stay(event, location, say));
    document.addEventListener("submit", (event) => send(event, window, visit, answer, say));
    takeFocus(window);
  } catch (error) {
    // The page still has the sentence for this. Now it does not wait any longer.
    document.documentElement.dataset.failed = "true";
    window.console.error(error);
  }
}

/** The keys of the dashboard work only when its frame has the focus. A visitor who is in the bar stays there. */
function takeFocus(window) {
  const frame = window.frameElement;
  const outside = frame?.ownerDocument;
  if (outside && [outside.body, frame].includes(outside.activeElement)) window.focus();
}

/** What the browser keeps: when the visit began and what was added for this tab, the choice for all. */
function openVisit(window) {
  const read = (storage) => {
    try {
      return JSON.parse(window[storage].getItem(KEY)) ?? {};
    } catch {
      return {};
    }
  };
  // False when the browser keeps nothing for us, for example because cookies are off.
  const keep = (storage, value) => {
    try {
      window[storage].setItem(KEY, JSON.stringify(value));
      return true;
    } catch {
      return false;
    }
  };
  const kept = read("sessionStorage");
  const visit = {
    started: Number.isFinite(kept.started) ? kept.started : window.Date.now(),
    added: Array.isArray(kept.added) ? kept.added : [],
  };
  keep("sessionStorage", visit);
  // The clock of the computer can go back.
  const now = () => Math.max(0, window.Date.now() - visit.started);
  return {
    now,
    added: () => visit.added,
    add: (address, at_ms) => keep("sessionStorage", { ...visit, added: [...visit.added, { address, at_ms }] }),
    choice: () => {
      const { design, theme } = read("localStorage");
      return { design, theme };
    },
    // What is missing stays as it was, as on a real dashboard.
    choose: (query) => keep("localStorage", { ...read("localStorage"), ...Object.fromEntries(query) }),
  };
}

async function answerFetch(window, visit, answer, fetchFile, address, options) {
  const { pathname, searchParams } = new URL(address, window.location.origin);
  if (address.startsWith("/settings?")) {
    // `settings.js` takes only this type as saved, and a `Response` made by a script cannot have it.
    return { type: visit.choose(searchParams) ? "opaqueredirect" : "error" };
  }
  if (address.startsWith("/api/")) {
    const { status, content_type, body } = await answer({ path: pathname });
    return new Response(body, { status, headers: { "Content-Type": content_type } });
  }
  return fetchFile(address.replace(/^\/(?!\/)/, ""), options);
}

/** The addresses to try, below the form, and a place for a notice. Returns what shows a notice. */
function addNotes(document, window) {
  const element = (tag, attributes, ...children) => {
    const made = document.createElement(tag);
    for (const [name, value] of Object.entries(attributes)) made.setAttribute(name, value);
    made.append(...children);
    return made;
  };
  document.head.append(element("link", { rel: "stylesheet", href: "notes.css" }));

  const field = document.getElementById("address");
  const tries = TRIES.map(([address, there]) => {
    const button = element("button", { type: "button" }, address);
    button.addEventListener("click", () => {
      field.value = address;
      field.focus();
    });
    return element("li", {}, button, ` ${there}`);
  });
  document.getElementById("add").after(
    element("div", { id: "demo-tries" }, "In this demo you can try these addresses:", element("ul", { role: "list" }, ...tries)),
  );

  const notice = element("p", { id: "demo-notice", role: "status" });
  document.body.append(notice);
  let timer;
  return (text) => {
    window.clearTimeout(timer);
    notice.textContent = text;
    timer = window.setTimeout(() => (notice.textContent = ""), NOTICE_MS);
  };
}

/** The servers and services do not exist, so their links lead nowhere. */
function stay(event, location, say) {
  // The map does this after somebody has turned it, and the right button opens a menu.
  if (event.defaultPrevented || event.button > 1) return;
  const link = event.target.closest("a[href]");
  if (!link || !/^https?:$/.test(link.protocol) || link.origin === location.origin) return;
  event.preventDefault();
  say(`${link.host} does not exist: this demo has invented data. On your own dashboard this link works.`);
}

/** The two forms of the page. */
async function send(event, window, visit, answer, say) {
  const { location } = window;
  const action = event.target.getAttribute("action");
  if (action !== "peers" && action !== "settings") return;
  event.preventDefault();
  const form = new URLSearchParams(new window.FormData(event.target));
  if (action === "settings") {
    visit.choose(form);
    location.assign(location.pathname);
    return;
  }
  try {
    const at = visit.now();
    const { location: next } = await answer({ method: "POST", path: "/peers", body: form.toString(), visit_ms: at });
    if (next === "/?add=added" && !visit.add(form.get("address"), at)) {
      say("This browser keeps nothing for this page, so the demo cannot add an address.");
      return;
    }
    location.assign(next.slice(1));
  } catch {
    say("The demo could not do that. Load the page again.");
  }
}
