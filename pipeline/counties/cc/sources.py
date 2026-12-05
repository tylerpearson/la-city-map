"""Readers for the Contra Costa snapshot (snapshot.py): its rows as one record per parcel number, and
its Esri JSON rings (Web Mercator) as GeoJSON geometry in EPSG:4326."""
import gzip
import json
import math
from pathlib import Path

R = 6378137.0  # Web Mercator's sphere


def to_lonlat(x, y):
    """Web Mercator (EPSG:3857) metres to (lon, lat) degrees."""
    return (math.degrees(x / R), math.degrees(2 * math.atan(math.exp(y / R)) - math.pi / 2))


def signed_area(ring):
    """Shoelace area; negative for a clockwise ring (Esri's outer rings), positive for a hole."""
    return sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1])) / 2


def inside(pt, ring):
    x, y = pt
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def polygons(rings):
    """Esri rings (outer clockwise, holes counterclockwise) as GeoJSON polygon coordinate lists,
    each hole under the outer ring that holds its first vertex (else the first outer ring)."""
    outers = [[r] for r in rings if len(r) >= 4 and signed_area(r) < 0]
    holes = [r for r in rings if len(r) >= 4 and signed_area(r) > 0]
    if not outers:  # a ring wound the other way: take each as its own polygon
        return [[r] for r in holes]
    for h in holes:
        home = next((p for p in outers if inside(h[0], p[0])), outers[0])
        home.append(h)
    return outers


def centroid(ring):
    """Area-weighted centroid of a ring (its vertex mean when the area is zero)."""
    a = cx = cy = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        f = x1 * y2 - x2 * y1
        a += f
        cx += (x1 + x2) * f
        cy += (y1 + y2) * f
    if abs(a) < 1e-9:
        return sum(x for x, _ in ring) / len(ring), sum(y for _, y in ring) / len(ring)
    return cx / (3 * a), cy / (3 * a)


def geometry(parts):
    """A parcel's rows' Esri geometries as (GeoJSON geometry in EPSG:4326 at 6 decimals, (lon, lat)
    center of its largest outer ring); (None, None) without rings."""
    polys = [p for g in parts if g for p in polygons(g.get("rings") or [])]
    if not polys:
        return None, None
    biggest = max(polys, key=lambda p: -signed_area(p[0]))
    center = tuple(round(v, 6) for v in to_lonlat(*centroid(biggest[0])))
    coords = [[[[round(v, 6) for v in to_lonlat(x, y)] for x, y in ring] for ring in poly] for poly in polys]
    geom = {"type": "Polygon", "coordinates": coords[0]} if len(coords) == 1 else \
        {"type": "MultiPolygon", "coordinates": coords}
    return geom, center


def features(snapshot_dir):
    """Every snapshot row in OBJECTID order: (attributes, Esri geometry or None)."""
    manifest = json.loads((snapshot_dir / "manifest.json").read_text())
    for page in manifest["pages"]:
        with gzip.open(Path(snapshot_dir) / "pages" / page["file"], "rt") as f:
            for feat in json.load(f)["features"]:
                yield feat["attributes"], feat.get("geometry")


def parcels(snapshot_dir, keep):
    """{APN: (attributes, [Esri geometry, ...])} for rows where keep(attributes), in first-row
    order. A parcel in several parts has a row per part with the same attributes."""
    out = {}
    for attrs, geom in features(snapshot_dir):
        if not keep(attrs):
            continue
        apn = attrs["APN"]
        if apn in out:
            out[apn][1].append(geom)
        else:
            out[apn] = (attrs, [geom])
    return out


def text(value):
    return (value or "").strip() if isinstance(value, str) or value is None else str(value)


def number(value):
    """An int from an int, a digit string or None (0 when blank or not a number)."""
    if isinstance(value, int):
        return value
    t = text(value)
    return int(t) if t.isdigit() else 0


def deed_date(attrs):
    """C_DED_DT (yyyymmdd) as (year, month, day); None when blank or malformed."""
    t = text(attrs.get("C_DED_DT"))
    if len(t) != 8 or not t.isdigit():
        return None
    y, m, d = int(t[:4]), int(t[4:6]), int(t[6:])
    return (y, m, d) if 1850 <= y <= 2100 and 1 <= m <= 12 and 1 <= d <= 31 else None


def deed_year(attrs):
    """C_DED_DT's year; None when blank or malformed."""
    date = deed_date(attrs)
    return date[0] if date else None


def json_text(geom):
    return json.dumps(geom, separators=(",", ":"))
