// Asks the WebAssembly module in place of a server, in the browser and in Node. The module is the backend
// of the demo (demo/main.blood): it reads one request, writes one answer and ends.

/** The answer to one request. The body is an `Uint8Array`. */
export async function ask(module, request) {
  const input = new TextEncoder().encode(JSON.stringify(request));
  const output = [];
  const errors = [];
  let read = 0;
  let memory;

  // Both functions get a list of buffers, as pairs of an address and a length, and say how much they used.
  const each = (list, count, usedAt, use) => {
    const view = new DataView(memory.buffer);
    let used = 0;
    for (let at = list; at < list + count * 8; at += 8) {
      used += use(new Uint8Array(memory.buffer, view.getUint32(at, true), view.getUint32(at + 4, true)));
    }
    view.setUint32(usedAt, used, true);
    return 0;
  };
  // All that the module needs of WASI. A clock or random numbers are not there, so it cannot use any.
  const wasi = {
    fd_read: (file, list, count, usedAt) =>
      each(list, count, usedAt, (place) => {
        const part = input.subarray(read, read + place.length);
        place.set(part);
        read += part.length;
        return part.length;
      }),
    fd_write: (file, list, count, usedAt) =>
      each(list, count, usedAt, (place) => {
        (file === 1 ? output : errors).push(place.slice());
        return place.length;
      }),
    proc_exit: (code) => {
      throw new Exit(code);
    },
  };

  const instance = await WebAssembly.instantiate(module, { wasi_snapshot_preview1: wasi });
  memory = instance.exports.memory;
  try {
    instance.exports._start();
  } catch (error) {
    if (!(error instanceof Exit)) throw error;
    if (error.code !== 0) throw new Error(`the module ended with ${error.code}: ${new TextDecoder().decode(joined(errors))}`);
  }
  const answer = joined(output);
  const end = answer.indexOf(10);
  return { ...JSON.parse(new TextDecoder().decode(answer.subarray(0, end))), body: answer.subarray(end + 1) };
}

class Exit extends Error {
  constructor(code) {
    super(`exit ${code}`);
    this.code = code;
  }
}

function joined(parts) {
  const all = new Uint8Array(parts.reduce((length, part) => length + part.length, 0));
  let at = 0;
  for (const part of parts) {
    all.set(part, at);
    at += part.length;
  }
  return all;
}

/**
 * The HTML of a dashboard for a page in the directory of the site. Its addresses start with `/`, and the
 * demo is not at the root of its host. Text cannot look like an attribute here, because its quotes are escaped.
 */
export function relativeHtml(html) {
  return html.replace(/\b(href|src|action)="\/(?!\/)/g, '$1="');
}

/** The same for a style in `designs/<design>/`. Addresses there count from the file. */
export function relativeCss(css) {
  return css.replace(/url\((["']?)\/(?!\/)/g, "url($1../../");
}
