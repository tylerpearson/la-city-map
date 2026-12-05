# Plan 012: One ArcGIS layer archive for every county that keeps one

> **Executor instructions**: Follow this plan step by step. Run every verification command and
> confirm the expected result before moving on. If a STOP condition occurs, stop and report; do
> not improvise. Do NOT edit `docs/improve/README.md` (the owner maintains the index).
>
> **Drift check (run first)**: `git diff --stat eb8cc5c..HEAD -- pipeline/arcgis.py pipeline/net.py
> pipeline/counties/cc/snapshot.py pipeline/counties/sj/snapshot.py pipeline/counties/son/snapshot.py
> pipeline/counties/{cc,sj,son}/fetch.py pipeline/counties/{cc,sj,son}/sources.py`. On any change,
> compare "Current state" below with the code; on a mismatch, STOP.

## Status

- **State**: TODO
- **Priority**: P3
- **Effort**: M
- **Risk**: MED (the archives on disk are the only copy of layers the counties may replace)
- **Depends on**: none
- **Category**: tech debt
- **Planned at**: commit `eb8cc5c`, 2026-12-04

## Why this matters

Three counties archive a public ArcGIS parcel layer page by page before building from it, each
with its own module of about 130-170 lines: `counties/cc/snapshot.py`, `counties/sj/snapshot.py`
and `counties/son/snapshot.py`. They share the algorithm (metadata, OBJECTID range, one gzipped
page per window, resume by row count, verify against returnCountOnly, manifest.json, never refresh
in place) and differ only in parameters. A fix to one (a stricter edit check, a resume bug) does
not reach the others, and the next county would make a fourth copy.

## Current state

All requests already go through `pipeline/net.py` and `pipeline/arcgis.py` (`query`, `raw`,
`count`, `stats`, `post=True`). What differs:

| | CC | SJ | Sonoma |
|---|---|---|---|
| Entry | `main()`, layer from config | `main(layer_url, out, label)` | `fetch(layer, out, page, out_sr, edit_fields, extra)` |
| Format | Esri JSON, native Web Mercator, re-serialized | GeoJSON in 4326, the server's bytes (`arcgis.raw`) | Esri JSON, `outSR` 4326, re-serialized, POST |
| Page name | `oid-%07d.json.gz` | `page_name(lo)` | `oid-%09d.json.gz` |
| Expected rows | dense range, else count | dense range, else count | count per window |
| Edit check | none | `editingInfo.dataLastEditDate` before and after | max of `edit_fields` before and after |
| Retry | 6 tries, wait 2 s | 7 tries, wait 2 s | 7 tries, wait 2 s |
| Readers | `cc/sources.py` | `sj/sources.py` | `son/sources.py` (`features`, `geojson_geometry`) |

## Plan

1. Add `pipeline/arcgis_archive.py` with one `fetch(layer, out, *, page, fmt, out_sr, page_name,
   edit_check, post, extra, retry)` that writes exactly the files each county writes today, and
   one `features(out)` reader. Move Sonoma's `geojson_geometry` (Esri rings to GeoJSON) there.
2. Make each county's `snapshot.py` a few lines that call it with its parameters, or remove it
   and call the shared module from `fetch.py`.
3. Tests: a fake server (patch `urllib.request.urlopen`, as `tests/test_arcgis.py` does) that
   serves a 5-row layer in two windows; check the files and manifest for each county's parameters,
   resume after deleting one page, and refusal on a short page and on an edit during the fetch.

## Verification

- `tools/test.sh` passes.
- For each of cc, sj and son with a complete archive under `data/raw/<id>/`, `python3 -I
  pipeline/fetch.py --county <id> --only parcels` returns without a request (manifest complete),
  and `python3 -I pipeline/build.py --county <id> --limit-bbox ...` gives the same
  `parcels.ndjson` as before (`cmp`).

## STOP conditions

- An archive already on disk would be read differently, or would need refetching.
- A county's format can't be expressed as parameters without a branch on the county id.
