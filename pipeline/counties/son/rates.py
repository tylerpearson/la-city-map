"""Ad valorem rates by tax rate area from the Auditor-Controller-Treasurer-Tax Collector's
"Multi-Year Tax Rates" book (config.RATES_URL; its "Tax Year: 2026" is the FY2026-27 bill).

Each area's block lists its levies (area, tax code, value base, bill rate, description), then a
"TRA ddd-ddd 7 r Net of All" total line: the 1% Prop 13 rate plus voter-approved debt, in percent
of net taxable value. load() reads the totals, refuses a book whose levy lines don't add up to
their total, whose value base isn't 7 (land and improvements, net of all exemptions) or whose area
count differs from the book's own "TOTAL TRA'S WITH TAXRATE", and returns rates as fractions keyed
by the parcel layer's six-digit TaxRateArea ("001000"). Fixed charges and special assessments are
on the bill only, not in the book, and are not included.
"""
import re

from . import pdf

AREA = re.compile(r"\d{3}-\d{3}")
RATE = re.compile(r"\d*\.\d{6}")
VALUE_BASE = "7"   # the book's value base for every levy: net of all exemptions
TOLERANCE = 5e-7   # the book prints six decimals


def is_levy(line):
    """A levy line: area, tax code, value base, bill rate, description."""
    return AREA.fullmatch(line[0]) is not None and len(line) >= 5 and RATE.fullmatch(line[3]) is not None


def parse(pages):
    """(totals {area: percent}, levy sums {area: percent}, the book's own area count, tax years)."""
    totals, sums, count, years = {}, {}, None, set()
    for page in pages:
        for line in page:
            head = line[0]
            if head.startswith("TaxYear:") or head.startswith("Tax Year:"):
                years.add(head.split(":")[1].strip())
            elif head.startswith("TRA ") and AREA.fullmatch(head[4:]):
                area = head[4:]
                rate = next((c for c in line[1:] if RATE.fullmatch(c)), None)
                if rate is None:
                    raise SystemExit(f"rate book: no total rate on {line}")
                base = line[1] if len(line) > 2 else VALUE_BASE  # an area with no levies prints none
                if base != VALUE_BASE:
                    raise SystemExit(f"rate book: {area} total has value base {base}, expected {VALUE_BASE}")
                totals[area] = float(rate)
            elif is_levy(line):
                if line[2] != VALUE_BASE:
                    raise SystemExit(f"rate book: {head} levy {line[1]} has value base {line[2]}, expected {VALUE_BASE}")
                sums[head] = sums.get(head, 0.0) + float(line[3])
            elif head == "TOTAL TRA'S WITH TAXRATE" and len(line) > 1:
                count = int(line[1])
    return totals, sums, count, years


def load(path, tax_year):
    """{six-digit area: rate as a fraction} from the book's PDF (SystemExit on any mismatch)."""
    totals, sums, count, years = parse(pdf.pages(path.read_bytes()))
    if years != {str(tax_year)}:
        raise SystemExit(f"{path.name}: tax year {sorted(years)}, expected {tax_year}")
    off = sorted(a for a, r in totals.items() if abs(sums.get(a, 0.0) - r) > TOLERANCE)
    with_rate = sum(r > 0 for r in totals.values())
    if off or with_rate != count:
        raise SystemExit(f"{path.name}: {len(off)} areas whose levies don't add up (e.g. {off[:5]}); "
                         f"{with_rate} areas with a rate, the book says {count}")
    return {a.replace("-", ""): round(r / 100, 8) for a, r in totals.items() if r > 0}


def levy_areas(pages):
    """{tax code: set of six-digit areas that levy it}, from the book's pages."""
    out = {}
    for page in pages:
        for line in page:
            if is_levy(line):
                out.setdefault(line[1], set()).add(line[0].replace("-", ""))
    return out


def load_levy_areas(path):
    return levy_areas(pdf.pages(path.read_bytes()))
