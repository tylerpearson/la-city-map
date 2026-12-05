"""Sonoma County downloads, under data/raw/son/ (config.RAW). Each target writes atomically and
skips what is already on disk and verified; one request at a time, since the County's servers also
serve its public map viewers.

Targets (python3 -I pipeline/fetch.py --county son [--only TARGET]):
  parcels  the whole public parcel layer (config.PARCELS_URL): every field, every row, its polygon
           in EPSG:4326, checked against returnCountOnly (snapshot.fetch), with the layer's
           description, metadata (Use Limitations) and field list as served
  zips     the County's ZIP code areas (config.ZIPS_URL), archived the same way
  rates    the FY2026-27 Multi-Year Tax Rates book (config.RATES_URL), checked by rates.load
"""
import shutil
import sys
from pathlib import Path

import net

from . import config, rates, snapshot

ROOT = Path(__file__).resolve().parents[3]
TARGETS = ("parcels", "zips", "rates")


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def fetch_parcels():
    snapshot.fetch(config.PARCELS_URL, ROOT / config.PARCELS_DIR, edit_fields=config.PARCELS_EDIT_FIELDS,
                   extra={"credit": config.CREDIT})


def fetch_zips():
    snapshot.fetch(config.ZIPS_URL, ROOT / config.ZIPS_DIR, extra={"credit": config.CREDIT})


def fetch_rates():
    final = ROOT / config.RATES_FILE
    if not final.exists():
        final.parent.mkdir(parents=True, exist_ok=True)
        part = final.with_name(final.name + ".part")
        part.write_bytes(net.get(config.RATES_URL, timeout=300))
        rates.load(part, config.RATES_TAX_YEAR)  # refuses a book that doesn't check out
        part.replace(final)
        log(f"wrote {final.relative_to(ROOT)}")
    table = rates.load(final, config.RATES_TAX_YEAR)
    log(f"rates: {len(table):,} tax rate areas, FY{config.RATES_FISCAL_YEAR}")


def main(only=None, workers=1):
    steps = {"parcels": fetch_parcels, "zips": fetch_zips, "rates": fetch_rates}
    for target in [only] if only else TARGETS:
        log(f"== {target}")
        steps[target]()
    log(f"disk free: {shutil.disk_usage(ROOT).free / 1e9:.1f} GB")
