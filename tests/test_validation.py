"""The helpers every county's validate.py shares (pipeline/validation.py)."""
import importlib
import tempfile
import unittest
from pathlib import Path

from tests import _path  # noqa: F401
import validation


class Helpers(unittest.TestCase):
    def test_pct(self):
        self.assertEqual(validation.pct(1, 3), 33.3)
        self.assertIsNone(validation.pct(1, 0))

    def test_deciles(self):
        self.assertIsNone(validation.deciles([1, 2, None]))
        self.assertEqual(len(validation.deciles(range(100))), 9)
        self.assertEqual(validation.deciles([0.123] * 10), [0.12] * 9)

    def test_non_market_ratios_with_no_sales(self):
        from counties.la.config import COUNTY
        got = validation.non_market_ratios([], COUNTY)
        self.assertEqual((got["candidates"], got["judged"], got["below"]), (0, 0, 0))
        self.assertEqual(len(got["histogram"]), 31)
        self.assertEqual(got["trough"], 0.5)


class PidScan(unittest.TestCase):
    SHAPE = r"[0-9]{3}-?[0-9]{3}-?[0-9]{3}"

    def scan(self, files, pids=("123456789",)):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "build" / "xx"
            out.mkdir(parents=True)
            for name, text in files.items():
                (out / name).write_text(text)
            dashed = lambda p: (p, f"{p[:3]}-{p[3:6]}-{p[6:]}")
            return validation.pid_scan(out, root, pids, 1, dashed, self.SHAPE, n=len(pids))

    def test_finds_a_parcel_number_after_a_hyphen_or_space(self):
        got = self.scan({"a.json": '{"slug": "apn-123-456-789"}', "b.txt": "parcel 123456789\n"})
        self.assertEqual(got["hits"], [{"file": "build/xx/a.json", "count": 1},
                                       {"file": "build/xx/b.txt", "count": 1}])

    def test_a_bare_json_number_is_a_coincidence(self):
        got = self.scan({"a.json": '{"tax": 123456789, "v": [123456789], "gap": -123456789}'})
        self.assertEqual((got["hits"], got["numericCoincidences"]), ([], 3))

    def test_a_dashed_spelling_as_text_is_a_hit(self):
        got = self.scan({"a.json": '["123-456-789"]'})
        self.assertEqual(got["hits"], [{"file": "build/xx/a.json", "count": 1}])

    def test_a_longer_number_or_decimal_or_other_parcel_is_not_a_hit(self):
        got = self.scan({"a.json": '{"x": 1234567890, "y": 0.123456789, "z": "h123456789", "w": "987654321"}'})
        self.assertEqual((got["hits"], got["numericCoincidences"]), ([], 0))

    def test_skips_validation_json(self):
        got = self.scan({"validation.json": "123-456-789", "a.json": "{}"})
        self.assertEqual((got["files"], got["hits"]), (1, []))


class CountySpellings(unittest.TestCase):
    """Each county's scan shape matches every spelling it searches for; one it could not match
    would never be found. The ids cover every shape of the county's pid_shape."""
    PIDS = {"cc": ("257322013",), "sd": ("1234567890",), "sf": ("0001001", "0047C001", "0001001A", "3721A002B"),
            "sj": ("12345678",), "son": ("001-011-004",)}

    def spellings(self, county, pid):
        mod = importlib.import_module(f"counties.{county}.validate")
        if county == "son":
            return mod, mod.spellings_of({pid: {"Asmt": "001011004000"}})(pid)
        return mod, mod.spellings(pid)

    def test_each_spelling_fits_the_scan_shape(self):
        for county, pids in self.PIDS.items():
            for pid in pids:
                mod, forms = self.spellings(county, pid)
                for form in forms:
                    with self.subTest(county=county, form=form):
                        self.assertRegex(form, rf"^(?:{mod.SCAN_SHAPE})$")

    def test_sf_lettered_block_is_found(self):
        from counties.sf import validate as sf
        self.assertEqual(sf.spellings("0047C001"), ("0047C001", "0047C 001"))
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "sf"
            out.mkdir()
            (out / "a.json").write_text('["lot 0047C001", "0047C 001", "x 0002001"]')
            got = validation.pid_scan(out, Path(tmp), ("0047C001",), 1, sf.spellings, sf.SCAN_SHAPE, n=1)
        self.assertEqual(got["hits"], [{"file": "sf/a.json", "count": 2}])


if __name__ == "__main__":
    unittest.main()
