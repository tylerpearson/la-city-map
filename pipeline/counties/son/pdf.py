"""Text lines from a report PDF, stdlib only: enough for a Crystal Reports export whose fonts are
subset TrueType with ToUnicode maps, kept in compressed object streams (Sonoma's rate book).

It reads every object (top level and inside /ObjStm streams), walks the page tree in order, and
decodes each page's text-showing operators with the ToUnicode map of the font set by `Tf`. Not a
general PDF reader: no encryption, no rotated text, no Type 3 fonts, no incremental-update
history (the last definition of an object wins). County-agnostic: Contra Costa's cc/pdftext.py
reads WinAnsi literal strings only; the two belong together in a shared pipeline/pdftext.py.
"""
import re
import zlib

OBJ = re.compile(rb"(\d+)\s+(\d+)\s+obj\b(.*?)\bendobj", re.S)
STREAM = re.compile(rb"^(.*?)\bstream\r?\n(.*)\bendstream\s*$", re.S)
REF = re.compile(rb"(\d+)\s+0\s+R")
TOKEN = re.compile(rb"\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f\s]*>|\[|\]|-?\d*\.?\d+|/[^\s/\[\]()<>]+|[A-Za-z'\"*]+", re.S)
ESCAPES = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}
LINE_TOLERANCE = 2.0  # points: cells of one row share a baseline within this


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
        else:
            nxt = raw[i + 1:i + 2]
            out += ESCAPES.get(nxt, b"" if nxt in (b"\r", b"\n") else nxt)
            i += 2
    return bytes(out)


def string_bytes(tok):
    if tok.startswith(b"<"):
        hexes = re.sub(rb"\s", b"", tok[1:-1])
        return bytes.fromhex((hexes + b"0" * (len(hexes) % 2)).decode())
    return unescape(tok[1:-1])


class Document:
    """Every object of one PDF: {number: (dictionary bytes, stream bytes or None)}."""

    def __init__(self, data):
        self.objects = {}
        for m in OBJ.finditer(data):
            body = m.group(3)
            s = STREAM.match(body)
            self.objects[int(m.group(1))] = (s.group(1), s.group(2)) if s else (body, None)
        for num, (head, raw) in list(self.objects.items()):
            if raw is not None and b"/ObjStm" in head:
                self._unpack(head, self.stream(num))

    def _unpack(self, head, data):
        n = int(re.search(rb"/N\s+(\d+)", head).group(1))
        first = int(re.search(rb"/First\s+(\d+)", head).group(1))
        nums = list(map(int, data[:first].split()))
        offsets = [(nums[2 * i], nums[2 * i + 1]) for i in range(n)]
        for i, (num, off) in enumerate(offsets):
            end = offsets[i + 1][1] if i + 1 < n else len(data) - first
            self.objects.setdefault(num, (data[first + off:first + end], None))

    def head(self, num):
        return self.objects[num][0]

    def stream(self, num):
        head, raw = self.objects[num]
        if raw is None:
            return b""
        m = re.search(rb"/Length\s+(\d+)(\s+0\s+R)?", head)
        if m and not m.group(2):
            raw = raw[:int(m.group(1))]
        return zlib.decompress(raw) if b"FlateDecode" in head else raw

    def resolve(self, text, key):
        """The value of /key in a dictionary text: an inline <<...>> or [...], or the referenced
        object's text."""
        m = re.search(rb"/" + key + rb"\s*(<<|\[|\d+\s+0\s+R)", text)
        if not m:
            return None
        if m.group(1).endswith(b"R"):
            return self.head(int(REF.match(m.group(1)).group(1)))
        return _balanced(text, m.start(1))

    def pages(self):
        """Page object numbers in reading order (the page tree from the catalog)."""
        root = next(n for n, (h, _) in self.objects.items() if re.search(rb"/Type\s*/Catalog", h))
        out = []

        def walk(num):
            head = self.head(num)
            if re.search(rb"/Type\s*/Pages", head):
                for kid in REF.findall(self.resolve(head, b"Kids")):
                    walk(int(kid))
            else:
                out.append(num)
        walk(int(REF.search(re.search(rb"/Pages\s+\d+\s+0\s+R", self.head(root)).group()).group(1)))
        return out


def _balanced(text, i):
    """The <<...>> or [...] starting at text[i]."""
    opener, closer = (b"<<", b">>") if text[i:i + 2] == b"<<" else (b"[", b"]")
    depth, j = 0, i
    while j < len(text):
        if text.startswith(opener, j):
            depth += 1
            j += len(opener)
        elif text.startswith(closer, j):
            depth -= 1
            j += len(closer)
            if depth == 0:
                return text[i:j]
        else:
            j += 1
    return text[i:]


