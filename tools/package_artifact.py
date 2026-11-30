"""Package site/ as a claude.ai artifact in dist/artifact/.

An artifact page is served inside a skeleton the host provides, so index.html loses its own
doctype/html/head/body wrapper. Its CSP allows stylesheets only from Google Fonts, so the
MapLibre stylesheet (checked against its SRI hash) and css/app.css are inlined. Artifacts
serve text, not arbitrary binaries, so tile archives and glyphs are packed as base64 text
parts listed in data/packed.json, which site/js/assets.js reads. Everything else is copied
as-is. The publish map (published path -> file) is written to dist/artifact/files.json.

Usage: python3 -I tools/package_artifact.py
"""
import base64
import hashlib
import json
import re
import shutil
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
OUT = ROOT / "dist/artifact"
SKIP = {"style/README.md", "css/app.css"}  # app.css is inlined into index.html
INLINE_HOSTS = ("https://cdn.jsdelivr.net/",)
PACKED = {".pmtiles", ".pbf"}
PACKED_MANIFEST = "data/packed.json"
PART_BYTES = 11_000_000  # ~14.7 MB of base64, under the 16 MB limit per text file

LINK = re.compile(r'<link\b[^>]*rel="stylesheet"[^>]*>')
ATTR = lambda name: re.compile(rf'\b{name}="([^"]*)"')


def fetch_checked(url, integrity):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "package-artifact/1.0"})) as r:
        body = r.read()
    algo, want = integrity.split("-", 1)
    got = base64.b64encode(hashlib.new(algo, body).digest()).decode()
    if got != want:
        raise SystemExit(f"SRI mismatch for {url}")
    return body.decode()


def inline_stylesheet(tag):
    href = ATTR("href").search(tag).group(1)
    if href.startswith("https://fonts.googleapis.com/"):
        return tag
    if href.startswith(INLINE_HOSTS):
        css = fetch_checked(href, ATTR("integrity").search(tag).group(1))
    elif "://" not in href:
        css = (SITE / href).read_text()
    else:
        raise SystemExit(f"stylesheet from a host the artifact CSP blocks: {href}")
    return f"<style>\n{css}\n</style>"


def page(doc):
    """The parts of a full HTML document an artifact page keeps: head contents, then body contents."""
    head = re.search(r"<head>(.*)</head>", doc, re.S).group(1)
    body = re.search(r"<body[^>]*>(.*)</body>", doc, re.S).group(1)
    head = re.sub(r'\s*<meta (charset|name="viewport")[^>]*>', "", head)
    head = re.sub(r'\s*<link rel="preconnect"[^>]*>', "", head)
    head = LINK.sub(lambda m: inline_stylesheet(m.group(0)), head)
    head += f'\n<meta name="packed-assets" content="{PACKED_MANIFEST}" />'
    return head.strip() + "\n" + body.strip() + "\n"


def pack(src, rel):
    """Writes `rel` as base64 text parts; returns their published paths."""
    data = src.read_bytes()
    parts = []
    for i in range(0, max(len(data), 1), PART_BYTES):
        part = f"{rel}.{i // PART_BYTES}.txt"
        dest = OUT / part
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(base64.b64encode(data[i:i + PART_BYTES]))
        parts.append(part)
    return parts


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    files, packed = [], {}
    for src in sorted(SITE.rglob("*")):
        rel = src.relative_to(SITE).as_posix()
        if src.is_dir() or rel in SKIP or any(part.startswith(".") for part in src.relative_to(SITE).parts):
            continue
        dest = OUT / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if rel == "index.html":
            dest.write_text(page(src.read_text()))
        elif src.suffix in PACKED:
            packed[rel] = pack(src, rel)
            files += packed[rel]
        else:
            shutil.copy2(src, dest)
            files.append(rel)
    (OUT / PACKED_MANIFEST).write_text(json.dumps(packed, indent=1) + "\n")
    files.append(PACKED_MANIFEST)
    (OUT / "files.json").write_text(json.dumps({f: f for f in sorted(files)}, indent=1) + "\n")
    size = sum((OUT / f).stat().st_size for f in files) + (OUT / "index.html").stat().st_size
    print(f"dist/artifact: index.html + {len(files)} files ({len(packed)} packed), {size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
