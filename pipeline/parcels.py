"""One display record per roll record (counties.base.RollRecord): what kind of property it is, its
tax bill, and (for comparable houses) its bill at an estimated market value. County facts come in
through the record and the CountyConfig (`cfg`); nothing here reads a county's roll fields."""
import math
import re
import statistics
from collections import defaultdict
from dataclasses import dataclass

import config
import fire

# Attributes carried into the map tiles; everything else lives in the block files. tile_props adds
# the region id as `rg`.
TILE_PROPS = ("kind", "addr", "by", "tax", "tpsf", "gap", "blk", "ex", "units", "hox", "nq", "share", "burned")

# The market estimate's props: set together by MarketEstimator.apply, dropped together by
# quality.flag. `share` is tax as a percent of mktTax.
ESTIMATE_KEYS = ("mkt", "mktTax", "gap", "share")

# The props in whole dollars, wherever they are published (tiles, blocks.HOUSE_PROPS,
# search_index.ENTRY_FIELDS). A large building's runs to 10 digits, so tools/check_build.py
# exempts these, and only these, from reading a long integer as a parcel number.
DOLLAR_PROPS = ("tax", "tv", "mkt", "mktTax", "gap")

KINDS_BY_GROUP = {"res_income": "a", "ci": "c"}

# props["ex"], the parcel's exemption state (exempt_state); a taxed parcel has no `ex`.
EXEMPT, MAY_BE_EXEMPT = True, "may"


# ---------- record helpers ----------

def exempt_state(rec):
    """EXEMPT when nothing on the parcel is taxable: the roll says so, or exemptions other than the
    homeowner's take all of its value. A value the homeowner's $7,000 alone takes is a placeholder
    (LA's $5 and $5), not an exemption: the house stays taxed, and quality.flag marks it.
    MAY_BE_EXEMPT when the roll taxes it but its tax is unknown: the roll marks an exemption with
    no amount (rec.exempt_unknown), or its rate area levies nothing. None for a taxed parcel,
    partly exempt or not: it pays tax on its net taxable value."""
    if not rec.taxable or (rec.net_taxable <= 0 and rec.land + rec.imp > 0 and (rec.re_exempt or not rec.hox)):
        return EXEMPT
    if rec.exempt_unknown or rec.rate <= 0:
        return MAY_BE_EXEMPT
    return None


def is_comparable_house(rec, burned=False):
    """A standing, taxed single-family house with a size and value on record: a burned lot is not
    one, nor is a parcel that is or may be exempt."""
    return (rec.house_use and rec.sqft > 400 and rec.imp > 0 and exempt_state(rec) is None
            and (rec.units or 1) <= 1 and not burned)


# A later improvement base year is a rebuild when the building's year built or effective year is
# within this many years of it; otherwise it is an addition, and the land's year shows.
REBUILD_YEARS = 2


def _later_imp_year(rec):
    """The improvements' base year when it is later than the land's; else None."""
    land_year, imp_year = rec.base_year, rec.imp_base_year
    if land_year is None or imp_year is None or imp_year <= land_year:
        return None
    return imp_year


def shown_year(rec):
    """The year a parcel shows as "Tax set in": its land's base year, or its improvements' when
    they are later, carry at least half the assessed value, and the building dates from then (its
    year built or effective year within REBUILD_YEARS): a rebuild, not an addition to an old house."""
    imp_year = _later_imp_year(rec)
    if imp_year is None or rec.imp < rec.land:
        return rec.base_year
    rebuilt = any(y and abs(y - imp_year) <= REBUILD_YEARS for y in (rec.yb, rec.eff_yb))
    return imp_year if rebuilt else rec.base_year


def held_year(rec):
    """The base year of the assessed value as a whole: with a later improvement base year, the
    land's and improvements' base years weighted by their values, rounded; else the land's. The
    long-held and year-bucket tests use it, so a 1975 lot under a 2019 house is not long-held, and a
    small 2019 addition doesn't make a 1975 house new. None for a pending change of ownership
    (rec.pending): the next roll replaces the value."""
    if rec.pending:
        return None
    imp_year = _later_imp_year(rec)
    if imp_year is None or rec.land + rec.imp <= 0:
        return rec.base_year
    return round((rec.land * rec.base_year + rec.imp * imp_year) / (rec.land + rec.imp))


def capped(year, roll_year):
    """A year no later than the roll's: a sale after the lien date that the county's data already
    values (San Diego, Contra Costa) reads the roll year, as the roll it is shown on."""
    return None if year is None else min(year, roll_year)


def remodeled(rec):
    return rec.yb is not None and rec.eff_yb is not None and rec.eff_yb > rec.yb + 10


def _display(*parts):
    """Non-empty parts joined by spaces, title case, ordinals lower."""
    text = " ".join(p for p in parts if p).title()
    return re.sub(r"(?<=\d)[A-Za-z]+", lambda m: m[0].lower(), text)  # "6Th St" -> "6th St"


