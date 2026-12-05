"""County adapters. REGISTRY is every county with an adapter, in config.REGIONS order. Each is a
package counties/<id>/ whose adapter module defines COUNTY (counties.base.County) and whose config
module defines COUNTY (counties.base.CountyConfig). get() imports an adapter only when asked for it,
so one county's half-built adapter can't break another county's build; config_of() imports only the
config, for readers (tools/check_build.py) that need a county's facts but none of its sources.

ID_BASE is the one table of feature id ranges: a county's public parcel ids are ID_BASE[id] + 1 ..
ID_BASE[id] + count, its config reads its base from here, and stage.py refuses a county with
ID_SPAN parcels or more, so bases a span apart never overlap (merge.check_disjoint also checks the
stages' real ids). Contra Costa sits at 800M because its 9-digit parcel numbers never start with
8, so its ids can't read as one (counties/cc/validate.py "idsAsApns").
"""
import importlib

import config

ID_SPAN = 100_000_000
ID_BASE = {
    "la": 0,
    "sf": 100_000_000,
    "sd": 300_000_000,
    "sb": 400_000_000,
    "son": 600_000_000,
    "sj": 700_000_000,
    "cc": 800_000_000,
}

REGISTRY = config.REGIONS


def _module(county_id, name):
    """counties/<county_id>/<name>.py; SystemExit for an unknown id or a module that isn't there."""
    if county_id not in REGISTRY:
        raise SystemExit(f"unknown county {county_id!r}; known: {', '.join(REGISTRY)}")
    try:
        return importlib.import_module(f"counties.{county_id}.{name}")
    except ModuleNotFoundError as err:
        if err.name and err.name.startswith(f"counties.{county_id}"):
            raise SystemExit(f"counties/{county_id}/{name}.py is missing") from err
        raise


def get(county_id):
    """The County for `county_id`; SystemExit for an unknown id or an adapter that isn't there."""
    return _module(county_id, "adapter").COUNTY


def config_of(county_id):
    """The CountyConfig for `county_id`, importing its config module alone; SystemExit as get()."""
    return _module(county_id, "config").COUNTY
