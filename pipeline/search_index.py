"""Address search entries, sharded by a variable-length prefix of the street name.

Every address has street chars (street_chars): the address with its house number, fraction
and a leading single-letter direction removed, lower-cased, keeping only [a-z0-9]. Shards
start as 2-character prefixes of those; a shard with more than MAX_SHARD entries is split by
one more character, up to MAX_PREFIX characters. Entries whose street chars are exactly the
prefix stay in a shard named by the prefix. Shard names are therefore 2 to MAX_PREFIX
characters (1 only for a one-character street).

Lookup (find_shard here, searchShard in site/js/data.js): a text belongs to the longest shard
name of at least min(2, len(chars)) characters that is a prefix of its street chars, or to
none. With every name 2 characters long, that is the street chars' first two characters.
"""
import re
from collections import defaultdict

DIRECTIONS = {"n", "s", "e", "w"}
MIN_PREFIX = 2
MAX_PREFIX = 8  # enough for "avenuej": the Antelope Valley's lettered avenues
MAX_SHARD = 10_000


def street_chars(addr):
    """'1234 1/2 N Figueroa St #5' -> 'figueroast'; '12 W 5th St' -> '5thst'."""
    words = addr.split("#", 1)[0].lower().split()
    while words and re.fullmatch(r"[0-9/]+", words[0]):  # house number and fraction
        words.pop(0)
    if len(words) > 1 and words[0] in DIRECTIONS:
        words.pop(0)
    return re.sub(r"[^a-z0-9]", "", "".join(words))


def find_shard(text, names):
    """The longest name in `names` that is a prefix of text's street chars, or None."""
    chars = street_chars(text)
    for n in range(min(len(chars), MAX_PREFIX), min(len(chars), MIN_PREFIX) - 1, -1):
        if n and chars[:n] in names:
            return chars[:n]
    return None


def label(parcel):
    addr = parcel.props["addr"]
    return f"{addr}, {parcel.city}" if parcel.city else addr


# An entry's fields, in order (entry()); trailing nulls are dropped, so an entry may be shorter.
ENTRY_FIELDS = ("label", "lon", "lat", "rg", "area", "blk", "kind", "tax", "tv", "by", "mktTax",
                "units", "nq", "burned", "ex")


def entry(p, region_id, area_name):
    """The parcel's search entry: ENTRY_FIELDS, trailing nulls dropped. `rg` and `area` are
    `region_id` and `area_name` as given: a county stage writes the names, and the merge replaces
    each with its index in index.json's "regions" and "areas" (to_ids). The region is what a pick
    opens in: county boxes overlap, so the site never places an address by its point. A parcel that
    is or may be exempt keeps its kind with tax, tv and by null, and carries its `ex`."""
    props = p.props
    exempt = props.get("ex")
    lon, lat = p.center
    row = [label(p), round(lon, 6), round(lat, 6), region_id, area_name, props.get("blk"), props["kind"],
           *((None, None, None) if exempt else (props["tax"], props["tv"], props["by"])),
           props.get("mktTax"), props.get("units"), props.get("nq"), props.get("burned"), exempt]
    return _trim(row)


def _trim(row):
    while row and row[-1] is None:
        row.pop()
    return row


RG = ENTRY_FIELDS.index("rg")
AREA = ENTRY_FIELDS.index("area")


def keyed(parcels, region_id):
    """(street chars, entry) for every parcel with a numbered address and a center, in order; the
    entry's region and area are names (region_id, the parcel's area)."""
    for p in parcels:
        if not (p.props["addr"] and p.house_no and p.center):
            continue
        chars = street_chars(p.props["addr"])
        if chars:
            yield chars, entry(p, region_id, p.area)


def to_ids(row, region_ids, area_ids):
    """An entry with its region and area names replaced by their indexes in `region_ids` and
    `area_ids` ({name: index}); an unknown or missing area becomes null. KeyError for a region
    not in `region_ids`."""
    row = list(row)
    row[RG] = region_ids[row[RG]]
    if len(row) > AREA:
        row[AREA] = area_ids.get(row[AREA]) if row[AREA] is not None else None
    return _trim(row)


def split(keyed, max_shard=MAX_SHARD):
    """{shard: [item, ...]} for non-empty (street chars, item) pairs; see the module docstring."""
    out = {}
    pending = defaultdict(list)
    for chars, item in keyed:
        pending[chars[:MIN_PREFIX]].append((chars, item))
    while pending:
        prefix, bucket = pending.popitem()
        if len(bucket) <= max_shard or len(prefix) >= MAX_PREFIX:
            out[prefix] = [item for _, item in bucket]
            continue
        n = len(prefix) + 1
        rest = []  # entries with nothing left to split on keep the prefix
        for chars, item in bucket:
            if len(chars) < n:
                rest.append(item)
            else:
                pending[chars[:n]].append((chars, item))
        if rest:
            out[prefix] = rest
    return out


def shards(keyed_entries, max_shard=MAX_SHARD):
    """{shard: [entry, ...] sorted by label (stable)} for (street chars, entry) pairs; see the
    module docstring."""
    out = split(keyed_entries, max_shard)
    for entries in out.values():
        entries.sort(key=lambda e: e[0])
    return out
