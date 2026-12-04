"""A stdlib reader for one sheet of an .xlsx workbook (no openpyxl): the sheet is found by its name
through xl/workbook.xml and its relationships, and streamed with ElementTree.iterparse, so a
265 MB sheet never sits in memory."""
import re
import zipfile
import xml.etree.ElementTree as ET

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PKG_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def sheet_names(book):
    """{sheet name: member path inside the zip}, in workbook order."""
    rels = ET.fromstring(book.read("xl/_rels/workbook.xml.rels"))
    target = {r.get("Id"): r.get("Target") for r in rels.iter(PKG_NS + "Relationship")}
    out = {}
    for sheet in ET.fromstring(book.read("xl/workbook.xml")).iter(NS + "sheet"):
        path = target[sheet.get(REL_NS + "id")]
        out[sheet.get("name")] = path.lstrip("/") if path.startswith("/") else "xl/" + path
    return out


def shared_strings(book):
    if "xl/sharedStrings.xml" not in book.namelist():
        return []
    out = []
    with book.open("xl/sharedStrings.xml") as f:
        for _, el in ET.iterparse(f):
            if el.tag == NS + "si":
                out.append("".join(t.text or "" for t in el.iter(NS + "t")))
                el.clear()
    return out


def column(ref):
    """0-based column index of a cell reference ("AB12" -> 27)."""
    n = 0
    for ch in re.match(r"[A-Z]+", ref)[0]:
        n = n * 26 + ord(ch) - 64
    return n - 1


def rows(path, name):
    """Every row of the sheet called `name`, as a list of strings (blank cells ""). SystemExit when
    the workbook has no such sheet."""
    with zipfile.ZipFile(path) as book:
        names = sheet_names(book)
        if name not in names:
            raise SystemExit(f"{path} has no sheet {name!r}; it has {', '.join(names)}")
        strings = shared_strings(book)
        with book.open(names[name]) as f:
            for _, el in ET.iterparse(f):
                if el.tag != NS + "row":
                    continue
                row = []
                for c in el.iter(NS + "c"):
                    i, kind, v = column(c.get("r")), c.get("t"), c.find(NS + "v")
                    if kind == "inlineStr":
                        val = "".join(t.text or "" for t in c.iter(NS + "t"))
                    elif v is None:
                        val = ""
                    elif kind == "s":
                        val = strings[int(v.text)]
                    else:
                        val = v.text or ""
                    row.extend([""] * (i - len(row)))
                    row.append(val)
                el.clear()
                yield row