def street_name(rec):
    """The street as addresses show it: direction and street, title case ("W 6th St")."""
    return _display(rec.direction.strip(), rec.street.strip())


def address(rec):
    text = " ".join(p for p in (_display(str(rec.house_no or ""), rec.fraction.strip()), street_name(rec)) if p)
    unit = rec.unit.strip()
    return f"{text} #{unit}" if unit else text


def kind_of(rec, burned=False):
    """h: comparable house, a: apartments, c: commercial/industrial, o: everything else."""
    if is_comparable_house(rec, burned):
        return "h"
    return KINDS_BY_GROUP.get(rec.use_group, "o")


def block_key(rec):
    """{dir-}{street-slug}-{hundred}-{even|odd}-{zip5}; dir is the street's N/S/E/W prefix when it
    has one. The ZIP is always the last part."""
    n, street, z = rec.house_no, rec.street.strip(), rec.zip5
    if not n or not street or not z:
        return None
    direction = rec.direction.strip().lower()
    slug = "-".join(p for p in (direction, street.lower().replace(" ", "-")) if p)
    side = "even" if n % 2 == 0 else "odd"
    return f"{slug}-{(n // 100) * 100}-{side}-{z}"


# ---------- records ----------

@dataclass(slots=True)
class Parcel:
    pid: str                           # the roll's parcel id; never in props, tiles or any output
    props: dict                        # display record; TILE_PROPS go into the tiles
    rate: float                        # ad valorem rate as a fraction
    sort_key: tuple                    # (street, house number, pid): public ids follow this order
    house_no: int | None
    city: str
    center: tuple | None = None        # (lon, lat)
    sale_ppsf: float | None = None     # assessed $/sqft when this is a recent house sale at market
    assessed: int = 0                  # land + improvements, before exemptions
    comp_sqft: float | None = None     # median sq ft of the sales that priced it
    comp_count: int | None = None      # how many sales priced it; 0 when none is within reach
    held_year: int | None = None       # held_year(rec): what long-held and year buckets test
    pending: bool = False              # rec.pending: no new buyer's tax (quality.flag), no year group
    area: str | None = None            # the county's area name at the center; never in props or tiles
    street: str = ""                   # street_name(rec); never in props or tiles


def from_record(rec, cfg, perimeters=None, center=None):
    """A Parcel with everything but the market estimate, which needs every comp first. `center`
    (lon, lat) defaults to the record's. With fire `perimeters` (fire.Perimeters), a burned lot
    carries its fire's name as `burned` and keeps no building facts: no size (so no tax per sq ft),
    year built, bedrooms or bathrooms. A burned house lot keeps its block key and homeowner's
    exemption, so it shows on its block. A parcel that may be exempt shows no tax or taxable value:
    neither is known."""
    center = center or rec.center
    burn = fire.burned(rec, center, perimeters) if perimeters and center else None
    sqft = 0 if burn else rec.sqft
    exempt = exempt_state(rec)
    unknown = exempt == MAY_BE_EXEMPT
    tax = None if unknown else round(rec.net_taxable * rec.rate)
    # `tv` is the taxable value the rate is applied to, so tv × rate is tax. Not a tile prop.
    props = {"kind": kind_of(rec, burn), "addr": address(rec), "by": capped(shown_year(rec), cfg.roll_year),
             "tax": tax,
             "tv": None if unknown else rec.net_taxable, "sqft": sqft,
             "yb": None if burn else rec.yb,
             "bd": None if burn else rec.beds, "ba": None if burn else rec.baths}
    if burn:
        props["burned"] = burn
    if props["kind"] == "a" and (rec.units or 0) > 1:
        props["units"] = rec.units
    if exempt is not None:
        props["ex"] = exempt
    elif sqft > 400:
        props["tpsf"] = round(tax / sqft, 2)  # any building, not just comparable houses
    sale_ppsf = None
    assessed = rec.land + rec.imp
    if props["kind"] == "h" or (burn and rec.house_use):  # a house, standing or burned
        if rec.hox:
            props["hox"] = 1  # left out when false, to keep tiles and block files small
        key = block_key(rec)
        if key:
            props["blk"] = key
    if props["kind"] == "h":
        props["remod"] = remodeled(rec)
        # A change of ownership sets the land's base year; a rebuild's later improvement year is
        # no sale. Comps are sales from recent_sale_from to the roll's lien date in every region.
        if (rec.market_reset and not rec.pending and rec.base_year
                and cfg.recent_sale_from <= rec.base_year <= cfg.roll_year):
            sale_ppsf = assessed / sqft
    return Parcel(
        pid=rec.pid, props=props, rate=rec.rate,
        sort_key=(rec.street, rec.house_no or 0, rec.pid),
        house_no=rec.house_no, city=rec.city,
        center=center, sale_ppsf=sale_ppsf, assessed=assessed, street=street_name(rec),
        held_year=capped(held_year(rec), cfg.roll_year), pending=rec.pending,
    )


