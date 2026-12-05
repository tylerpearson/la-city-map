"""Readers for Sonoma's raw files (data/raw/son/, fetched by fetch.py): the parcel archive as one
roll row and one GeoJSON shape per APN, and the ZIP code areas as a point index."""
import json
from datetime import date, datetime, timedelta, timezone

import shapes

from . import snapshot

# The layer's dates are local midnight in Sonoma, served as epoch ms. Its dateFieldsTimeReference is
# "Pacific Standard Time" with respectsDaylightSaving, and the server applies TODAY's daylight rules
# (second Sunday of March to first Sunday of November, since 2007) to every year: a date inside that
# window comes back at 07:00 UTC, any other at 08:00 UTC. Neither a fixed UTC-8 offset (every summer
# date a day early) nor zoneinfo's historical rules (a March or late-October date before 2007 a day
# early) inverts that; the server's own rule does.
STANDARD, DAYLIGHT = timedelta(hours=-8), timedelta(hours=-7)


def _nth_sunday(year, month, n):
    first = date(year, month, 1)
    return first + timedelta(days=(6 - first.weekday()) % 7 + 7 * (n - 1))


def _server_offset(utc):
    """The UTC offset the server used for `utc`: daylight time under the current US rule, any year."""
    start = datetime.combine(_nth_sunday(utc.year, 3, 2), datetime.min.time(), timezone.utc) + timedelta(hours=10)
    end = datetime.combine(_nth_sunday(utc.year, 11, 1), datetime.min.time(), timezone.utc) + timedelta(hours=9)
    return DAYLIGHT if start <= utc < end else STANDARD


def day(ms):
    """An ArcGIS date (epoch milliseconds) as a calendar date in Sonoma; None when null."""
    if ms is None:
        return None
    utc = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=ms)
    return (utc + _server_offset(utc)).date()


def parcels(directory):
    """({APN: attributes}, {APN: GeoJSON geometry text}) over the archive, APN order. An APN drawn
    as several polygons (4 do, one per level) keeps its first row's attributes and joins its
    polygons into one MultiPolygon."""
    rows, polys = {}, {}
    for f in snapshot.features(directory):
        a = f["attributes"]
        apn = (a.get("APN") or "").strip()
        if not apn:
            continue
        rows.setdefault(apn, a)
        geom = snapshot.geojson_geometry(f.get("geometry"))
        if geom:
            polys.setdefault(apn, []).append(geom)
    geoms = {}
    for apn, parts in polys.items():
        if len(parts) == 1:
            geom = parts[0]
        else:
            geom = {"type": "MultiPolygon", "coordinates": [
                poly for g in parts for poly in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]])]}
        geoms[apn] = json.dumps(geom, separators=(",", ":"))
    order = sorted(rows)
    return {apn: rows[apn] for apn in order}, geoms


class Zips:
    """The ZIP code holding a point, from the County's ZIP code areas."""

    def __init__(self, directory):
        regions = []
        for f in snapshot.features(directory):
            z = (f["attributes"].get("ZIPCODE") or "").strip()
            geom = snapshot.geojson_geometry(f.get("geometry"))
            if len(z) == 5 and z.isdigit() and geom:
                regions.append(shapes.Region(z, geom))
        self.index = shapes.RegionIndex(regions)

    def at(self, pt):
        return self.index.find(pt) if pt else None
