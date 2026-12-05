// One search index entry (pipeline/search_index.py):
//   [label, lon, lat, rg, area, blockKey, kind, tax, tv, by, mktTax, units, nq, burned, ex]
// where a label is "{address}, {City}", rg indexes search/index.json's "regions" (the region the
// address is in: county boxes overlap, so a point can't tell), area indexes its "areas" (null
// outside every area), blockKey is null for a parcel on no block face, and the fields after it
// (the parcel's tile props) may be absent. `ex` is true for an exempt parcel, "may" for one that may
// be exempt.

export function splitLabel(label) {
  const comma = label.lastIndexOf(", ");
  return comma === -1 ? { addr: label, city: null } : { addr: label.slice(0, comma), city: label.slice(comma + 2) };
}

// { addr, city, rg, area, lon, lat, block, kind, tax, tv, by, mktTax, units, nq, burned, ex }: `rg` the
// region id and `area` the name that `names` (index.json's { regions, areas }) give the entry's
// indexes, or null.
export function parseEntry([label, lon, lat, rg = null, area = null, block = null, kind, tax, tv, by, mktTax, units,
  nq, burned, ex], { regions = [], areas = [] } = {}) {
  return { ...splitLabel(label), rg: regions[rg] ?? null, area: areas[area] ?? null, lon, lat, block, kind, tax, tv, by,
    mktTax, units, nq, burned, ex };
}
