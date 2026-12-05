import { test } from "node:test";
import assert from "node:assert/strict";
import { serve, byteRange } from "../../worker/index.js";

const IMMUTABLE = "public, max-age=31536000, immutable";
const MUTABLE = "public, max-age=3600";
const ETAG = '"e1"';
const BUILD = "20261204T182316Z";
const CELLS = `v/${BUILD}/cells.pmtiles`;
const SIZE = 100;
const bytes = (n) => Uint8Array.from({ length: n }, (_, i) => i);

// R2's range object for a Range header, unset keys undefined.
function parseRange(header) {
  const m = /^bytes=(\d*)-(\d*)$/.exec(header ?? "");
  if (!m) return undefined;
  const [, a, b] = m;
  if (a === "") return { offset: undefined, length: undefined, suffix: Number(b) };
  return { offset: Number(a), length: b === "" ? undefined : Number(b) - Number(a) + 1, suffix: undefined };
}

// A fake R2 bucket: get(key, { range, onlyIf }) and head(key), as worker/index.js uses them.
function fakeBucket(objects) {
  const calls = [];
  const meta = (data) => ({
    size: data.length,
    httpEtag: ETAG,
    writeHttpMetadata(h) { h.set("content-type", "application/octet-stream"); },
  });
  return {
    calls,
    async head(key) {
      return objects[key] ? meta(objects[key]) : null;
    },
    async get(key, { range, onlyIf } = {}) {
      calls.push(key);
      const data = objects[key];
      if (!data) return null;
      const r = parseRange(range?.get("range"));
      if (r?.offset !== undefined && r.offset >= data.length) throw new Error("range not satisfiable");
      const inm = onlyIf?.get("if-none-match");
      const im = onlyIf?.get("if-match");
      if ((inm && inm === ETAG) || (im && im !== ETAG)) return meta(data);
      let slice = data;
      if (r?.suffix !== undefined) slice = data.slice(Math.max(0, data.length - r.suffix));
      else if (r) slice = data.slice(r.offset, r.length === undefined ? undefined : r.offset + r.length);
      return { ...meta(data), range: r, body: slice, arrayBuffer: async () => data.slice().buffer };
    },
  };
}

function setup({ objects = { [CELLS]: bytes(SIZE), "parcels/1-2.pmtiles": bytes(SIZE) }, put, hit } = {}) {
  const env = { DATA: fakeBucket(objects) };
  const pending = [];
  const ctx = { waitUntil: (p) => pending.push(p) };
  const cache = {
    matched: [],
    puts: [],
    async match(request) {
      this.matched.push(request);
      return hit;
    },
    async put(url, response) {
      this.puts.push({ url, response });
      if (put) await put();
    },
  };
  const call = async (path, { method = "GET", headers = {} } = {}) => {
    const res = await serve(new Request(`https://prop13.test${path}`, { method, headers }), env, ctx, cache);
    await Promise.all(pending);
    return res;
  };
  return { env, cache, call };
}

const body = async (res) => new Uint8Array(await res.arrayBuffer());

test("byteRange: whole file is null; ranges are clamped to the object", () => {
  assert.equal(byteRange(null, SIZE), null);
  assert.equal(byteRange(undefined, SIZE), null);
  assert.equal(byteRange({ offset: 0, length: SIZE }, SIZE), null);
  assert.equal(byteRange({ offset: 0 }, SIZE), null);
  assert.deepEqual(byteRange({ offset: 10, length: 5 }, SIZE), { start: 10, end: 14 });
  assert.deepEqual(byteRange({ offset: 90, length: 50 }, SIZE), { start: 90, end: 99 });
  assert.deepEqual(byteRange({ suffix: 4 }, SIZE), { start: 96, end: 99 });
  assert.deepEqual(byteRange({ suffix: SIZE + 5 }, SIZE), { start: 0, end: 99 });
});

test("405 for any method but GET and HEAD", async () => {
  const res = await setup().call(`/data/${CELLS}`, { method: "POST" });
  assert.equal(res.status, 405);
  assert.equal(res.headers.get("allow"), "GET, HEAD");
});

test("404 for paths outside the archive allowlist, never a throw", async () => {
  const { call, env } = setup();
  for (const path of [
    "/data/x.json",
    "/data/parcels/..%2fcells.pmtiles",
    "/data/v/../../secret.pmtiles",
    "/data/%E0%A4%A.pmtiles",
    "/data/v/notanid/cells.pmtiles",
    "/data/v/20261204/cells.pmtiles",
  ]) {
    assert.equal((await call(path)).status, 404, path);
  }
  assert.deepEqual(env.DATA.calls, []);
});

test("versioned GET with a range: 206 with the slice and immutable caching", async () => {
  const res = await setup().call(`/data/${CELLS}`, { headers: { range: "bytes=0-3" } });
  assert.equal(res.status, 206);
  assert.equal(res.headers.get("content-range"), `bytes 0-3/${SIZE}`);
  assert.equal(res.headers.get("content-length"), "4");
  assert.equal(res.headers.get("cache-control"), IMMUTABLE);
  assert.equal(res.headers.get("etag"), ETAG);
  assert.deepEqual(await body(res), bytes(4));
});

