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


def entry(p, area_ids):
    """[label, lon, lat, area, blockKey, kind, tax, by, mktTax, units, nq, burned], trailing nulls
    dropped. `area` is the index of p.area in `area_ids` ({name: index}, index.json's "areas"), or
    null. An exempt parcel keeps its kind with tax and by null."""
    props = p.props
    exempt = props.get("ex")
    lon, lat = p.center
    row = [label(p), round(lon, 6), round(lat, 6), area_ids.get(p.area), props.get("blk"), props["kind"],
           None if exempt else props["tax"], None if exempt else props["by"],
           props.get("mktTax"), props.get("units"), props.get("nq"), props.get("burned")]
    while row[-1] is None:
        row.pop()
    return row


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


def shards(parcels, area_ids, max_shard=MAX_SHARD):
    """{shard: [entry, ...] sorted by label}; see entry() and the module docstring."""
    keyed = []
    for p in parcels:
        if not (p.props["addr"] and p.house_no and p.center):
            continue
        chars = street_chars(p.props["addr"])
        if not chars:
            continue
        keyed.append((chars, entry(p, area_ids)))
    out = split(keyed, max_shard)
    for entries in out.values():
        entries.sort(key=lambda e: e[0])
    return out
