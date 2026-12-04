"""San Diego ad valorem rates by tax rate area, from the Auditor and Controller's "Tax Rate by Tax
Rate Area" workbook (config.RATES_XLSX). The sheet lays the table out as side-by-side (TRA, RATE)
column pairs under a title, a "FISCAL YEAR yyyy-yy" line and a TRA/RATE header; areas are
unpadded ("1", "1051") and rates are percents. The parcel layer pads the area to 5 digits.

The table is the block of rows under the header, down to the first row with a blank first cell. The
FY2025-26 workbook also holds 13 stray cells below that block, out of line with the table, whose
rates disagree with the published PDF (tralist.pdf: TRA 01173 is 1.18748, the stray cell 1.13781);
every rate in the block matches the PDF."""
import re

import xlsx

from . import config

MIN_AREAS = 5000  # the FY2025-26 book lists 5,165


def table(rows):
    """The table's rows: after the first row starting "TRA", up to the first row with a blank first cell."""
    rows = iter(rows)
    for row in rows:
        if row and row[0].strip() == "TRA":
            break
    for row in rows:
        if not row or not row[0].strip():
            return
        yield row


def pairs(rows):
    """(area, percent) for every TRA/RATE pair in the table's rows."""
    for row in table(rows):
        for i in range(0, len(row) - 1, 2):
            area, rate = row[i].strip(), row[i + 1].strip()
            if area.isdigit() and rate:
                yield area, float(rate)


def load(path):
    """{5-digit TRA: rate as a fraction}. SystemExit unless the sheet says it is the configured
    fiscal year and lists at least MIN_AREAS areas, each once."""
    rows = list(xlsx.rows(path, config.RATES_SHEET))
    years = {m[1] for row in rows for c in row if (m := re.fullmatch(r"FISCAL YEAR (\d{4}-\d{2})", c.strip()))}
    if years != {config.RATES_FISCAL_YEAR}:
        raise SystemExit(f"{path}: fiscal year {sorted(years)}, expected {config.RATES_FISCAL_YEAR}")
    out = {}
    for area, pct in pairs(rows):
        key = area.zfill(5)
        if key in out:
            raise SystemExit(f"{path}: tax rate area {key} listed twice")
        out[key] = round(pct / 100, 9)
    if len(out) < MIN_AREAS:
        raise SystemExit(f"{path}: {len(out)} tax rate areas, expected at least {MIN_AREAS}")
    return out
