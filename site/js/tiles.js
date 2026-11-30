// PMTiles archives for MapLibre. Archives stream by HTTP Range request; where the host can't
// serve byte ranges, each archive is read whole, once.
//   pmtilesSource(url)          one archive, as a pmtiles:// source URL
//   regionalSource(name, dir)   a set of archives split by z10 tile (dir/index.json lists them),
//                               as one regional://<name> source URL
const absolute = (url) => new URL(url, location.href).href;

// A fresh buffer each time: MapLibre transfers (detaches) whatever a protocol returns.
const empty = () => ({ data: new Uint8Array(0) });

// Reads byte ranges of one archive. A host that ignores the Range header sends the whole
// archive instead; that copy is kept and every later read comes from it.
class ArchiveSource {
  constructor(url) {
    this.url = url;
    this.whole = null;
  }

  getKey() {
    return this.url;
  }

  async getBytes(offset, length, signal) {
    if (!this.whole) {
      const r = await fetch(this.url, { signal, headers: { Range: `bytes=${offset}-${offset + length - 1}` } });
      if (!r.ok) throw new Error(`${this.url}: ${r.status}`);
      if (r.status === 206) return { data: await r.arrayBuffer() };
      // Another read may have started the whole download while this one waited.
      this.whole ??= r.arrayBuffer().catch((err) => {
        this.whole = null;
        throw err;
      });
    }
    const buf = await this.whole;
    return { data: buf.slice(offset, offset + length) };
  }
}

const openArchive = (url) => new pmtiles.PMTiles(new ArchiveSource(url));

let pmtilesProtocol = null;

export function pmtilesSource(url) {
  if (!pmtilesProtocol) {
    pmtilesProtocol = new pmtiles.Protocol();
    maplibregl.addProtocol("pmtiles", pmtilesProtocol.tile);
  }
  const abs = absolute(url);
  if (!pmtilesProtocol.get(abs)) pmtilesProtocol.add(openArchive(abs));
  return `pmtiles://${abs}`;
}

// Archives named "<x>-<y>" after the tile at index.zoom that contains every tile they hold.
class RegionalSet {
  constructor(name, dir) {
    this.name = name;
    this.dir = absolute(`${dir}/`);
    this.index = null;
    this.archives = new Map();
  }

  async load() {
    this.index ??= fetch(new URL("index.json", this.dir)).then((r) => {
      if (!r.ok) throw new Error(`${this.dir}index.json: ${r.status}`);
      return r.json();
    }).then((index) => ({ ...index, names: new Set(index.archives) }), (err) => {
      this.index = null; // retry on the next tile
      throw err;
    });
    return this.index;
  }

  async tileJSON() {
    const { minzoom, maxzoom, bounds } = await this.load();
    return { tilejson: "3.0.0", tiles: [`regional://${this.name}/{z}/{x}/{y}`], minzoom, maxzoom, bounds };
  }

  async tile(z, x, y, signal) {
    const { zoom, minzoom, maxzoom, names } = await this.load();
    if (z < Math.max(zoom, minzoom) || z > maxzoom) return empty();
    const key = `${x >> (z - zoom)}-${y >> (z - zoom)}`;
    if (!names.has(key)) return empty();
    if (!this.archives.has(key)) this.archives.set(key, openArchive(new URL(`${key}.pmtiles`, this.dir).href));
    const res = await this.archives.get(key).getZxy(z, x, y, signal);
    return res ? { data: new Uint8Array(res.data) } : empty();
  }
}

const regionalSets = new Map();
const REGIONAL_URL = /^regional:\/\/([^/]+)(?:\/(\d+)\/(\d+)\/(\d+))?$/;

export function regionalSource(name, dir) {
  if (!regionalSets.size) {
    maplibregl.addProtocol("regional", async (params, abort) => {
      const [, setName, z, x, y] = params.url.match(REGIONAL_URL) ?? [];
      const set = regionalSets.get(setName);
      if (!set) throw new Error(`Unknown tile set: ${params.url}`);
      if (z == null) return { data: await set.tileJSON() };
      return set.tile(Number(z), Number(x), Number(y), abort.signal);
    });
  }
  if (!regionalSets.has(name)) regionalSets.set(name, new RegionalSet(name, dir));
  return `regional://${name}`;
}
