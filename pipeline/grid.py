"""Low-zoom grid: parcels summarized into square cells with the same props as parcel tiles.

Several resolutions go into one tile layer, each tagged with the zooms it draws at. Each tier
halves the cell size of the one before, one tier per zoom level, so a cell stays about 4 screen
pixels wide and every zoom step refines the map: about 2 km at z6-7, 1 km at z8, 500 m at z9,
250 m at z10, 125 m at z11 and 62.5 m at z12 (parcels from z13). The map opens on the whole county, which on
a phone needs zooms below 8.
"""
import math
import statistics
from collections import defaultdict
from dataclasses import dataclass

@dataclass(frozen=True)
class Grid:
    lon_step: float
    lat_step: float
    minzoom: int
    maxzoom: int


# Steps are about square at 34° latitude (cos 34° ≈ 0.83); each tier nests in the one before. Every
# region shares them, so a region nearer the pole gets cells a little less square (about 5% at 37.8°).
GRIDS = (
    Grid(0.02, 0.018, 6, 7),           # about 1.8 km x 2 km
    Grid(0.01, 0.009, 8, 8),           # about 920 m x 1000 m
    Grid(0.005, 0.0045, 9, 9),         # about 460 m x 500 m
    Grid(0.0025, 0.00225, 10, 10),     # about 230 m x 250 m
    Grid(0.00125, 0.001125, 11, 11),   # about 115 m x 125 m
    Grid(0.000625, 0.0005625, 12, 12), # about 58 m x 62 m
)


class _Cell:
    __slots__ = ("gaps", "shares", "years", "tpsfs", "n", "burned")

    def __init__(self):
        self.gaps, self.shares, self.years, self.tpsfs, self.n, self.burned = [], [], [], [], 0, 0

    def add(self, parcel):
        """Count the parcel; a burned lot (fire.py) counts in nothing else, so a cell's measures
        describe its standing parcels, as the parcels themselves do when zoomed in. Years are held
        years (parcels.held_year), over parcels that are not or may not be exempt."""
        props = parcel.props
        self.n += 1
        if "burned" in props:
            self.burned += 1
            return
        if props["kind"] == "h" and "gap" in props:
            self.gaps.append(props["gap"])
        if props["kind"] == "h" and "share" in props:
            self.shares.append(props["share"])
        if parcel.held_year is not None and not props.get("ex"):
            self.years.append(parcel.held_year)
        if "tpsf" in props:
            self.tpsfs.append(props["tpsf"])


def cell_features(parcels, cfg, grids=GRIDS):
    """One GeoJSON Feature per cell, per grid, holding at least one parcel (by parcel center). Props
    end with the region id, `rg`; `pre` counts base years before cfg.pre_year."""
    cells = [defaultdict(_Cell) for _ in grids]
    for p in parcels:
        if not p.center:
            continue
        lon, lat = p.center
        for grid, grid_cells in zip(grids, cells):
            grid_cells[(math.floor(lon / grid.lon_step), math.floor(lat / grid.lat_step))].add(p)
    for grid, grid_cells in zip(grids, cells):
        zooms = {"minzoom": grid.minzoom, "maxzoom": grid.maxzoom}
        for (x, y), cell in sorted(grid_cells.items()):
            yield {"type": "Feature", "tippecanoe": zooms, "geometry": _square(x, y, grid),
                   "properties": _summary(cell, cfg)}


def _summary(cell, cfg):
    out = {}
    if cell.gaps:
        out["gap"] = round(statistics.median(cell.gaps))
        out["houses"] = len(cell.gaps)
        out["gapSum"] = sum(cell.gaps)
    if cell.shares:
        # The typical house's share, like gap and tpsf; a summed ratio would let a cell's
        # priciest houses set its color.
        out["share"] = round(statistics.median(cell.shares))
    if cell.years:
        out["by"] = round(statistics.median(cell.years))
        out["pre"] = round(100 * sum(y < cfg.pre_year for y in cell.years) / len(cell.years))
    if cell.tpsfs:
        out["tpsf"] = round(statistics.median(cell.tpsfs), 2)
    if cell.burned:
        out["burnedPct"] = round(100 * cell.burned / cell.n)
    out["n"] = cell.n
    out["rg"] = cfg.id
    return out


def _square(x, y, grid):
    w, s = round(x * grid.lon_step, 6), round(y * grid.lat_step, 6)
    e, n = round((x + 1) * grid.lon_step, 6), round((y + 1) * grid.lat_step, 6)
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}
