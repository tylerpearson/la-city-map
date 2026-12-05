"""Ad valorem rates by tax rate area from the Auditor-Controller's "Detail of Tax Rates" book.

The book lists each area in the "Tax rates by tax rate area" table (area, rate pairs, four to a row)
and again as the first line of its detail, beside COUNTYWIDE TAX. load_rates reads the table and
refuses a book whose detail disagrees with it (the 2024-25 book's detail stops at 98089; the table
runs to 98102). Rates are percent of taxable value (1.0505 is 1.0505%): the 1% countywide tax plus
voter-approved debt. An area the book doesn't list takes its neighbors' rate (nearest_rates). The
land-only "CC WTR LEVY LAND" special rate (0.0019% in most areas) is outside the area's rate in the
book, and fixed charges and assessments are on the bill only; neither is included.

A book older than the roll's fiscal year is brought forward by revise: a bond its district schedule
shows maturing before that year comes off each area whose detail carries it (matured() refuses a
book with such a bond that the county's config doesn't name), and a bond approved after the book
goes on each area whose detail carries its district's lines.
"""
import re
from collections import Counter

from . import pdftext

AREA = re.compile(r"\d{5}")
RATE = re.compile(r"\d\.\d{4}")
MIN_DETAIL = 0.98  # share of the table's areas the detail pages must confirm
NEAR_K = 15        # listed-area parcels around each parcel of an unlisted area (nearest_rates)
CELL = 0.01        # degrees, the neighbor grid


def table_rates(pages):
    """{area: rate} from the "TAX RATES BY TAX RATE AREA" pages."""
    out = {}
    for page in pages:
        if not any("TAX RATES BY TAX RATE AREA" in " ".join(line) for line in page[:3]):
            continue
        for line in page:
            for area, rate in zip(line[::2], line[1::2]):
                if AREA.fullmatch(area) and RATE.fullmatch(rate):
                    out[area] = float(rate)
    return out


def detail_rates(pages):
    """{area: rate} from each area's first detail line ("01001", "1.0505", "COUNTYWIDE TAX", ...)."""
    out = {}
    for page in pages:
        for line in page:
            if len(line) >= 3 and AREA.fullmatch(line[0]) and RATE.fullmatch(line[1]) and line[2] == "COUNTYWIDE TAX":
                out[line[0]] = float(line[1])
    return out


def schedule(pages):
    """[(district, rate, maturity)] from the book's district schedule ("District", "2024/25 Tax Rate",
    "Maturity"): rate in percent, maturity a fiscal year ("2025-26") or "TBD"."""
    out = []
    for page in pages:
        if not page or page[0][:1] != ["District"] or "Maturity" not in page[0]:
            continue
        for line in page[1:]:
            if len(line) == 3 and RATE.fullmatch(line[1]):
                out.append((line[0], float(line[1]), line[2]))
    return out


def area_lines(pages):
    """{area: {detail line: rate in percent}}: each area's detail, from its COUNTYWIDE TAX line to
    the next area's (a page break doesn't end it). A line's first rate is its own; a group's total
    line ("MARTINEZ UNIFIED") is kept too, but no line is both."""
    out, current = {}, None
    for page in pages:
        for line in page:
            if len(line) >= 3 and AREA.fullmatch(line[0]) and RATE.fullmatch(line[1]) and line[2] == "COUNTYWIDE TAX":
                current = out.setdefault(line[0], {})
            elif current is not None and len(line) >= 2 and not AREA.fullmatch(line[0]) and RATE.fullmatch(line[1]):
                current[line[0]] = float(line[1])
    return out


def matured(districts, fiscal_year):
    """District bonds with a rate that the schedule shows maturing before `fiscal_year` ("2026-27"):
    the book levies them, the roll's year doesn't."""
    first = int(fiscal_year[:4])
    return sorted(name for name, rate, maturity in districts
                  if rate > 0 and maturity[:4].isdigit() and int(maturity[:4]) < first)


def revise(rates, lines, drops, adds):
    """(rates, report): `rates` ({area: fraction}) less each `drops` line ({detail line: district})
    where an area's `lines` carry it, plus each of `adds` ([{"line", "rate" (percent), ...}]) on the
    areas whose lines carry its "line". report: per change, the areas it touched."""
    out, report = dict(rates), {}
    for line, district in drops.items():
        hit = [a for a in out if line in lines.get(a, {})]
        for a in hit:
            out[a] = round(out[a] - lines[a][line] / 100, 8)
        report[district] = {"change": "matured", "line": line, "areas": len(hit)}
    for add in adds:
        hit = [a for a in out if add["line"] in lines.get(a, {})]
        for a in hit:
            out[a] = round(out[a] + add["rate"] / 100, 8)
        report[add["name"]] = {"change": "added", "ratePct": add["rate"], "areas": len(hit),
                               "source": add["source"]}
    return out, report


def load_rates(path, expected=None):
    """{five-digit area: rate as a fraction} from the book's PDF; SystemExit when the table and the
    detail pages disagree, or the table doesn't hold `expected` areas."""
    return load_book(path, expected)[0]


def load_book(path, expected=None):
    """(rates as load_rates gives them, area_lines, schedule) from the book's PDF."""
    pages = list(pdftext.pages(path.read_bytes()))
    table, detail = table_rates(pages), detail_rates(pages)
    diff = sorted(area for area, rate in detail.items() if table.get(area) != rate)
    if diff or len(detail) < MIN_DETAIL * len(table):
        raise SystemExit(f"{path.name}: rate table and detail pages disagree ({len(table):,} areas in the"
                         f" table, {len(detail):,} in the detail; e.g. {diff[:5]})")
    if expected is not None and len(table) != expected:
        raise SystemExit(f"{path.name}: {len(table):,} tax rate areas, expected {expected:,}")
    return {area: round(rate / 100, 8) for area, rate in table.items()}, area_lines(pages), schedule(pages)


def nearest_rates(rates, area_of, centers, kx, k=NEAR_K):
    """{area: {"rate", "parcels", "votes"}} for each area in `area_of` ({parcel: area}) that `rates`
    doesn't list (one created after the book): the most common rate among the k nearest parcels in
    listed areas of each of its parcels, pooled over the area. An unlisted area is carved out of the
    ones around it, so it mostly carries their bonds; its series' (city's) most common rate is often
    not its neighbors'. rate is None for an area with no located parcel. Points are (lon, lat); kx
    scales longitude by cos(latitude)."""
    unlisted = {}
    for pid, area in area_of.items():
        if area not in rates:
            unlisted.setdefault(area, []).append(pid)
    grid = {}
    for pid, area in area_of.items():
        c = centers.get(pid)
        if area in rates and c:
            grid.setdefault((int(c[0] // CELL), int(c[1] // CELL)), []).append((c, rates[area]))
    out = {}
    for area, pids in sorted(unlisted.items()):
        votes = Counter()
        for pid in pids:
            c = centers.get(pid)
            if c:
                votes.update(rate for _, rate in _nearest(grid, c, kx, k))
        out[area] = {"rate": max(sorted(votes), key=votes.get) if votes else None, "parcels": len(pids),
                     "votes": {f"{r * 100:.4f}": n for r, n in votes.most_common()}}
    return out


def _nearest(grid, c, kx, k):
    cx, cy = int(c[0] // CELL), int(c[1] // CELL)
    for reach in (1, 2, 4, 8):
        near = [p for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1)
                for p in grid.get((cx + dx, cy + dy), ())]
        if len(near) >= k:
            break
    near.sort(key=lambda p: ((p[0][0] - c[0]) * kx) ** 2 + (p[0][1] - c[1]) ** 2)
    return near[:k]
