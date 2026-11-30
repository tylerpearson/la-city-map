"""Block faces: comparable houses on one side of one hundred-block, in address order."""
from collections import defaultdict

MIN_HOUSES = 4


def block_faces(parcels):
    """{blockKey: block} for every side of a block with at least MIN_HOUSES comparable houses."""
    groups = defaultdict(list)
    for p in parcels:
        if "blk" in p.props:
            groups[p.props["blk"]].append(p.props)
    out = {}
    for key, houses in groups.items():
        if len(houses) < MIN_HOUSES:
            continue
        houses.sort(key=lambda h: int(h["addr"].split()[0]) if h["addr"].split()[0].isdigit() else 0)
        street = houses[0]["addr"].split(" ", 1)[1]
        hundred, side = key.rsplit("-", 3)[-3:-1]
        drop = {"blk", "kind"}
        out[key] = {"street": street, "hundred": int(hundred), "side": side,
                    "houses": [{k: v for k, v in h.items() if k not in drop} for h in houses]}
    return out


def by_zip(blocks):
    """Split blocks into {zip5: {blockKey: block}}; the ZIP is the key's last part."""
    out = defaultdict(dict)
    for key, block in blocks.items():
        out[key.rsplit("-", 1)[1]][key] = block
    return out
