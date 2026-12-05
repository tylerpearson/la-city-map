"""One HTTP GET with retry for every pipeline download."""
import json
import sys
import time
import urllib.parse
import urllib.request

UA = {"User-Agent": "prop13-map-pipeline/1.0"}
TRIES = 6


def get(url, params=None, *, timeout=120, parse=None):
    """The body of GET url?params (bytes, or parse(bytes)). Retries any failure, including one
    `parse` raises, TRIES times with 1, 2, 4... s waits, logging each to stderr; then SystemExit
    naming the URL and the last error."""
    full = f"{url}?{urllib.parse.urlencode(params)}" if params else url
    for attempt in range(TRIES):
        try:
            with urllib.request.urlopen(urllib.request.Request(full, headers=UA), timeout=timeout) as resp:
                body = resp.read()
            return parse(body) if parse else body
        except Exception as err:  # not SystemExit: a caller's stop is never retried
            if attempt == TRIES - 1:
                raise SystemExit(f"{full}: {err}") from err
            print(f"  retry {attempt + 1}: {err}", file=sys.stderr, flush=True)
            time.sleep(2 ** attempt)


def get_json(url, params=None, *, timeout=120):
    return get(url, params, timeout=timeout, parse=json.loads)
