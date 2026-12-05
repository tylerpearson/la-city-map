"""Readers for the San Joaquin snapshot (snapshot.py): the roll rows as one record per APN with its
GeoJSON geometry and center, and the older copies' values (config.HISTORY).

A row with no VALUE_ROLL_YEAR (1,157 on 2026-12-04: no values, no use code) is not on the roll and is
left out. An APN on several rows (1 on 2026-12-04, on 2 identical rows: 252,580 valued rows are
252,579 parcels) is one parcel whose parts are joined into one MultiPolygon. The mailing and owner
fields (CAREOF, DBANAME, MAIL*) are never read.
"""
import json
from typing import NamedTuple

from . import snapshot

FIELDS = (
    "APN", "TRA", "VALUE_ROLL_YEAR", "LAND_VALUE", "STRUCTURE_VALUE", "FIXED_EQUIP_VALUE",
    "TREE_VINE_VALUE", "PERS_PROP_VALUE", "YEAR_BUILT", "BEDROOMS", "BATHROOM_WHOLE", "BATHROOM_HALF",
    "TOTALLIV_AREA", "USECODE", "EXEMPCODE", "MPTS_TAXABILITY_CODE", "SITUSNUMBER", "SITUSDIRECTION",
    "SITUSTREET", "SITUSTYPE", "SITUSUNIT", "FULL_ADDRESS",
)


class Roll(NamedTuple):
    rows: dict       # APN -> {field: value} (FIELDS)
    geoms: dict      # APN -> GeoJSON geometry text, EPSG:4326 at 6 decimals
    centers: dict    # APN -> (lon, lat): the area centroid of its largest polygon
    unvalued: int    # rows left out: no VALUE_ROLL_YEAR
    merged: int      # APNs on more than one row


def round_coords(obj):
    if isinstance(obj, (int, float)):
        return round(obj, 6)
    return [round_coords(o) for o in obj]


def polygons(geom):
    return geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]


def ring_area_centroid(ring):
    """(|area|, (x, y)) of a ring by the shoelace formula, taken about its first vertex (degrees are
    large next to a sliver's area: about the origin, the products cancel to noise); the vertex mean
    when the area is 0."""
    x0, y0 = ring[0]
    pts = [(x - x0, y - y0) for x, y in ring]
    a = cx = cy = 0.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        f = x1 * y2 - x2 * y1
        a += f
        cx += (x1 + x2) * f
        cy += (y1 + y2) * f
    if a == 0:
        return 0.0, (sum(x for x, _ in ring) / len(ring), sum(y for _, y in ring) / len(ring))
    return abs(a) / 2, (x0 + cx / (3 * a), y0 + cy / (3 * a))


def center(geom):
    """The area centroid of the outer ring of the geometry's largest polygon, at 6 decimals."""
    _, (x, y) = max((ring_area_centroid(p[0]) for p in polygons(geom) if p and p[0]), key=lambda t: t[0])
    return round(x, 6), round(y, 6)


def load_roll(snapshot_dir):
    """The Roll from a snapshot folder (snapshot.main)."""
    rows, parts, seen, unvalued = {}, {}, {}, 0
    for feature in snapshot.features(snapshot_dir):
        props = feature["properties"]
        if not props.get("VALUE_ROLL_YEAR"):
            unvalued += 1
            continue
        apn = props["APN"].strip()
        rows.setdefault(apn, {k: props.get(k) for k in FIELDS})
        seen[apn] = seen.get(apn, 0) + 1
        if feature.get("geometry"):
            parts.setdefault(apn, []).extend(polygons(feature["geometry"]))
    geoms, centers = {}, {}
    for apn, polys in parts.items():
        geom = ({"type": "Polygon", "coordinates": round_coords(polys[0])} if len(polys) == 1 else
                {"type": "MultiPolygon", "coordinates": round_coords(polys)})
        geoms[apn] = json.dumps(geom, separators=(",", ":"))
        centers[apn] = center(geom)
    return Roll(rows, geoms, centers, unvalued, sum(n > 1 for n in seen.values()))


def load_history(folder, year):
    """{APN: (land, improvements, taxability code, use code)} of an older copy's rows on the `year`
    roll. The copies name their fields differently (the 2022 one by shapefile-cut names)."""
    out = {}
    for feature in snapshot.features(folder):
        p = feature["properties"]
        if str(p.get("VALUE_ROLL_YEAR") or p.get("VALUE_ROLL") or "").strip() != str(year):
            continue
        apn = str(p.get("APN_CHR") or "").strip()
        out[apn] = (p.get("LAND_VALUE") or 0, p.get("STRUCTURE_VALUE", p.get("STRUCTURE_")) or 0,
                    str(p.get("MPTS_TAXABILITY_CODE", p.get("MPTS_TAXAB")) or "").strip(),
                    str(p.get("USECODE") or "").strip())
    return out
