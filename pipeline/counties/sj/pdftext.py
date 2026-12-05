"""Text lines from a simple PDF, stdlib only: enough for the Auditor-Controller's rate book, a report
writer's output whose subset TrueType fonts map their codes to Unicode through /ToUnicode CMaps.

Reads the uncompressed object table (no object streams, no encryption), the page tree in /Kids
order, each page's /Font resources and their ToUnicode CMaps (bfchar and bfrange, one- or two-byte
codes), and the text operators of each page's FlateDecode content: Tm, Td, TD, T*, TL, Tf, Tj, TJ,
' and ". A font with no ToUnicode map reads its codes as Latin-1. Not a general PDF reader: no
rotated text, Type 3 fonts or text matrices that scale.

Nothing here is San Joaquin's; it could serve every county's rate book (Contra Costa's book, an Excel
export in WinAnsi fonts, reads the same way with no ToUnicode maps).
"""
import re
import zlib

OBJ = re.compile(rb"(?<![0-9])(\d+)\s+0\s+obj\b")
REF = re.compile(rb"(\d+)\s+0\s+R")
TOKEN = re.compile(rb"\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f\s]*>|\[|\]|-?\d*\.?\d+|/[^\s/\[\]()<>]+|[A-Za-z'\"*]+", re.S)
NUMBER = re.compile(rb"-?\d*\.?\d+")
ESCAPES = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}
LINE_TOLERANCE = 2.0  # points: cells of one row share a baseline within this
JOIN = 0.5            # points: a piece starting this close to the last one's end continues its cell


def unescape(raw):
    """The bytes of a PDF literal string (without its parentheses)."""
    out, i = bytearray(), 0
    while i < len(raw):
        c = raw[i:i + 1]
        if c != b"\\":
            out += c
            i += 1
            continue
        octal = re.match(rb"[0-7]{1,3}", raw[i + 1:i + 4])
        if octal:
            out.append(int(octal.group(), 8) & 0xFF)
            i += 1 + len(octal.group())
        elif raw[i + 1:i + 2] in (b"\r", b"\n"):  # a line continuation
            i += 2
        else:
            nxt = raw[i + 1:i + 2]
            out += ESCAPES.get(nxt, nxt)
            i += 2
    return bytes(out)


def string_bytes(tok):
    """The bytes of a literal `(...)` or hex `<...>` string token."""
    if tok.startswith(b"("):
        return unescape(tok[1:-1])
    digits = re.sub(rb"\s", b"", tok[1:-1])
    if len(digits) % 2:
        digits += b"0"
    return bytes.fromhex(digits.decode())


class Document:
    def __init__(self, data):
        self.data = data
        self.offsets = {int(m.group(1)): m.end() for m in OBJ.finditer(data)}  # the last copy wins

    def body(self, num):
        """An object's text up to `endobj` (its dictionary, and its stream when it has one)."""
        start = self.offsets[num]
        return self.data[start:self.data.index(b"endobj", start)]

    def stream(self, num):
        """An object's decoded stream bytes (FlateDecode or none)."""
        body = self.body(num)
        m = re.search(rb"stream\r?\n", body)
        raw = body[m.end():body.rindex(b"endstream")]
        return zlib.decompress(raw) if b"/FlateDecode" in body[:m.start()] else raw

    def ref(self, body, key):
        m = re.search(rb"/" + key + rb"\s+(\d+)\s+0\s+R", body)
        return int(m.group(1)) if m else None

    def pages(self):
        """Page object numbers in page-tree order."""
        root = self.ref(self.data[self.data.rindex(b"trailer"):], b"Root") if b"trailer" in self.data else None
        if root is None:  # a cross-reference stream: find the catalog instead
            root = next(n for n in self.offsets if re.search(rb"/Type\s*/Catalog", self.body(n)))
        out = []

        def walk(num):
            body = self.body(num)
            if re.search(rb"/Type\s*/Pages", body):
                kids = re.search(rb"/Kids\s*\[(.*?)\]", body, re.S).group(1)
                for k in REF.findall(kids):
                    walk(int(k))
            else:
                out.append(num)
        walk(self.ref(self.body(root), b"Pages"))
        return out

    def dictionary(self, body, key):
        """The text of `/key << ... >>` in body, or of the object `/key n 0 R` points to."""
        m = re.search(rb"/" + key + rb"\s*(<<|\d+\s+0\s+R)", body)
        if not m:
            return b""
        if m.group(1) == b"<<":
            depth, i = 1, m.end()
            while depth:
                nxt = min(p for p in (body.find(b"<<", i), body.find(b">>", i)) if p >= 0)
                depth += 1 if body[nxt:nxt + 2] == b"<<" else -1
                i = nxt + 2
            return body[m.end():i - 2]
        return self.body(int(REF.match(m.group(1)).group(1)))

    def fonts(self, page):
        """{resource name: Font} for one page."""
        resources = self.dictionary(self.body(page), b"Resources")
        out = {}
        for name, num in re.findall(rb"/([^\s/<>\[\]()]+)\s+(\d+)\s+0\s+R", self.dictionary(resources, b"Font")):
            body = self.body(int(num))
            to_unicode = self.ref(body, b"ToUnicode")
            first = re.search(rb"/FirstChar\s+(\d+)", body)
            widths = re.search(rb"/Widths\s*(\[(.*?)\]|(\d+)\s+0\s+R)", body, re.S)
            if widths and widths.group(3):
                widths = re.search(rb"\[(.*?)\]", self.body(int(widths.group(3))), re.S).group(1)
            elif widths:
                widths = widths.group(2)
            out[name] = Font(cmap(self.stream(to_unicode)) if to_unicode else None,
                             int(first.group(1)) if first else 0,
                             [float(w) for w in NUMBER.findall(widths)] if widths else [])
        return out

    def contents(self, page):
        body = self.body(page)
        m = re.search(rb"/Contents\s*(\[(.*?)\]|(\d+)\s+0\s+R)", body, re.S)
        nums = REF.findall(m.group(2)) if m.group(2) is not None else [m.group(3)]
        return b"\n".join(self.stream(int(n)) for n in nums)


