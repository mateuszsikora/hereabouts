// Builds the whole demo: `node demo/build.mjs [directory]`. The result is a directory for any static server,
// under any path. Without an argument it is `demo/site`, which is made anew every time.
import { execFileSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { ask, relativeCss } from "./backend.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = dirname(HERE);
const PAGES = ["index.html", "dashboard.html", "notes.css"];
const SCRIPTS = ["loader", "backend"];

export async function build(directory) {
  // Blood runs in another directory than we do.
  const site = resolve(directory);
  mkdirSync(site, { recursive: true });
  const wasm = join(site, "demo.wasm");
  execFileSync("blood", ["build", "hereabouts.demo.main", "--target", "wasm32-wasip1", "--release", "-o", wasm], {
    cwd: ROOT,
    stdio: ["ignore", "ignore", "inherit"],
  });
  for (const name of PAGES) copyFileSync(join(HERE, name), join(site, name));
  // Node wants the name `.mjs`, but not every static server knows that it is a script.
  for (const name of SCRIPTS) {
    const script = readFileSync(join(HERE, `${name}.mjs`), "utf8");
    writeFileSync(join(site, `${name}.js`), script.replaceAll('.mjs"', '.js"'));
  }

  const module = await WebAssembly.compile(readFileSync(wasm));
  const get = async (request) => {
    const { status, body } = await ask(module, request);
    if (status !== 200) throw new Error(`${request.path}: status ${status}`);
    return Buffer.from(body);
  };
  const write = (path, content) => {
    mkdirSync(dirname(join(site, path)), { recursive: true });
    writeFileSync(join(site, path), content);
  };
  // Whatever a page or one of its files names, so a new design needs no change here.
  const done = new Set();
  const writeNamed = async (text) => {
    for (const [path] of text.matchAll(/\/(?:settings\.js|designs\/[\w.-]+\/[\w.-]+)/g)) {
      if (done.has(path)) continue;
      done.add(path);
      const body = await get({ path });
      if (!/\.(css|js)$/.test(path)) {
        write(path, body);
        continue;
      }
      write(path, path.endsWith(".css") ? relativeCss(body.toString()) : body);
      await writeNamed(body.toString());
    }
  };
  for (const design of JSON.parse(await get({ path: "/designs" }))) {
    await writeNamed((await get({ path: "/", design })).toString());
    // The licence of a font has to go with it.
    const source = join(ROOT, "web", design);
    for (const name of readdirSync(source).filter((name) => name.endsWith("license.txt"))) {
      write(`designs/${design}/${name}`, readFileSync(join(source, name)));
    }
  }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const site = process.argv[2] ?? join(HERE, "site");
  if (!process.argv[2]) rmSync(site, { recursive: true, force: true });
  else if (existsSync(site) && readdirSync(site).length > 0) {
    console.error(`${site} is not empty. Name a directory that is empty or does not exist.`);
    process.exit(1);
  }
  await build(site);
  console.log(`built ${site}`);
}
