"""site/method.html states each region's non-market cut as its CountyConfig sets it: every region has
one paragraph marked data-non-market="<id>", and it gives the region's percentages."""
import re
import unittest
from pathlib import Path

from tests import _path  # noqa: F401
import config
import counties

METHOD = Path(__file__).resolve().parent.parent / "site" / "method.html"


def paragraphs():
    """{region id: text} of the paragraphs marked data-non-market."""
    html = METHOD.read_text()
    return {m[1]: re.sub(r"<[^>]+>", "", m[2]) for m in re.finditer(r'<p data-non-market="(\w+)">(.*?)</p>', html, re.S)}


def percent(share):
    return f"{round(share * 100)}%"


class NonMarketCopy(unittest.TestCase):
    def test_every_region_states_its_own_cut(self):
        found = paragraphs()
        for rid in config.REGIONS:
            cfg = counties.get(rid).config
            with self.subTest(region=rid):
                self.assertIn(rid, found)
                text = found[rid]
                self.assertIn(percent(cfg.non_market_share), text)
                if cfg.non_market_hox_share:
                    self.assertIn(percent(cfg.non_market_hox_share), text)
                    self.assertIn("homeowner's exemption", text)
                else:
                    self.assertNotIn("homeowner's exemption", text)


if __name__ == "__main__":
    unittest.main()
