"""Download assessor roll rows and parcel polygons for one area from LA County ArcGIS services.

Usage: python3 -I pipeline/fetch.py 90041 data/raw/90041
"""
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROLL_URL = (
    "https://services.arcgis.com/RmCCgQtiZLDCtblq/arcgis/rest/services/"
    "Assessor%20Parcel%20Data%20Roll%202026/FeatureServer/0/query"
)
PARCEL_URL = (
    "https://public.gis.lacounty.gov/public/rest/services/"
    "LACounty_Cache/LACounty_Parcel/MapServer/0/query"
)

ROLL_FIELDS = [
    "AIN", "RollYear", "TaxRateArea", "UseType", "UseCode", "YearBuilt", "EffectiveYearBuilt",
    "SQFTmain", "Bedrooms", "Bathrooms", "Units", "RecordingDate",
    "Roll_LandValue", "Roll_LandBaseYear", "Roll_ImpValue", "Roll_ImpBaseYear",
    "Roll_HomeOwnersExemp", "Roll_RealEstateExemp", "netTaxableValue", "isTaxableParcel",
    "SitusHouseNo", "SitusFraction", "SitusDirection", "SitusStreet", "SitusUnit", "SitusZIP5",
    "CENTER_LAT", "CENTER_LON",
]
PAGE = 1000


def get_json(url, params):
    query = urllib.parse.urlencode(params)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(f"{url}?{query}", timeout=120) as resp:
                data = json.load(resp)
            if "error" in data:
                raise RuntimeError(data["error"])
            return data
        except Exception:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def fetch_all(url, where, out_fields, geometry):
    rows, offset = [], 0
    while True:
        params = {
            "where": where, "outFields": ",".join(out_fields), "f": "geojson" if geometry else "json",
            "returnGeometry": str(geometry).lower(), "resultOffset": offset,
            "resultRecordCount": PAGE, "orderByFields": "OBJECTID",
        }
        if geometry:
            params["outSR"] = 4326
        data = get_json(url, params)
        batch = data["features"]
        rows.extend(batch)
        print(f"  {len(rows)} rows", file=sys.stderr)
        if len(batch) < PAGE:
            return rows
        offset += PAGE


def main(zip_code, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    print("roll", file=sys.stderr)
    roll = fetch_all(ROLL_URL, f"SitusZIP5='{zip_code}'", ROLL_FIELDS, geometry=False)
    (out / "roll.json").write_text(json.dumps([r["attributes"] for r in roll]))

    print("parcels", file=sys.stderr)
    parcels = fetch_all(PARCEL_URL, f"SitusZIP LIKE '{zip_code}%'", ["AIN"], geometry=True)
    (out / "parcels.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": parcels}))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
