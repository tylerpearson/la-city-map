"""County adapters. Each id in REGISTRY is a package counties/<id>/ whose adapter module defines
COUNTY (counties.base.County). get() imports an adapter only when asked for it, so one county's
half-built adapter can't break another county's build."""
import importlib

REGISTRY = ("la", "sd", "sf")


def get(county_id):
    """The County for `county_id`; SystemExit for an unknown id or an adapter that isn't there."""
    if county_id not in REGISTRY:
        raise SystemExit(f"unknown county {county_id!r}; known: {', '.join(REGISTRY)}")
    try:
        module = importlib.import_module(f"counties.{county_id}.adapter")
    except ModuleNotFoundError as err:
        if err.name and err.name.startswith(f"counties.{county_id}"):
            raise SystemExit(f"counties/{county_id}/adapter.py is missing") from err
        raise
    return module.COUNTY
