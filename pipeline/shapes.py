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
