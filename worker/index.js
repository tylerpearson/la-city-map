// Serves the map's PMTiles archives (site/data/**/*.pmtiles) from the R2 bucket bound as
// DATA, with HTTP byte ranges: the map reads each archive a few kilobytes at a time.
// Cloudflare static assets always answer a Range request with the whole file, so wrangler.jsonc
// routes only archive paths here (run_worker_first: /data/v/* and the two unversioned *.pmtiles
// patterns); everything else is a static asset.
// The R2 key is the path under /data/: each build's archives live under v/<build id>/, e.g.
// "v/20261204T182316Z/parcels/351-817.pmtiles", and are never overwritten (tools/upload_tiles.sh).

const IMMUTABLE = "public, max-age=31536000, immutable";
const MUTABLE = "public, max-age=3600"; // unversioned keys from before per-build prefixes

// /data/<key>: v/<build id>/cells.pmtiles or v/<build id>/parcels/<x>-<y>.pmtiles, or the same
// without the v/<build id>/ prefix (keys from before per-build prefixes, until pruned).
// Nothing is URL-decoded: build ids and archive names never contain escapes.
const ARCHIVE = /^\/data\/((v\/\d{8}T\d{6}Z\/)?(?:cells|parcels\/\d+-\d+)\.pmtiles)$/;

export default {
  fetch: (request, env, ctx) => serve(request, env, ctx, caches.default),
};

const notFound = () => new Response("Not found", { status: 404 });

export async function serve(request, env, ctx, cache) {
  if (request.method !== "GET" && request.method !== "HEAD") {
    return new Response(null, { status: 405, headers: { allow: "GET, HEAD" } });
  }
  const url = new URL(request.url);
  const match = ARCHIVE.exec(url.pathname);
  if (!match) return notFound();
  const key = match[1];
  const versioned = Boolean(match[2]);
  const cacheControl = versioned ? IMMUTABLE : MUTABLE;
  // Only immutable archives are edge-cached, and only for GET.
  const edge = versioned && request.method === "GET";

  const canonical = new URL(url);
  canonical.search = "";
  if (edge) {
    // The client's headers go along, so the cache answers Range and If-None-Match itself.
    const hit = await cache.match(new Request(canonical.href, { headers: request.headers }));
    if (hit) return hit;
  }

  let object;
  try {
    object = await env.DATA.get(key, { range: request.headers, onlyIf: request.headers });
  } catch {
    return unsatisfiable(env, key, cacheControl);
  }
  if (object === null) return notFound();

  const headers = archiveHeaders(object, cacheControl);
  // A failed precondition returns metadata without a body: 304 for a conditional read
  // (If-None-Match, If-Modified-Since), 412 for If-Match and If-Unmodified-Since.
  if (!("body" in object)) {
    const conditional = request.headers.has("if-none-match") || request.headers.has("if-modified-since");
    return new Response(null, { status: conditional ? 304 : 412, headers });
  }

  const range = byteRange(object.range, object.size);
  if (range && range.start >= object.size) return rangeNotSatisfiable(object.size, cacheControl);
  // pmtiles' first read of an archive is its header at byte 0, so this fills once per client and
  // archive, not on every tile.
  if (edge && startsAtZero(object.range)) ctx.waitUntil(fill(env, key, canonical.href, cache));

  const body = request.method === "HEAD" ? null : object.body;
  if (!range) {
    headers.set("content-length", String(object.size));
    return new Response(body, { status: 200, headers });
  }
  headers.set("content-range", `bytes ${range.start}-${range.end}/${object.size}`);
  headers.set("content-length", String(range.end - range.start + 1));
  return new Response(body, { status: 206, headers });
}

function archiveHeaders(object, cacheControl) {
  const headers = new Headers();
  object.writeHttpMetadata(headers);
  headers.set("etag", object.httpEtag);
  headers.set("accept-ranges", "bytes");
  headers.set("cache-control", cacheControl);
  return headers;
}

function rangeNotSatisfiable(size, cacheControl) {
  return new Response(null, {
    status: 416,
    headers: { "content-range": `bytes */${size}`, "cache-control": cacheControl },
  });
}

// R2 may reject a range that starts past the end: answer 416, or 404 when the key is gone.
async function unsatisfiable(env, key, cacheControl) {
  const head = await env.DATA.head(key);
  return head === null ? notFound() : rangeNotSatisfiable(head.size, cacheControl);
}

const startsAtZero = (range) => !range || (range.suffix === undefined && (range.offset ?? 0) === 0);

// R2's range ({ offset, length } or { suffix }) as inclusive start/end, or null for the whole file.
export function byteRange(range, size) {
  if (!range) return null;
  // The object carries every key, unset ones as undefined.
  if (range.suffix !== undefined) return { start: Math.max(0, size - range.suffix), end: size - 1 };
  const start = range.offset ?? 0;
  const length = range.length ?? size - start;
  if (start === 0 && length >= size) return null;
  return { start, end: Math.min(size, start + length) - 1 };
}

// Whole archives only: cache.put rejects 206, and cache.match slices a stored 200 into a 206 for
// a Range request when it has a Content-Length
// (https://developers.cloudflare.com/workers/runtime-apis/cache/). Keys under v/<build>/ are
// never overwritten, so a stored copy is never stale.
const MAX_FILL = 64 * 1024 * 1024;
const filling = new Set(); // keys being filled in this isolate
async function fill(env, key, url, cache) {
  if (filling.has(key)) return;
  filling.add(key);
  try {
    const object = await env.DATA.get(key);
    if (!object || object.size > MAX_FILL) return;
    const body = await object.arrayBuffer(); // a definite length for Content-Length
    const headers = archiveHeaders(object, IMMUTABLE);
    headers.set("content-length", String(object.size));
    await cache.put(url, new Response(body, { status: 200, headers }));
  } catch {
    // A failed fill only means the next read comes from R2 again.
  } finally {
    filling.delete(key);
  }
}
