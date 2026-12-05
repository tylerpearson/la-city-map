// The share link: the URL hash that names the open block or region, and how history follows it.

// A hash as location.hash gives it (with or without its "#", escapes and all): "" opens the
// default view, a region id that region, and anything else a block (a blockref.js reference,
// "<region>/<key>"; a bare key or "b=<key>" from older links). Block keys always hold a "-". A hash with a broken %-escape (a link cut or garbled
// in transit) opens the default view.
export function parseHash(hash, ids) {
  let text;
  try {
    text = decodeURIComponent(hash.replace(/^#/, ""));
  } catch {
    return {};
  }
  if (!text) return {};
  if (text.startsWith("b=")) return { block: text.slice(2) };
  if (!text.includes("-") && ids.includes(text)) return { region: text };
  return { block: text };
}

// The hash that names a view: the open block's reference, or else a region other than the
// default, or "".
export function hashFor({ block, region }, defaultId) {
  return block ? `#${block}` : region !== defaultId ? `#${region}` : "";
}

// How the URL follows a state change, given the hash it has now: null when it already names the
// view, else the new hash and whether it is a step of its own. Closing a block pushes, so Back
// reopens the block instead of landing on an entry that looks the same; anything else (a region
// the camera follows, a block opened or swapped) replaces.
export function urlStep(state, prev, current, defaultId) {
  const hash = hashFor(state, defaultId);
  if (current === hash) return null;
  return { hash, push: !state.block && !!prev.block };
}
