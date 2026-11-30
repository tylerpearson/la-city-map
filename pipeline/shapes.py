"""Geometry helpers: stacked-condo detection, a fallback centroid, and point-in-polygon tests for
named regions (fire perimeters, statistical areas)."""
import hashlib
import json
from collections import defaultdict

BAND = 0.002  # degrees of latitude per edge bucket in a Region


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


class Region:
    """A named (Multi)Polygon, with its edges bucketed by latitude band, so a point is tested
    against its band's edges only (a fire perimeter can have about 10,500 edges)."""

    def __init__(self, name, geometry):
        self.name = name
        polys = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
        rings = [ring for poly in polys for ring in poly]
        xs = [x for ring in rings for x, _ in ring]
        ys = [y for ring in rings for _, y in ring]
        self.bbox = (min(xs), min(ys), max(xs), max(ys))
        self.bands = defaultdict(list)
        for ring in rings:
            for edge in ring_edges(ring):
                y1, y2 = edge[1], edge[3]
                if y1 == y2:  # a horizontal edge never crosses a ray
                    continue
                for band in range(int(min(y1, y2) // BAND), int(max(y1, y2) // BAND) + 1):
                    self.bands[band].append(edge)

    def contains(self, pt):
        x, y = pt
        w, s, e, n = self.bbox
        if not (w <= x <= e and s <= y <= n):
            return False
        return even_odd(pt, self.bands.get(int(y // BAND), ()))


class RegionIndex:
    """Many regions behind a grid of `cell`-degree squares: each square lists the regions whose
    bbox touches it, so a point is tested against those only."""

    def __init__(self, regions, cell=0.01):
        self.cell = cell
        self.grid = defaultdict(list)
        for r in regions:
            w, s, e, n = r.bbox
            for i in range(int(w // cell), int(e // cell) + 1):
                for j in range(int(s // cell), int(n // cell) + 1):
                    self.grid[(i, j)].append(r)

    def find(self, pt):
        """The name of the first region holding pt, or None."""
        x, y = pt
        cands = self.grid.get((int(x // self.cell), int(y // self.cell)), ())
        return next((r.name for r in cands if r.contains(pt)), None)
