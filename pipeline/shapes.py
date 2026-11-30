"""Parcel geometry helpers: stacked-condo detection and a fallback centroid."""
import hashlib
import json


def round_coords(obj, nd):
    if isinstance(obj, (int, float)):
        return round(obj, nd)
    return [round_coords(o, nd) for o in obj]


def footprint_key(geom):
    """A short digest of the geometry's coordinates at ~1 m precision. Condo units share one
    stacked polygon, so equal keys mean the same footprint."""
    text = json.dumps(round_coords(geom["coordinates"], 5), separators=(",", ":"))
    return hashlib.blake2b(text.encode(), digest_size=12).digest()


def ring_centroid(geom):
    """Vertex mean of the outer ring, for the few roll rows without CENTER_LAT/CENTER_LON."""
    ring = geom["coordinates"][0] if geom["type"] == "Polygon" else geom["coordinates"][0][0]
    xs, ys = zip(*ring)
    return sum(xs) / len(xs), sum(ys) / len(ys)


def ring_edges(ring):
    """(x1, y1, x2, y2) for each edge of a ring, closing it if it isn't closed."""
    return [(x1, y1, x2, y2) for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1])]


def even_odd(pt, edges):
    """True when a ray from pt crosses `edges` an odd number of times: pt is inside the rings
    those edges come from (holes included), given every edge that spans pt's latitude."""
    x, y = pt
    hit = False
    for x1, y1, x2, y2 in edges:
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit
