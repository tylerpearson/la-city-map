"""One HTTP request with retry for every pipeline download."""
import json
import sys
import time
import urllib.parse
import urllib.request

UA = {"User-Agent": "prop13-map-pipeline/1.0"}
TRIES = 6
WAIT = 1  # seconds before the first retry; each later wait doubles


def get(url, params=None, *, timeout=120, parse=None, tries=TRIES, wait=WAIT):
    """The body of GET url?params (bytes, or parse(bytes)). Retries any failure, including one
    `parse` raises, `tries` times in all with wait, 2 * wait, 4 * wait... s between, logging each
    to stderr; then SystemExit naming the URL and the last error."""
    full = f"{url}?{urllib.parse.urlencode(params)}" if params else url
    return _request(full, None, timeout, parse, tries, wait)


def post(url, form, *, timeout=120, parse=None, tries=TRIES, wait=WAIT):
    """As get(), with `form` sent as a form-encoded POST body: for a query too long for a URL."""
    return _request(url, urllib.parse.urlencode(form).encode(), timeout, parse, tries, wait)


def _request(url, data, timeout, parse, tries, wait):
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=UA), timeout=timeout) as resp:
                body = resp.read()
            return parse(body) if parse else body
        except Exception as err:  # not SystemExit: a caller's stop is never retried
            if attempt == tries - 1:
                raise SystemExit(f"{url}: {err}") from err
            print(f"  retry {attempt + 1}: {err}", file=sys.stderr, flush=True)
            time.sleep(wait * 2 ** attempt)


def get_json(url, params=None, *, timeout=120):
    return get(url, params, timeout=timeout, parse=json.loads)
