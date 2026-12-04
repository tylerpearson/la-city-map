"""Static dev server for site/ with caching off and HTTP range support
(PMTiles reads tiles by byte range).

Usage: python3 tools/serve.py [port] [directory]   (directory defaults to site/)
"""
import functools
import http.server
import os
import re
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"
RANGE = re.compile(r"bytes=(\d*)-(\d*)$")
VERSIONED = re.compile(r"^/data/v/[^/]+/")


def local_path(url_path):
    """data/v/<build id>/X is R2's per-build copy of data/X (worker/index.js); locally there is one build."""
    return VERSIONED.sub("/data/", url_path)


class DevHandler(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        return super().translate_path(local_path(path))

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("Accept-Ranges", "bytes")
        super().end_headers()

    def send_head(self):
        match = RANGE.match(self.headers.get("Range", ""))
        path = self.translate_path(self.path)
        if not match or not os.path.isfile(path):
            return super().send_head()
        size = os.path.getsize(path)
        start_s, end_s = match.groups()
        if start_s:
            start, end = int(start_s), int(end_s) if end_s else size - 1
        else:  # suffix range: last N bytes
            start, end = max(0, size - int(end_s)), size - 1
        end = min(end, size - 1)
        if start > end:
            self.send_error(416)
            return None
        f = open(path, "rb")
        f.seek(start)
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        self._remaining = end - start + 1
        return f

    def copyfile(self, source, outputfile):
        remaining = getattr(self, "_remaining", None)
        if remaining is None:
            return super().copyfile(source, outputfile)
        while remaining > 0:
            chunk = source.read(min(65536, remaining))
            if not chunk:
                break
            outputfile.write(chunk)
            remaining -= len(chunk)
        self._remaining = None


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5174
    root = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else SITE
    handler = functools.partial(DevHandler, directory=str(root))
    http.server.ThreadingHTTPServer(("127.0.0.1", port), handler).serve_forever()
