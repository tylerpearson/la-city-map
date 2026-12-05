"""Ad valorem rates by tax rate area from the Auditor-Controller's "Multi-Year Tax Rates" book.

Each area's detail lines ("001-001", tax code, value base, bill rate, description: the 1% Prop 13
mandate and each voter-approved bond) end in a total line ("TRA 001-001", 7, 1.062300, "Net of All").
load_rates reads both and refuses a book whose totals don't equal their details' sums, whose count
of areas differs from its own "TOTAL TRA'S WITH TAXRATE", whose tax year isn't the one asked for,
or whose rates sit on a value base other than 7 (net of all exemptions). Rates are percent of net
taxable value (1.062300 is 1.0623%). Fixed charges and special assessments are on the bill only.

The parcel layer writes an area as six digits ("001001"); the book as "001-001".
"""
import re

from . import pdftext

AREA = re.compile(r"\d{3}-\d{3}")
RATE = re.compile(r"\d*\.\d{6}")
NET_OF_ALL = "7"  # value base: net of all exemptions


def parse(pages):
    """(tax year, {area: total}, {area: detail sum}, stated area count) from the book's pages."""
    year = stated = None
    totals, details, bases = {}, {}, set()
    for page in pages:
        for line in page:
            text = " ".join(line)
            m = re.fullmatch(r"Tax Year: (\d{4})", text)
            if m:
                year = int(m.group(1))
            m = re.fullmatch(r"TOTAL TRA'S WITH TAXRATE ([\d,]+)", text)
            if m:
                stated = int(m.group(1).replace(",", ""))
            m = re.match(r"TRA\s+(\d{3}-\d{3}) (\d+) (\d*\.\d{6})\b", text)
            if m:
                bases.add(m.group(2))
                totals[m.group(1)] = float(m.group(3))
                continue
            if len(line) >= 4 and AREA.fullmatch(line[0]) and RATE.fullmatch(line[3]):
                bases.add(line[2])
                details[line[0]] = details.get(line[0], 0.0) + float(line[3])
    return year, totals, details, stated, bases


def load_rates(path, tax_year=None):
    """{six-digit area: rate as a fraction} from the book's PDF; SystemExit when the book doesn't
    check out (module docstring)."""
    year, totals, details, stated, bases = parse(pdftext.pages(path.read_bytes()))
    off = sorted(a for a in totals if abs(details.get(a, 0.0) - totals[a]) > 5e-7)
    problems = []
    if off or set(details) != set(totals):
        problems.append(f"{len(off)} totals differ from their details (e.g. {off[:5]}),"
                        f" {len(set(details) ^ set(totals))} areas in only one of them")
    if stated is None or stated != len(totals):
        problems.append(f"{len(totals):,} areas read, the book states {stated}")
    if tax_year is not None and year != tax_year:
        problems.append(f"tax year {year}, expected {tax_year}")
    if bases != {NET_OF_ALL}:
        problems.append(f"value bases {sorted(bases)}")
    if problems:
        raise SystemExit(f"{path.name}: " + "; ".join(problems))
    return {area.replace("-", ""): round(rate / 100, 8) for area, rate in totals.items()}
