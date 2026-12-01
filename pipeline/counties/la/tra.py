"""Ad valorem tax rates by tax rate area, from the Auditor-Controller's TRA file.

The file lists one row per (area, levy) with the rate in percent; an area's total
rate is the sum of its rows. Area codes are unpadded ("4") while the roll pads
them to five digits ("00004").
"""
import csv
from pathlib import Path


def load_rates(path):
    totals = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            area, rate = (row.get("Area") or "").strip(), (row.get("Rate") or "").strip()
            if not area.isdigit():
                continue  # footer lines
            try:
                totals[area] = totals.get(area, 0.0) + float(rate)
            except ValueError:
                continue
    return {area.zfill(5): round(total, 6) for area, total in totals.items()}