test("legacy GET without a range: 200 whole with hourly caching", async () => {
  const res = await setup().call("/data/parcels/1-2.pmtiles");
  assert.equal(res.status, 200);
  assert.equal(res.headers.get("content-length"), String(SIZE));
  assert.equal(res.headers.get("cache-control"), MUTABLE);
  assert.deepEqual(await body(res), bytes(SIZE));
});

test("HEAD with a range: 206 headers and no body", async () => {
  const res = await setup().call(`/data/${CELLS}`, { method: "HEAD", headers: { range: "bytes=10-19" } });
  assert.equal(res.status, 206);
  assert.equal(res.headers.get("content-range"), `bytes 10-19/${SIZE}`);
  assert.equal(res.body, null);
});

test("a failed If-None-Match is 304; a failed If-Match is 412", async () => {
  const { call } = setup();
  assert.equal((await call(`/data/${CELLS}`, { headers: { "if-none-match": ETAG } })).status, 304);
  assert.equal((await call(`/data/${CELLS}`, { headers: { "if-match": '"other"' } })).status, 412);
});

test("a range past the end is 416 with the size", async () => {
  const res = await setup().call(`/data/${CELLS}`, { headers: { range: `bytes=${SIZE}-` } });
  assert.equal(res.status, 416);
  assert.equal(res.headers.get("content-range"), `bytes */${SIZE}`);
});

test("a range R2 returns starting past the end is 416", async () => {
  const { env, call } = setup();
  env.DATA.get = async () => ({
    size: SIZE, httpEtag: ETAG, range: { offset: SIZE + 5, length: undefined, suffix: undefined },
    body: new Uint8Array(0), writeHttpMetadata() {},
  });
  const res = await call("/data/cells.pmtiles", { headers: { range: `bytes=${SIZE + 5}-` } });
  assert.equal(res.status, 416);
  assert.equal(res.headers.get("content-range"), `bytes */${SIZE}`);
});

test("get throwing on a key that is gone is 404", async () => {
  const { env, call } = setup();
  env.DATA.get = async () => { throw new Error("boom"); };
  assert.equal((await call(`/data/v/${BUILD}/parcels/9-9.pmtiles`, { headers: { range: "bytes=500-" } })).status, 404);
});

test("missing versioned key is 404", async () => {
  assert.equal((await setup().call(`/data/v/${BUILD}/parcels/9-9.pmtiles`)).status, 404);
});

test("edge cache: a miss at byte 0 fills the cache with the whole archive", async () => {
  const { call, cache } = setup();
  const res = await call(`/data/${CELLS}`, { headers: { range: "bytes=0-3" } });
  assert.equal(res.status, 206);
  assert.equal(cache.puts.length, 1);
  const { url, response } = cache.puts[0];
  assert.equal(url, `https://prop13.test/data/${CELLS}`);
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("cache-control"), IMMUTABLE);
  assert.equal(response.headers.get("content-length"), String(SIZE));
  assert.deepEqual(await body(response), bytes(SIZE));
});

test("edge cache: a read not at byte 0 does not fill", async () => {
  const { call, cache } = setup();
  assert.equal((await call(`/data/${CELLS}`, { headers: { range: "bytes=10-13" } })).status, 206);
  assert.equal((await call(`/data/${CELLS}`, { headers: { range: "bytes=-4" } })).status, 206);
  assert.equal(cache.puts.length, 0);
});

test("edge cache: lookups and fills drop the query string", async () => {
  const { call, cache } = setup();
  await call(`/data/${CELLS}?x=1`, { headers: { range: "bytes=0-3" } });
  assert.equal(cache.matched[0].url, `https://prop13.test/data/${CELLS}`);
  assert.equal(cache.matched[0].headers.get("range"), "bytes=0-3");
  assert.equal(cache.puts[0].url, `https://prop13.test/data/${CELLS}`);
});

test("edge cache: a hit is returned as is without reading R2", async () => {
  const hit = new Response("cached", { status: 206 });
  const { call, env } = setup({ hit });
  assert.equal(await call(`/data/${CELLS}`, { headers: { range: "bytes=0-3" } }), hit);
  assert.deepEqual(env.DATA.calls, []);
});

test("edge cache: legacy keys and HEAD never touch the cache", async () => {
  const { call, cache } = setup();
  await call("/data/parcels/1-2.pmtiles", { headers: { range: "bytes=0-3" } });
  await call(`/data/${CELLS}`, { method: "HEAD", headers: { range: "bytes=0-3" } });
  assert.equal(cache.matched.length, 0);
  assert.equal(cache.puts.length, 0);
});

test("edge cache: a failing put still answers the client", async () => {
  const { call, cache } = setup({ put: async () => { throw new Error("cache down"); } });
  const res = await call(`/data/${CELLS}`, { headers: { range: "bytes=0-3" } });
  assert.equal(res.status, 206);
  assert.equal(cache.puts.length, 1);
  assert.deepEqual(await body(res), bytes(4));
});
