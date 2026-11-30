// Tile archives and glyphs for MapLibre. On ordinary hosts, PMTiles archives stream by HTTP
// Range request and glyphs load by URL. Where the host can't do that (no Range support, or
// binaries packed as text; see assets.js), each archive is read whole, once, from memory.
import { fetchBinary, hasPackedAssets } from "./assets.js";

const absolute = (url) => new URL(url, location.href).href;
let protocol = null;

class ArchiveSource {
  constructor(url) {
    this.url = url;
    this.range = hasPackedAssets() ? null : new pmtiles.FetchSource(url);
    this.whole = null;
  }

  getKey() {
    return this.url;
  }

  async getBytes(offset, length, signal, etag) {
    if (this.range && !this.whole) {
      try {
        return await this.range.getBytes(offset, length, signal, etag);
      } catch (err) {
        if (err?.name === "AbortError") throw err;
        this.range = null; // the host can't serve byte ranges; read the whole archive instead
      }
    }
    this.whole ??= fetchBinary(this.url);
    const buf = await this.whole;
    return { data: buf.slice(offset, offset + length) };
  }
}

// Registers the pmtiles:// protocol with MapLibre once and returns a source URL for `url`.
export function pmtilesSource(url) {
  if (!protocol) {
    protocol = new pmtiles.Protocol();
    maplibregl.addProtocol("pmtiles", protocol.tile);
  }
  const abs = absolute(url);
  if (!protocol.get(abs)) protocol.add(new pmtiles.PMTiles(new ArchiveSource(abs)));
  return `pmtiles://${abs}`;
}

// Glyph ranges through fetchBinary, for deploys that pack them.
let glyphProtocol = false;
function packedGlyphs(template) {
  if (!glyphProtocol) {
    maplibregl.addProtocol("packed", async (params, abort) =>
      ({ data: await fetchBinary(decodeURI(params.url.slice("packed://".length)), abort.signal) }));
    glyphProtocol = true;
  }
  return `packed://${template}`;
}

// A style whose sources and glyphs use page-relative paths, made absolute for MapLibre.
export async function loadStyle(url) {
  const style = await fetch(url).then((r) => r.json());
  for (const source of Object.values(style.sources)) {
    if (source.url?.startsWith("pmtiles://")) source.url = pmtilesSource(source.url.slice("pmtiles://".length));
  }
  if (style.glyphs) {
    const glyphs = absolute(style.glyphs).replace(/%7B/g, "{").replace(/%7D/g, "}");
    style.glyphs = hasPackedAssets() ? packedGlyphs(glyphs) : glyphs;
  }
  return style;
}
