// A block's name across regions: "<region>/<key>". Regions can share a ZIP and so a block key
// (San Bernardino and LA do), so the store's `block`, share links and tour links carry the region
// with the key. A key alone, from a link shared before blocks were region-scoped, has no region
// (data.block resolves it). Block keys never hold a "/".
export const blockRef = (rg, key) => `${rg}/${key}`;

// { rg, key } of a reference; rg is null for a bare key.
export function parseRef(ref) {
  const slash = ref.indexOf("/");
  return slash < 0 ? { rg: null, key: ref } : { rg: ref.slice(0, slash), key: ref.slice(slash + 1) };
}
