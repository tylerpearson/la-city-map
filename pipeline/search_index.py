"""Address search entries, sharded by the first two characters of the street name.

The site derives a shard from a typed query the same way: strip a leading house number,
then an optional single-letter direction, and take the next two characters.
"""
import re
from collections import defaultdict

DIRECTIONS = {"n", "s", "e", "w"}


def shard_of(addr):
    """'1234 1/2 N Figueroa St #5' -> 'fi'; '12 W 5th St' -> '5t'. None when no street is left."""
    words = addr.split("#", 1)[0].lower().split()
    while words and re.fullmatch(r"[0-9/]+", words[0]):  # house number and fraction
        words.pop(0)
    if len(words) > 1 and words[0] in DIRECTIONS:
        words.pop(0)
    chars = re.sub(r"[^a-z0-9]", "", "".join(words))
    return chars[:2] or None


def label(parcel):
    addr = parcel.props["addr"]
    return f"{addr}, {parcel.city}" if parcel.city else addr


def entry(p):
    """[label, lon, lat, blockKey, kind, tax, by, mktTax, units], trailing nulls dropped. An
    exempt parcel keeps its kind with tax and by null."""
    props = p.props
    exempt = props.get("ex")
    lon, lat = p.center
    row = [label(p), round(lon, 6), round(lat, 6), props.get("blk"), props["kind"],
           None if exempt else props["tax"], None if exempt else props["by"],
           props.get("mktTax"), props.get("units")]
    while row[-1] is None:
        row.pop()
    return row


def shards(parcels):
    """{shard: [entry, ...] sorted by label}; see entry()."""
    out = defaultdict(list)
    for p in parcels:
        if not (p.props["addr"] and p.house_no and p.center):
            continue
        key = shard_of(p.props["addr"])
        if key is None:
            continue
        out[key].append(entry(p))
    for entries in out.values():
        entries.sort(key=lambda e: e[0])
    return dict(out)
