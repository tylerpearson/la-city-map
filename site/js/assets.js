// Binary files (tile archives, glyphs) by URL. Hosts that only serve text can carry them
// packed: tools/package_artifact.py stores each as base64 text parts and points a
// <meta name="packed-assets"> tag at a manifest { "<path>": ["<part>", ...] }.
const absolute = (url) => new URL(url, location.href).href;

let manifest = null;

function packedManifest() {
  const href = document.querySelector('meta[name="packed-assets"]')?.content;
  manifest ??= href
    ? fetch(href).then((r) => r.json()).then((m) =>
        new Map(Object.entries(m).map(([path, parts]) => [absolute(path), parts.map(absolute)])))
    : Promise.resolve(new Map());
  return manifest;
}

export const hasPackedAssets = () => !!document.querySelector('meta[name="packed-assets"]');

function decode(base64) {
  const bin = atob(base64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes;
}

// The whole file at `url` as an ArrayBuffer, unpacking it if the deploy packed it.
export async function fetchBinary(url, signal) {
  const parts = (await packedManifest()).get(absolute(url));
  if (!parts) {
    const r = await fetch(url, { signal });
    if (!r.ok) throw new Error(`${url}: ${r.status}`);
    return r.arrayBuffer();
  }
  const chunks = await Promise.all(parts.map((p) => fetch(p, { signal }).then((r) => {
    if (!r.ok) throw new Error(`${p}: ${r.status}`);
    return r.text();
  }).then(decode)));
  const out = new Uint8Array(chunks.reduce((n, c) => n + c.length, 0));
  let at = 0;
  for (const c of chunks) {
    out.set(c, at);
    at += c.length;
  }
  return out.buffer;
}
