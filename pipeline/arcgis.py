"""ArcGIS REST query helpers. ArcGIS reports errors as HTTP 200 with an "error" body and
truncation with exceededTransferLimit."""
import json

import net


def query(url, params, *, timeout=120):
    """The JSON of one ArcGIS request; an "error" body is retried like a failure (net.get)."""
    return net.get(url, params, timeout=timeout, parse=_checked)


def _checked(body):
    data = json.loads(body)
    if "error" in data:
        raise RuntimeError(data["error"])
    return data


def count(url, where):
    """returnCountOnly for `where` on the layer's /query url."""
    return query(url, {"where": where, "returnCountOnly": "true", "f": "json"})["count"]


def exceeded(page):
    """Whether the server held back rows: f=json sets exceededTransferLimit at the top,
    f=geojson under "properties"."""
    return bool(page.get("exceededTransferLimit") or (page.get("properties") or {}).get("exceededTransferLimit"))
