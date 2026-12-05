"""ArcGIS REST query helpers. ArcGIS reports errors as HTTP 200 with an "error" body and
truncation with exceededTransferLimit."""
import json

import net


def query(url, params, *, post=False, **retry):
    """The JSON of one ArcGIS request, sent as a form POST when `post` (a long where clause); an
    "error" body is retried like a failure. `retry` is net.get's timeout, tries and wait."""
    return (net.post if post else net.get)(url, params, parse=_checked, **retry)


def raw(url, params, **retry):
    """The body of one ArcGIS request as the server sent it (bytes), checked and retried as
    query() does: for an archive that keeps the server's own answer."""
    return net.get(url, params, parse=_checked_raw, **retry)


def _checked(body):
    data = json.loads(body)
    if isinstance(data, dict) and "error" in data:
        raise RuntimeError(data["error"])
    return data


def _checked_raw(body):
    _checked(body)
    return body


def stats(url, specs, **retry):
    """{out name: value} of outStatistics over every row of the layer's /query `url`; specs:
    [(statistic type, field, out name)]."""
    out = [{"statisticType": t, "onStatisticField": f, "outStatisticFieldName": n} for t, f, n in specs]
    return query(url, {"where": "1=1", "outStatistics": json.dumps(out), "f": "json"}, **retry)["features"][0]["attributes"]


def count(url, where="1=1", **retry):
    """returnCountOnly for `where` on the layer's /query url."""
    return query(url, {"where": where, "returnCountOnly": "true", "f": "json"}, **retry)["count"]


def exceeded(page):
    """Whether the server held back rows: f=json sets exceededTransferLimit at the top,
    f=geojson under "properties"."""
    return bool(page.get("exceededTransferLimit") or (page.get("properties") or {}).get("exceededTransferLimit"))