# ---------- market estimate ----------

class MarketEstimator:
    """Median assessed $/sqft of the K nearest recent house sales within config.COMPS_REACH_KM, on a
    coarse grid. A recent base year far below its neighbors' (is_non_market) is not a sale at
    market: it is dropped from the comps (its sale_ppsf becomes None) and the house is estimated
    like any other."""

    CELL = 0.004  # degrees, roughly 400 m
    KM_PER_DEGREE = 111.32

    def __init__(self, parcels, cfg):
        self.kx = math.cos(math.radians(cfg.latitude))
        self.non_market_share = cfg.non_market_share
        self.non_market_hox_share = cfg.non_market_hox_share
        # Squares of cells to scan, the last reaching COMPS_REACH_KM on its shorter (east-west) side.
        cell_km = self.CELL * self.KM_PER_DEGREE * self.kx
        self.reaches = (1, 2, max(4, math.ceil(config.COMPS_REACH_KM / cell_km)))
        self.reach2 = (config.COMPS_REACH_KM / self.KM_PER_DEGREE) ** 2  # in squared degrees of latitude
        candidates = [p for p in parcels if p.sale_ppsf is not None and p.center]
        everyone = self._grid(candidates)
        # Each sale is judged against all candidates in one pass, so the result doesn't depend
        # on order.
        rejected = [p for p in candidates
                    if self.is_non_market(self.ratio(everyone, p), p.props.get("hox"))]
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
        """The COMPS_K sales nearest c within COMPS_REACH_KM, nearest first, leaving out `skip`."""
        cx, cy = self._cell(c)
        for reach in self.reaches:
            near = [p for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1)
                    for p in grid.get((cx + dx, cy + dy), ()) if p is not skip]
            if len(near) >= config.COMPS_K:
                break
        dist = [(((c[0] - p.center[0]) * self.kx) ** 2 + (c[1] - p.center[1]) ** 2, i, p)
                for i, p in enumerate(near)]
        return [p for d, _, p in sorted(t for t in dist if t[0] <= self.reach2)][: config.COMPS_K]

    def ratio(self, grid, sale):
        """A recent sale's $/sq ft over the median of its nearest other sales in `grid`, or None
        with fewer than config.COMPS_MIN of them."""
        near = self._nearest(grid, sale.center, skip=sale)
        if len(near) < config.COMPS_MIN:
            return None
        return sale.sale_ppsf / statistics.median(p.sale_ppsf for p in near)

    def is_non_market(self, ratio, hox):
        """Whether a recent base year at `ratio` to its neighbors (None: untested) was not set by a
        sale at market: under non_market_share, or under non_market_hox_share with the homeowner's
        exemption (`hox`), the mark of an owner who already lived there."""
        if ratio is None:
            return False
        return ratio < self.non_market_share or bool(hox) and ratio < self.non_market_hox_share

    def comps(self, c):
        """(median $/sqft, median sq ft, how many sales) of the sales nearest c, or None when there
        are none."""
        near = self._nearest(self.grid, c)
        if not near:
            return None
        return (statistics.median(p.sale_ppsf for p in near),
                statistics.median(p.props["sqft"] for p in near), len(near))

    def apply(self, parcel):
        """Add the market value, the bill at that value, the gap and the share (tax as a percent of
        the bill at market) to a comparable house. A house whose tax was set by a recent sale at
        market already pays a new buyer's tax: its market value is its assessed value, its gap is 0
        and its share 100. Every new buyer's tax is the market value less the house's own exemptions
        (assessed - tv), times its rate."""
        props = parcel.props
        if props["kind"] != "h" or not parcel.center:
            return
        if parcel.sale_ppsf is not None:
            props["mkt"] = int(round(parcel.assessed, -3))
            props["mktTax"], props["gap"] = props["tax"], 0
        else:
            comps = self.comps(parcel.center)
            if comps is None:
                parcel.comp_count = 0  # no recent sale within reach: quality.flag says why
                return
            if not comps[0]:
                return
            ppsf, parcel.comp_sqft, parcel.comp_count = comps
            props["mkt"] = int(round(ppsf * props["sqft"], -3))
            exempt = parcel.assessed - props["tv"]  # the roll's exemptions net of fixtures; a new owner gets the same
            props["mktTax"] = round(max(0, props["mkt"] - exempt) * parcel.rate)
            props["gap"] = props["mktTax"] - props["tax"]
        if props["mktTax"] > 0:
            props["share"] = round(100 * props["tax"] / props["mktTax"])


def tile_props(props, region_id):
    """The props the tiles carry, then the region id as `rg` (last)."""
    out = {k: props[k] for k in TILE_PROPS if props.get(k) is not None}
    out["rg"] = region_id
    return out
