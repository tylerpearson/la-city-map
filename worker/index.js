// Serves the map's PMTiles archives (site/data/**/*.pmtiles) from the R2 bucket bound as
// DATA, with HTTP byte ranges: the map reads each archive a few kilobytes at a time.
// Cloudflare static assets always answer a Range request with the whole file, so wrangler.jsonc
// routes only *.pmtiles paths here (run_worker_first); everything else is a static asset.
// The R2 key is the path under /data/, e.g. "parcels/351-817.pmtiles".

const CACHE = "public, max-age=3600";

export default {
  async fetch(request, env) {
    if (request.method !== "GET" && request.method !== "HEAD") {
      return new Response(null, { status: 405, headers: { allow: "GET, HEAD" } });
    }
    const { pathname } = new URL(request.url);
    const key = decodeURIComponent(pathname.replace(/^\/data\//, ""));
    if (!key.endsWith(".pmtiles") || key.includes("..")) return new Response("Not found", { status: 404 });

    const object = await env.DATA.get(key, { range: request.headers, onlyIf: request.headers });
    if (object === null) return new Response("Not found", { status: 404 });

    const headers = new Headers();
    object.writeHttpMetadata(headers);
    headers.set("etag", object.httpEtag);
    headers.set("accept-ranges", "bytes");
    headers.set("cache-control", CACHE);
    // A failed precondition (If-None-Match and friends) returns metadata without a body.
    if (!("body" in object)) return new Response(null, { status: 304, headers });

    const range = byteRange(object.range, object.size);
    if (!range) {
      headers.set("content-length", String(object.size));
      return new Response(request.method === "HEAD" ? null : object.body, { status: 200, headers });
    }
    headers.set("content-range", `bytes ${range.start}-${range.end}/${object.size}`);
    headers.set("content-length", String(range.end - range.start + 1));
    return new Response(request.method === "HEAD" ? null : object.body, { status: 206, headers });
  },
};

// R2's range ({ offset, length } or { suffix }) as inclusive start/end, or null for the whole file.
function byteRange(range, size) {
  if (!range) return null;
  // The object carries every key, unset ones as undefined.
  if (range.suffix !== undefined) return { start: Math.max(0, size - range.suffix), end: size - 1 };
  const start = range.offset ?? 0;
  const length = range.length ?? size - start;
  if (start === 0 && length >= size) return null;
  return { start, end: Math.min(size, start + length) - 1 };
}
