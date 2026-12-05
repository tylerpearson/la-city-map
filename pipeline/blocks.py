"""Block faces: comparable houses on one side of one hundred-block, in address order."""
import statistics
from collections import Counter, defaultdict

MIN_HOUSES = 4

# A face's newcomer premium needs at least this many houses bought at market since
# the region's recent_sale_from and with tax set before its pre_year, each with a tax per sq ft.
# Three is the smallest group whose median one house can't set: with one or two newcomers, a
# single lot or teardown sale (a small house on a big lot) set the figure on most faces.
NEWCOMER_MIN, LONGTIME_MIN = 3, 3

# The keys a block file may hold, at the face and on each house. A house record is its parcel's
# props in props order, keeping only HOUSE_PROPS; FACE_ONLY props are implied by the face. A prop
# in neither stops the build: a new prop goes public only when it is added here.
FACE_KEYS = ("street", "hundred", "side", "houses", "premium", "area", "rg")
HOUSE_PROPS = ("addr", "by", "tax", "tv", "sqft", "yb", "bd", "ba", "tpsf", "hox", "remod",
               "mkt", "mktTax", "gap", "share", "nq", "units", "burned", "ex")
FACE_ONLY = ("blk", "kind")


def _house_number(parcel):
    first = parcel.props["addr"].split()[0]
    return int(first) if first.isdigit() else 0


def house_record(props):
    """A house's public record: its props in props order, keeping only HOUSE_PROPS. ValueError for
    a prop in neither HOUSE_PROPS nor FACE_ONLY."""
    for k in props:
        if k not in HOUSE_PROPS and k not in FACE_ONLY:
            raise ValueError(f"prop {k!r} is in neither blocks.HOUSE_PROPS nor FACE_ONLY")
    return {k: v for k, v in props.items() if k in HOUSE_PROPS}


def premium(parcels, cfg):
    """{"new": median tax per sq ft of houses bought at market since cfg.recent_sale_from,
    "old": that of houses held since before cfg.pre_year (parcels.held_year)}, each to the cent, or
    None with too few of either or an old median of 0."""
    new = [p.props["tpsf"] for p in parcels if p.sale_ppsf is not None and "tpsf" in p.props]
    old = [p.props["tpsf"] for p in parcels
           if p.held_year is not None and p.held_year < cfg.pre_year and "tpsf" in p.props]
    if len(new) < NEWCOMER_MIN or len(old) < LONGTIME_MIN or statistics.median(old) <= 0:
        return None
    return {"new": round(statistics.median(new), 2), "old": round(statistics.median(old), 2)}


def face_area(parcels):
    """The most common area (Parcel.area) among a face's parcels, which are in address order; on a
    tie, the tied area whose house comes first. None when none has one."""
    counts = Counter(p.area for p in parcels if p.area)
    if not counts:
        return None
    top = max(counts.values())
    return next(p.area for p in parcels if p.area and counts[p.area] == top)


def block_faces(parcels, cfg):
    """{blockKey: block} for every side of a block with at least MIN_HOUSES comparable houses.
    `premium` and `area` are set only on faces that have one; the region id, `rg`, comes last."""
    groups = defaultdict(list)
    for p in parcels:
        if "blk" in p.props:
            groups[p.props["blk"]].append(p)
    out = {}
    for key, faces in groups.items():
        if len(faces) < MIN_HOUSES:
            continue
        faces.sort(key=_house_number)
        street = faces[0].street  # every house shares the key's direction and street
        hundred, side = key.rsplit("-", 3)[-3:-1]
        out[key] = {"street": street, "hundred": int(hundred), "side": side,
                    "houses": [house_record(p.props) for p in faces]}
        medians = premium(faces, cfg)
        if medians is not None:
            out[key]["premium"] = medians
        area = face_area(faces)
        if area is not None:
            out[key]["area"] = area
        out[key]["rg"] = cfg.id
    return out


def by_zip(blocks):
    """Split blocks into {zip5: {blockKey: block}}; the ZIP is the key's last part."""
    out = defaultdict(dict)
    for key, block in blocks.items():
        out[key.rsplit("-", 1)[1]][key] = block
    return out
