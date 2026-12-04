// One search index entry (pipeline/search_index.py):
//   [label, lon, lat, area, blockKey, kind, tax, tv, by, mktTax, units, nq, burned]
// where a label is "{address}, {City}", area indexes search/index.json's "areas" (null outside
// every area), blockKey is null for a parcel on no block face, and the fields after it (the
// parcel's tile props) may be absent.

export function splitLabel(label) {
  const comma = label.lastIndexOf(", ");
  return comma === -1 ? { addr: label, city: null } : { addr: label.slice(0, comma), city: label.slice(comma + 2) };
}

// { addr, city, area, lon, lat, block, kind, tax, tv, by, mktTax, units, nq, burned }, `area` being the
// name `areas` (index.json's "areas") gives the entry's area index, or null.
export function parseEntry([label, lon, lat, area = null, block = null, kind, tax, tv, by, mktTax, units, nq, burned], areas = []) {
  return { ...splitLabel(label), area: areas[area] ?? null, lon, lat, block, kind, tax, tv, by, mktTax, units, nq, burned };
}