def cmap(data):
    """A ToUnicode CMap as (code width in bytes, {code: text})."""
    out, width = {}, 1
    for block in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
        for src, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            width = len(src) // 2
            out[int(src, 16)] = bytes.fromhex(dst.decode()).decode("utf-16-be")
    for block in re.findall(rb"beginbfrange(.*?)endbfrange", data, re.S):
        for lo, hi, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            width = len(lo) // 2
            base = bytes.fromhex(dst.decode()).decode("utf-16-be")
            for i, code in enumerate(range(int(lo, 16), int(hi, 16) + 1)):
                out[code] = base[:-1] + chr(ord(base[-1]) + i)
    return width, out


class Font:
    """A font's codes as text (its ToUnicode map, else Latin-1) and their advance widths."""

    DEFAULT_WIDTH = 500.0  # thousandths of the font size, for a code outside /Widths

    def __init__(self, to_unicode, first, widths):
        self.size, self.table = to_unicode if to_unicode else (1, None)
        self.first, self.widths = first, widths

    def codes(self, raw):
        return [int.from_bytes(raw[i:i + self.size], "big") for i in range(0, len(raw), self.size)]

    def text(self, raw):
        if self.table is None:
            return raw.decode("latin-1")
        return "".join(self.table.get(c, "") for c in self.codes(raw))

    def advance(self, raw):
        """The width of `raw` in thousandths of the font size."""
        n = len(self.widths)
        return sum(self.widths[c - self.first] if 0 <= c - self.first < n else self.DEFAULT_WIDTH
                   for c in self.codes(raw))


PLAIN = Font(None, 0, [])


def pieces(content, fonts):
    """(x, y, text, end x) for each text-showing operator of one page's content."""
    line_x = line_y = x = 0.0
    leading = size = 0.0
    font = PLAIN
    operands, array, out = [], None, []

    def show(parts):
        nonlocal x
        start, text = x, []
        for part in parts:
            if isinstance(part, bytes):
                text.append(font.text(part))
                x += font.advance(part) * size / 1000
            else:  # a TJ adjustment, thousandths of the size, positive moving left
                x -= part * size / 1000
        out.append((start, line_y, "".join(text), x))

    for tok in TOKEN.findall(content):
        if tok == b"[":
            array = []
        elif tok == b"]":
            operands.append(array or [])
            array = None
        elif tok[:1] in (b"(", b"<"):
            (array if array is not None else operands).append(string_bytes(tok))
        elif NUMBER.fullmatch(tok):
            (array if array is not None else operands).append(float(tok))
        elif tok.startswith(b"/"):
            operands.append(tok[1:])
        else:
            op = tok
            if op == b"Tf" and len(operands) >= 2:
                font, size = fonts.get(operands[-2], PLAIN), operands[-1]
            elif op == b"BT":
                line_x = line_y = x = 0.0
            elif op == b"Tm" and len(operands) >= 6:
                line_x, line_y = operands[-2], operands[-1]
                x = line_x
            elif op in (b"Td", b"TD") and len(operands) >= 2:
                line_x, line_y = line_x + operands[-2], line_y + operands[-1]
                x = line_x
                if op == b"TD":
                    leading = -operands[-1]
            elif op == b"TL" and operands:
                leading = operands[-1]
            elif op in (b"T*", b"'", b'"'):
                line_y -= leading
                x = line_x
            if op == b"TJ" and operands and isinstance(operands[-1], list):
                show(operands[-1])
            elif op in (b"Tj", b"'", b'"') and operands and isinstance(operands[-1], bytes):
                show([operands[-1]])
            operands = []
    return out


def lines(items):
    """(x, y, text, end x) items as lines, top to bottom, each a list of its cells left to right.
    A piece that starts where the last one ended (within JOIN points: a kerned pair drawn apart)
    continues its cell."""
    rows = []
    for x, y, text, end in sorted(items, key=lambda p: (-p[1], p[0])):
        if rows and abs(rows[-1][0] - y) <= LINE_TOLERANCE:
            rows[-1][1].append((x, text, end))
        else:
            rows.append([y, [(x, text, end)]])
    out = []
    for _, cells in rows:
        merged = []
        for x, text, end in sorted(cells, key=lambda c: c[0]):
            if merged and x - merged[-1][2] <= JOIN:
                merged[-1] = (merged[-1][0], merged[-1][1] + text, end)
            else:
                merged.append((x, text, end))
        line = [t.strip() for _, t, _ in merged if t.strip()]
        if line:
            out.append(line)
    return out


def pages(data):
    """Each page's text as lines, in page order."""
    doc = Document(data)
    for page in doc.pages():
        yield lines(pieces(doc.contents(page), doc.fonts(page)))