def to_unicode(cmap):
    """(code width in bytes, {code: text}) of a ToUnicode CMap."""
    width = 1
    space = re.search(rb"begincodespacerange\s*<([0-9A-Fa-f]+)>", cmap)
    if space:
        width = len(space.group(1)) // 2
    out = {}
    hexes = lambda h: bytes.fromhex(h.decode()).decode("utf-16-be", errors="replace")
    for block in re.findall(rb"beginbfchar(.*?)endbfchar", cmap, re.S):
        for src, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            out[int(src, 16)] = hexes(dst)
    for block in re.findall(rb"beginbfrange(.*?)endbfrange", cmap, re.S):
        for lo, hi, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<[0-9A-Fa-f]+>|\[[^\]]*\])", block):
            lo, hi = int(lo, 16), int(hi, 16)
            if dst.startswith(b"["):
                for k, d in enumerate(re.findall(rb"<([0-9A-Fa-f]+)>", dst)):
                    out[lo + k] = hexes(d)
            else:
                base = bytes.fromhex(dst[1:-1].decode())
                for k in range(hi - lo + 1):
                    b = base[:-2] + (int.from_bytes(base[-2:], "big") + k).to_bytes(2, "big")
                    out[lo + k] = b.decode("utf-16-be", errors="replace")
    return width, out


class Font:
    def __init__(self, doc, head):
        ref = re.search(rb"/ToUnicode\s+(\d+)\s+0\s+R", head)
        self.width, self.map = to_unicode(doc.stream(int(ref.group(1)))) if ref else (1, None)

    def decode(self, raw):
        if self.map is None:
            return raw.decode("cp1252", errors="replace")
        w = self.width
        return "".join(self.map.get(int.from_bytes(raw[i:i + w], "big"), "") for i in range(0, len(raw), w))


def multiply(m, n):
    """The matrix m x n (PDF's [a b c d e f] order)."""
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return (a * A + b * C, a * B + b * D, c * A + d * C, c * B + d * D, e * A + f * C + E, e * B + f * D + F)


def apply(m, x, y):
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def page_pieces(doc, num, fonts_cache):
    """(x, y, text) for each text-showing operator on one page."""
    head = doc.head(num)
    resources = doc.resolve(head, b"Resources") or b""
    font_dict = doc.resolve(resources, b"Font") or b""
    fonts = {}
    for name, ref in re.findall(rb"/([^\s/<>\[\]]+)\s+(\d+)\s+0\s+R", font_dict):
        n = int(ref)
        if n not in fonts_cache:
            fonts_cache[n] = Font(doc, doc.head(n))
        fonts[name] = fonts_cache[n]
    contents = doc.resolve(head, b"Contents")
    refs = REF.findall(contents) if contents and contents.startswith(b"[") else \
        [re.search(rb"/Contents\s+(\d+)\s+0\s+R", head).group(1)]
    data = b"\n".join(doc.stream(int(r)) for r in refs)
    tlm, lead = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), 0.0  # the text line matrix, the leading
    ctm, saved = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), []
    font = Font.__new__(Font)
    font.width, font.map = 1, None
    operands, array, out = [], None, []

    def at():
        return apply(multiply(tlm, ctm), 0.0, 0.0)
    for tok in TOKEN.findall(data):
        if tok == b"[":
            array = []
        elif tok == b"]":
            operands.append(array or [])
            array = None
        elif tok[:1] in b"(<":
            (array if array is not None else operands).append(string_bytes(tok))
        elif re.fullmatch(rb"-?\d*\.?\d+", tok):
            if array is None:
                operands.append(float(tok))
        elif tok.startswith(b"/"):
            operands.append(tok[1:])
        else:
            op = tok
            if op == b"q":
                saved.append(ctm)
            elif op == b"Q" and saved:
                ctm = saved.pop()
            elif op == b"cm" and len(operands) >= 6:
                ctm = multiply(tuple(operands[-6:]), ctm)
            elif op == b"BT":
                tlm = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
            elif op == b"Tf" and len(operands) >= 2 and operands[-2] in fonts:
                font = fonts[operands[-2]]
            elif op == b"Tm" and len(operands) >= 6:
                tlm = tuple(operands[-6:])
            elif op in (b"Td", b"TD") and len(operands) >= 2:
                tlm = multiply((1.0, 0.0, 0.0, 1.0, operands[-2], operands[-1]), tlm)
                if op == b"TD":
                    lead = -operands[-1]
            elif op == b"TL" and operands:
                lead = operands[-1]
            elif op == b"T*":
                tlm = multiply((1.0, 0.0, 0.0, 1.0, 0.0, -lead), tlm)
            elif op == b"TJ" and operands and isinstance(operands[-1], list):
                out.append((*at(), "".join(font.decode(s) for s in operands[-1] if isinstance(s, bytes))))
            elif op in (b"Tj", b"'", b'"') and operands and isinstance(operands[-1], bytes):
                out.append((*at(), font.decode(operands[-1])))
            operands = []
    return out


def lines(pieces):
    """Text pieces as lines, top to bottom, each a list of its cells left to right."""
    rows = []
    for x, y, text in sorted(pieces, key=lambda p: (-p[1], p[0])):
        if not text.strip():
            continue
        if rows and abs(rows[-1][0] - y) <= LINE_TOLERANCE:
            rows[-1][1].append((x, text.strip()))
        else:
            rows.append([y, [(x, text.strip())]])
    return [[t for _, t in sorted(cells)] for _, cells in rows]


def pages(data):
    """Each page of a PDF (bytes), in order, as lines of cells."""
    doc = Document(data)
    cache = {}
    for num in doc.pages():
        yield lines(page_pieces(doc, num, cache))
