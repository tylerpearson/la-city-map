"""Readers for San Diego's raw files (fetch.py): the parcel file, streamed in objectid order.

A parcel row with no APN is a SanGIS polygon the Assessor's record doesn't cover yet (a pending
parcel): it has no values and is skipped. An APN on more than one row (a handful) is one parcel:
its first row's attributes, and every row's polygon merged into one shape."""
import gzip
import json
from collections import Counter


class ParcelFile:
    """The stored parcel layer. rows() counts what it skips (no_apn, repeats); shapes() needs the
    repeats, so it reads them first when rows() hasn't run."""

    def __init__(self, path):
        self.path = path
        self.no_apn = 0
        self.repeats = None  # {apn: rows after its first}

    def _lines(self):
        with gzip.open(self.path, "rt") as f:
            for line in f:
                yield json.loads(line)

    def rows(self):
        """Each parcel's first row: (attributes dict, shape dict or None)."""
        seen, repeats, self.no_apn = set(), Counter(), 0
        for row in self._lines():
            apn = row.get("apn")
            if not apn:
                self.no_apn += 1
                continue
            if apn in seen:
                repeats[apn] += 1
                continue
            seen.add(apn)
            shape = row.pop("shape", None)
            yield row, shape
        self.repeats = dict(repeats)

    def shapes(self, keep):
        """(apn, geometry JSON text) for every parcel in `keep` that has a polygon, in file order (a
        repeated APN at its last row)."""
        if self.repeats is None:
            for _ in self.rows():
                pass
        pending = {}
        for row in self._lines():
            apn = row.get("apn")
            if apn not in keep:
                continue
            shape = row.get("shape")
            if apn in self.repeats:
                parts = pending.setdefault(apn, [])
                parts.append(shape)
                if len(parts) <= self.repeats[apn]:
                    continue
                shape = merge(parts)
            if shape:
                yield apn, json.dumps(shape, separators=(",", ":"))


def merge(shapes):
    """One Polygon or MultiPolygon from several (None and repeated parts dropped); None if none."""
    parts = []
    for s in shapes:
        if not s:
            continue
        for p in (s["coordinates"] if s["type"] == "MultiPolygon" else [s["coordinates"]]):
            if p not in parts:
                parts.append(p)
    if not parts:
        return None
    return {"type": "Polygon", "coordinates": parts[0]} if len(parts) == 1 else \
        {"type": "MultiPolygon", "coordinates": parts}
