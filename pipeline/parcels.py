"""One display record per roll row: what kind of property it is, its tax bill, and (for
comparable houses) its bill at an estimated market value."""
import math
import re
import statistics
from collections import defaultdict
from dataclasses import dataclass

import config
import fire

# Single-family houses that can be compared side by side. Other 01xx codes include
# condos (010C) and variants the Assessor hasn't documented publicly.
HOUSE_CODES = {"0100", "0101"}

# Attributes carried into the map tiles; everything else lives in the block files.
TILE_PROPS = ("kind", "addr", "by", "tax", "tpsf", "gap", "blk", "ex", "units", "hox", "nq", "share", "burned")

# The market estimate's props: set together by MarketEstimator.apply, dropped together by
# quality.flag. `share` is tax as a percent of mktTax.
ESTIMATE_KEYS = ("mkt", "mktTax", "gap", "share")

DEFAULT_TRA = "00004"  # City of Los Angeles, used when a parcel's rate area is unknown

# A 2024+ base year under this share of the median $/sq ft of its COMPS_K nearest sales wasn't set
# by a sale at market (a base-value transfer, a family transfer): it is left out of the comps. 0.25
# is the top of the trough between the county's two modes of that ratio. A sale with fewer than
# COMPS_K others in reach is kept: too few to judge it by.
NON_MARKET_SHARE = 0.25


# ---------- row helpers ----------

def is_comparable_house(row, burned=False):
    """A standing single-family house with a size and value on record: a burned lot is not one."""
    return (row["UseCode"] in HOUSE_CODES and (row["SQFTmain"] or 0) > 400
            and (row["Roll_ImpValue"] or 0) > 0 and not row["Roll_RealEstateExemp"]
            and (row["Units"] or 1) <= 1 and not burned)


def remodeled(row):
    yb, eff = row["YearBuilt"] or "", row["EffectiveYearBuilt"] or ""
    return yb.isdigit() and eff.isdigit() and int(eff) > int(yb) + 10


def base_year(row):
    try:
        return int(row["Roll_LandBaseYear"])
    except (TypeError, ValueError):
        return None


def address(row):
    parts = [str(row["SitusHouseNo"] or ""), (row["SitusFraction"] or "").strip(),
             (row["SitusDirection"] or "").strip(), (row["SitusStreet"] or "").strip()]
    unit = (row["SitusUnit"] or "").strip()
    text = " ".join(p for p in parts if p).title()
    text = re.sub(r"(?<=\d)[A-Za-z]+", lambda m: m[0].lower(), text)  # "6Th St" -> "6th St"
    return f"{text} #{unit}" if unit else text


def city(row):
    """SitusCity in title case, without the trailing state ("LOS ANGELES CA" -> "Los Angeles")."""
    words = (row["SitusCity"] or "").split()
    if words and words[-1] == "CA":
        words.pop()
    return " ".join(words).title()


def kind_of(row, burned=False):
    """h: comparable house, a: apartments, c: commercial/industrial, o: everything else."""
    if is_comparable_house(row, burned):
        return "h"
    return {"R-I": "a", "C/I": "c"}.get(row["UseType"], "o")


def claims_homeowners_exemption(row):
    """The roll's homeowner's exemption, which an owner claims on the home they live in.
    (RecordingDate can't show a transfer without a reset: it also moves on refinances.)"""
    return (row["Roll_HomeOwnersExemp"] or 0) > 0


def assessed(row):
    return (row["Roll_LandValue"] or 0) + (row["Roll_ImpValue"] or 0)


def roll_center(row):
    """The roll's (lon, lat), or None when it has none."""
    lon, lat = row["CENTER_LON"], row["CENTER_LAT"]
    return (lon, lat) if lon and lat else None


def zip5(row):
    z = (row["SitusZIP5"] or "").strip()
    return z if len(z) == 5 and z.isdigit() else None


def block_key(row):
    """{dir-}{street-slug}-{hundred}-{even|odd}-{zip5}; dir is the street's N/S/E/W prefix when it
    has one. The ZIP is always the last part."""
    n, street, z = row["SitusHouseNo"], (row["SitusStreet"] or "").strip(), zip5(row)
    if not n or not street or not z:
        return None
    direction = (row["SitusDirection"] or "").strip().lower()
    slug = "-".join(p for p in (direction, street.lower().replace(" ", "-")) if p)
    side = "even" if n % 2 == 0 else "odd"
    return f"{slug}-{(n // 100) * 100}-{side}-{z}"


# ---------- records ----------

@dataclass(slots=True)
class Parcel:
    ain: str
    props: dict                        # display record; TILE_PROPS go into the tiles
    rate: float                        # ad valorem rate as a fraction
    sort_key: tuple                    # (street, house number, AIN): public ids follow this order
    house_no: int | None
    city: str
    center: tuple | None = None        # (lon, lat)
    sale_ppsf: float | None = None     # assessed $/sqft when this is a recent house sale at market
    assessed: int = 0                  # land + improvements, before exemptions
    comp_sqft: float | None = None     # median sq ft of the sales that priced it
    area: str | None = None            # areas.Areas name of the center's area; never in props or tiles


