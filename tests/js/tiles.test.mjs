import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

globalThis.pmtiles = { EtagMismatch: class EtagMismatch extends Error {} };
globalThis.location = { href: "http://test/" };
const { archiveKey, tileAt, ArchiveSource } = await import("../../site/js/tiles.js");
const { tileUrls } = await import("../../site/js/data.js");

const rows = JSON.parse(readFileSync(new URL("../fixtures/archive_keys.json", import.meta.url), "utf8"));

test("archiveKey matches the fixture shared with pipeline/split_tiles.py", () => {
  for (const [z, x, y, name] of rows) assert.equal(archiveKey(z, x, y, 11), name, `${z}/${x}/${y}`);
});

test("tileAt: cities, the origin, and clamped corners", () => {
  assert.deepEqual(tileAt(-118.2437, 34.0522, 11), [351, 817]);
  assert.deepEqual(tileAt(-122.4194, 37.7749, 11), [327, 791]);
  assert.deepEqual(tileAt(0, 0, 1), [1, 1]);
  assert.deepEqual(tileAt(-180, 90, 11), [0, 3]);
  assert.deepEqual(tileAt(180, -90, 11), [2047, 2044]);
});

// Stubs fetch with one response per call (status, etag, bytes), recording each request.
function stubFetch(...responses) {
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init });
    const { status = 206, etag, data = new Uint8Array(10) } = responses[Math.min(calls.length, responses.length) - 1];
    const headers = etag ? { etag } : {};
    return new Response(status === 416 || status === 404 ? null : data, { status, headers });
  };
  return calls;
}

const URL_ = "http://test/data/v/1/cells.pmtiles";

test("ArchiveSource: a 206 returns its bytes and strong etag", async () => {
  const calls = stubFetch({ etag: '"a"', data: Uint8Array.from({ length: 10 }, (_, i) => i) });
  const got = await new ArchiveSource(URL_).getBytes(10, 10);
  assert.equal(got.etag, '"a"');
  assert.equal(got.data.byteLength, 10);
  assert.equal(calls[0].init.headers.Range, "bytes=10-19");
  assert.equal(calls[0].init.cache, undefined);
});

test("ArchiveSource: a weak etag is dropped", async () => {
  stubFetch({ etag: 'W/"a"' });
  assert.equal((await new ArchiveSource(URL_).getBytes(0, 10)).etag, undefined);
});

test("ArchiveSource: a changed etag throws EtagMismatch and reloads after", async () => {
  const calls = stubFetch({ etag: '"b"' }, { etag: '"b"' });
  const source = new ArchiveSource(URL_);
  await assert.rejects(source.getBytes(0, 10, undefined, '"a"'), pmtiles.EtagMismatch);
  await source.getBytes(0, 10);
  assert.equal(calls[1].init.cache, "reload");
});

test("ArchiveSource: a 416 throws EtagMismatch", async () => {
  stubFetch({ status: 416 });
  await assert.rejects(new ArchiveSource(URL_).getBytes(0, 10), pmtiles.EtagMismatch);
});

test("ArchiveSource: a host that ignores Range is read whole, once", async () => {
  const data = Uint8Array.from({ length: 50 }, (_, i) => i);
  const calls = stubFetch({ status: 200, etag: '"w"', data });
  const source = new ArchiveSource(URL_);
  const first = await source.getBytes(0, 5);
  const second = await source.getBytes(20, 5);
  assert.equal(calls.length, 1);
  assert.deepEqual(new Uint8Array(first.data), data.slice(0, 5));
  assert.deepEqual(new Uint8Array(second.data), data.slice(20, 25));
  assert.equal(second.etag, '"w"');
});

test("ArchiveSource: an error status names the URL", async () => {
  stubFetch({ status: 404 });
  await assert.rejects(new ArchiveSource(URL_).getBytes(0, 10), (err) => {
    assert.ok(!(err instanceof pmtiles.EtagMismatch));
    assert.match(err.message, /cells\.pmtiles: 404/);
    return true;
  });
});

test("tileUrls: archives under the build's prefix, the index beside the code", () => {
  assert.deepEqual(tileUrls("data", { id: "20261204T182316Z" }), {
    parcelsIndex: "data/parcels/index.json",
    parcelsDir: "data/v/20261204T182316Z/parcels",
    cellsUrl: "data/v/20261204T182316Z/cells.pmtiles",
  });
  assert.throws(() => tileUrls("data", undefined));
  assert.throws(() => tileUrls("data", {}));
});
