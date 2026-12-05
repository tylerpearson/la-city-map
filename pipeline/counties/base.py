"""The county adapter interface: what every county's pipeline adapter hands the shared stage.

A county is a package under pipeline/counties/<id>/ whose adapter module defines COUNTY (County).
The shared stage (stage.py) reads only these types; it never reads a county's raw fields.
See docs/county-architecture.md.
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Protocol


@dataclass(frozen=True)
class CensusSource:
    state: str          # "06"
    county: str         # "037" | "075"
    acs_cache: str      # repo-relative. LA "data/raw/census/acs_la_tracts_v2.json" (exists, read-only); SF "data/raw/sf/census/acs_tracts_v2.json"
    tiger_cache: str    # LA "data/raw/census/tiger_county_tracts.geojson" (exists); SF "data/raw/sf/census/tiger_tracts.geojson"


@dataclass(frozen=True)
class CountyConfig:
    id: str                    # "la" | "sf"; written as `rg`
    name: str                  # "LA County" | "San Francisco"
    roll_year: int             # 2026 | 2026
    fiscal_year: str           # "2026-27" | "2026-27"
    recent_sale_from: int      # 2024 | 2024
    pre_year: int              # 1990 | 2008     ("long-held": by < pre_year)
    year_floor: int            # 1975 | 2007     (by == year_floor means "or earlier")
    base_year_estimated: bool  # False | True
    latitude: float            # 34.1 | 37.76    (comps x-scale cos(lat))
    id_base: int               # counties.ID_BASE[id] (stage asserts parcel count < counties.ID_SPAN)
    buckets: tuple             # ((label, lo, hi), ...), contiguous from 0 to 9999 (stage asserts)
    # A recent base year (>= recent_sale_from) whose assessed $/sq ft is under non_market_share of
    # its nearest recent sales' median is not a sale at market (parcels.MarketEstimator), nor is
    # one under non_market_hox_share that holds the homeowner's exemption: an owner who already
    # lived there (a family or base-value transfer). 0 turns the second test off.
    non_market_share: float    # 0.25 | 0.25 until S2's evidence says otherwise (comment with the trough)
    census: CensusSource
    min_parcels: int = 0       # 2_000_000 | 140_000: a full stage with fewer drawn parcels stops (a short fetch)
    # The county's parcel number as a regex (no anchors), dashes optional: LA "[0-9]{4}-?[0-9]{3}-?[0-9]{3}".
    # tools/check_build.py refuses any public string of the region that holds one.
    pid_shape: str = ""
    non_market_hox_share: float = 0.0


@dataclass(frozen=True, slots=True)
class RollRecord:
    """One roll row as raw facts. Whether a parcel is exempt, which year it shows and whether it
    is a comparable house are the shared code's to derive (parcels.py), never the adapter's.

    Base years follow the roll-year convention county rolls record: a change of ownership from
    July to December counts toward the next roll year (boe.base_year_of). An adapter that dates a
    base year from a calendar sale date converts it with boe.base_year_of."""
    pid: str                   # AIN / SF parcel number; never in outputs
    roll_year: int | None
    use_group: str             # "sfr" | "condo" | "res_income" | "ci" | "other"
    house_use: bool            # the county's single-family-house definition (before size/value/exemption tests)
    sqft: int                  # 0 when unknown
    land: int
    imp: int                   # assessed, before exemptions
    # The value the rate applies to: the assessed value (with fixtures and personal property where
    # the roll taxes them) less every exemption on record, homeowner's included. A parcel is exempt
    # when nothing is left to tax (parcels.exempt_state): a partly exempt parcel is taxed on this.
    net_taxable: int
    taxable: bool              # the roll's own taxability flag
    re_exempt: bool            # a non-homeowner exemption is on record (welfare, veteran's, church): a fact only
    hox: bool                  # homeowner's exemption > 0
    units: int | None
    yb: int | None             # int() of a digit string ("0000" -> 0); None otherwise
    eff_yb: int | None
    beds: object               # passed through untouched
    baths: object
    # The land's base year (SF: the estimate, already max(by, year_floor)); None when unknown,
    # never 0. A change of ownership sets it, so it decides market_reset and the comps.
    base_year: int | None
    market_reset: bool         # a base year >= recent_sale_from can be a full-interest sale at market (LA: always True)
    house_no: int | None
    fraction: str              # situs strings as the roll has them; None -> ""
    direction: str
    street: str
    unit: str
    city: str                  # display city ("Los Angeles", "San Francisco")
    zip5: str | None           # 5 digits or None
    center: tuple | None       # (lon, lat), or None -> placed at shape centroid
    rate: float                # ad valorem rate as a fraction
    # The roll taxes the parcel but marks something that often exempts all or part of it, and
    # gives no amount: an institutional use (SD 7xx), an exemption code with no value. Its tax is
    # unknown: it shows "may be exempt" with no tax (parcels.exempt_state).
    exempt_unknown: bool = False
    # The improvements' own base year when the roll gives one apart from the land's (LA
    # Roll_ImpBaseYear): a rebuild or major addition. None when the roll has none.
    imp_base_year: int | None = None
    # A change of ownership the roll's value doesn't reflect yet: a sale the next roll (or a
    # supplemental bill) will reassess. base_year stays the value's year (None when unknown), so the
    # year and the tax agree; the shared code gives the house no new buyer's tax and leaves it out
    # of the year buckets and the long-held and newcomer groups (parcels.py).
    pending: bool = False


class AreaIndex(Protocol):
    def at(self, pt: tuple) -> str | None: ...


class CountyInputs(Protocol):
    areas: AreaIndex
    perimeters: "object | None"                       # fire.Perimeters or None
    def records(self) -> Iterator[RollRecord]: ...     # every roll row, deterministic order
    def shapes(self) -> Iterator[tuple[str, str]]: ... # (pid, geometry JSON text); iterable twice, same order; one per roll pid that has a shape
    def close(self) -> None: ...


class County(Protocol):
    config: CountyConfig
    fetch_targets: tuple[str, ...]
    def fetch(self, only: str | None, workers: int) -> None: ...
    def open(self, store: Path | None = None) -> CountyInputs: ...   # SystemExit naming the missing `fetch.py --county X --only Y`