def from_row(row, rates, perimeters=None, center=None):
    """A Parcel with everything but the market estimate, which needs every comp first. `center`
    (lon, lat) defaults to the roll's. With fire `perimeters` (fire.Perimeters), a burned lot
    carries its fire's name as `burned` and keeps no building facts: no size (so no tax per sq ft),
    year built, bedrooms or bathrooms. A burned house lot keeps its block key and homeowner's
    exemption, so it shows on its block."""
    center = center or roll_center(row)
    burn = fire.burned(row, center, perimeters) if perimeters and center else None
    sqft = 0 if burn else row["SQFTmain"] or 0
    rate = rates.get(row["TaxRateArea"], rates[DEFAULT_TRA]) / 100
    tax = round((row["netTaxableValue"] or 0) * rate)
    props = {"kind": kind_of(row, burn), "addr": address(row), "by": base_year(row), "tax": tax, "sqft": sqft,
             "yb": int(row["YearBuilt"]) if (row["YearBuilt"] or "").isdigit() and not burn else None,
             "bd": None if burn else row["Bedrooms"], "ba": None if burn else row["Bathrooms"]}
    if burn:
        props["burned"] = burn
    if props["kind"] == "a" and (row["Units"] or 0) > 1:
        props["units"] = row["Units"]
    if row["isTaxableParcel"] != "Y" or row["Roll_RealEstateExemp"]:
        props["ex"] = True
    elif sqft > 400:
        props["tpsf"] = round(tax / sqft, 2)  # any building, not just comparable houses
    sale_ppsf = None
    if props["kind"] == "h" or (burn and row["UseCode"] in HOUSE_CODES):  # a house, standing or burned
        if claims_homeowners_exemption(row):
            props["hox"] = 1  # left out when false, to keep tiles and block files small
        key = block_key(row)
        if key:
            props["blk"] = key
    if props["kind"] == "h":
        props["remod"] = remodeled(row)
        if props["by"] and props["by"] >= config.RECENT_SALE_FROM:
            sale_ppsf = assessed(row) / sqft
    return Parcel(
        ain=row["AIN"], props=props, rate=rate,
        sort_key=(row["SitusStreet"] or "", row["SitusHouseNo"] or 0, row["AIN"]),
        house_no=row["SitusHouseNo"], city=city(row),
        center=center, sale_ppsf=sale_ppsf, assessed=assessed(row),
    )


# ---------- market estimate ----------

class MarketEstimator:
    """Median assessed $/sqft of the K nearest recent house sales, on a coarse grid. A recent base
    year far below its neighbors' (NON_MARKET_SHARE) is not a sale at market: it is dropped from
    the comps (its sale_ppsf becomes None) and the house is estimated like any other."""

    CELL = 0.004  # degrees, roughly 400 m

    def __init__(self, parcels):
        self.kx = math.cos(math.radians(34.1))
        candidates = [p for p in parcels if p.sale_ppsf is not None and p.center]
        everyone = self._grid(candidates)
        # Each sale is judged against all candidates in one pass, so the result doesn't depend
        # on order.
        rejected = [p for p in candidates if self._non_market(everyone, p)]
        for p in rejected:
            p.sale_ppsf = None
        self.non_market = len(rejected)
        kept = [p for p in candidates if p.sale_ppsf is not None]
        self.grid = self._grid(kept)
        self.count = len(kept)

    def _cell(self, c):
        return int(c[0] // self.CELL), int(c[1] // self.CELL)

    def _grid(self, sales):
        grid = defaultdict(list)
        for p in sales:
            grid[self._cell(p.center)].append(p)
        return grid

    def _nearest(self, grid, c, skip=None):
        """The COMPS_K sales nearest c, nearest first, leaving out `skip`."""
        cx, cy = self._cell(c)
        for reach in (1, 2, 4):
            near = [p for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1)
                    for p in grid.get((cx + dx, cy + dy), ()) if p is not skip]
            if len(near) >= config.COMPS_K:
                break
        near.sort(key=lambda p: ((c[0] - p.center[0]) * self.kx) ** 2 + (c[1] - p.center[1]) ** 2)
        return near[: config.COMPS_K]

    def _non_market(self, grid, sale):
        near = self._nearest(grid, sale.center, skip=sale)
        return len(near) >= config.COMPS_K and sale.sale_ppsf < NON_MARKET_SHARE * statistics.median(p.sale_ppsf for p in near)

    def comps(self, c):
        """(median $/sqft, median sq ft) of the sales nearest c, or None when there are none."""
        near = self._nearest(self.grid, c)
        if not near:
            return None
        return (statistics.median(p.sale_ppsf for p in near),
                statistics.median(p.props["sqft"] for p in near))

    def apply(self, parcel):
        """Add the market value, the bill at that value, the gap and the share (tax as a percent of
        the bill at market) to a comparable house. A house whose tax was set by a recent sale at
        market already pays about a new buyer's tax: its own taxable value is the market value,
        its gap is 0 and its share 100."""
        props = parcel.props
        if props["kind"] != "h" or not parcel.center or parcel.rate <= 0:  # a few rate areas list no rate
            return
        if parcel.sale_ppsf is not None:
            props["mkt"] = int(round(props["tax"] / parcel.rate, -3))
            props["mktTax"], props["gap"] = props["tax"], 0
        else:
            comps = self.comps(parcel.center)
            if not (comps and comps[0]):
                return
            ppsf, parcel.comp_sqft = comps
            props["mkt"] = int(round(ppsf * props["sqft"], -3))
            props["mktTax"] = round(props["mkt"] * parcel.rate)
            props["gap"] = props["mktTax"] - props["tax"]
        if props["mktTax"] > 0:
            props["share"] = round(100 * props["tax"] / props["mktTax"])


def tile_props(props):
    return {k: props[k] for k in TILE_PROPS if props.get(k) is not None}
