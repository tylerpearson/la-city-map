# 013: Keep LA's below-market resets out of the comps

Status: TODO. Recorded 2026-12-05 against `2f3d8ad` (live build 20261205T025057Z, `DATA_VERSION` 10).

## Problem

Some LA base years are reset by a transfer that does not reprice the house at market:
- Prop 60, 90 and 19 base-value transfers (a buyer carries an older base value to a new house);
- partial-interest transfers;
- combined-parcel resets.

The roll gives these a recent base year with an old, low value. The site then reads them as recent
market sales. They count as comps for neighbours and sit in the "new" side of the premium, so the
estimate and LA's gap come out low.

The December 2026 accuracy audit found about 2,876 such houses. Treating them as market sales
understated LA's gap by about $250M.

The round 10 two-part non-market test (`non_market_share` 0.4, `non_market_hox_share` 0.6 in
`pipeline/counties/la/config.py`) already catches part of this: LA's nonMarket count rose from
1,949 to 4,107. Re-measure before starting. The figures above are from before that test.

## Fix

The roll has no reason code for a base-year change. The LA Assessor portal shows one for each
parcel, but only one parcel at a time.

1. Add a fetch target in `pipeline/counties/la/` for the portal's reason code. Fetch only houses
   whose base year is recent (`recent_sale_from` or later), about 100k parcels. Use the shared
   `net` helpers with retry, rate-limited, resumable and stored under `data/raw/la/`.
2. Add a RollRecord fact for a non-market reset, set by the LA adapter from the reason code.
   `parcels.py` treats such a house like a non-market sale: it is not a comp and is left out of
   the premium's new group.
3. In `counties/la/validate.py`, record how many houses the reason codes flag and how many the
   ratio test already caught. Re-measure LA's gap.
4. Rebuild LA, merge, then run tiles, census, fairness and check_build. Update the LA figures on
   `method.html` and deploy.

## Done when

- `validation.json` reports the reset count and the gap before and after the change.
- No house flagged by a reason code is used as a comp.
- `tools/test.sh` and `tools/check_build.py site/data <DATA_VERSION>` both pass.
