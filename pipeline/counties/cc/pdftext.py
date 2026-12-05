"""Text lines from a simple PDF, stdlib only: enough for the Auditor-Controller's rate book, an Excel
export whose pages draw each cell as its own text object (an absolute `Tm`, then a `TJ` or `Tj` of
WinAnsi strings) in FlateDecode content streams. Not a general PDF reader: no object streams,
fonts with custom encodings, or rotated text.
"""
import re
import zlib

STREAM = re.compile(rb"<<(?:(?!>>\s*stream).)*?/FlateDecode(?:(?!>>\s*stream).)*?>>\s*stream\r?\n(.*?)endstream", re.S)
TOKEN = re.compile(rb"\((?:\\.|[^\\)])*\)|\[|\]|-?\d*\.?\d+|/[^\s/\[\]()<>]+|[A-Za-z'\"*]+", re.S)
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
        nxt = raw[i + 1:i + 2]
        octal = re.match(rb"[0-7]{1,3}", raw[i + 1:i + 4])
        if octal:
            out.append(int(octal.group(), 8) & 0xFF)
            i += 1 + len(octal.group())
        else:
            out += ESCAPES.get(nxt, nxt)
            i += 2
    return bytes(out).decode("cp1252", errors="replace")


def pieces(content):
    """(x, y, text) for each text-showing operator of one content stream."""
    x = y = 0.0
    operands, array, out = [], None, []
    for tok in TOKEN.findall(content):
        if tok == b"[":
            array = []
        elif tok == b"]":
            operands.append(array or [])
            array = None
        elif tok.startswith(b"("):
            (array if array is not None else operands).append(unescape(tok[1:-1]))
        elif re.fullmatch(rb"-?\d*\.?\d+", tok):
            if array is None:
                operands.append(float(tok))
        elif tok.startswith(b"/"):
            operands.append(tok)
        else:
            op = tok
            if op == b"Tm" and len(operands) >= 6:
                x, y = operands[-2], operands[-1]
            elif op == b"Td" and len(operands) >= 2:
                x, y = x + operands[-2], y + operands[-1]
            elif op == b"TJ" and operands and isinstance(operands[-1], list):
                out.append((x, y, "".join(s for s in operands[-1] if isinstance(s, str))))
            elif op in (b"Tj", b"'", b'"') and operands and isinstance(operands[-1], str):
                out.append((x, y, operands[-1]))
            operands = []
    return out


def lines(content):
    """One stream's text as lines, top to bottom, each a list of its cells left to right."""
    rows = []
    for x, y, text in sorted(pieces(content), key=lambda p: (-p[1], p[0])):
        if not text.strip():
            continue
        if rows and abs(rows[-1][0] - y) <= LINE_TOLERANCE:
            rows[-1][1].append((x, text.strip()))
        else:
            rows.append([y, [(x, text.strip())]])
    return [[t for _, t in sorted(cells)] for _, cells in rows]


def pages(data):
    """Each content stream that shows text, as lines (file order, which need not be page order)."""
    for m in STREAM.finditer(data):
        try:
            content = zlib.decompress(m.group(1))
        except zlib.error:
            continue
        if b"BT" in content:
            yield lines(content)
