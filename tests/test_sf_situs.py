"""San Francisco's PROPLOC situs (pipeline/counties/sf/situs.py), on real FY2026-27 roll strings."""
import unittest

from tests import _path  # noqa: F401
import parcels
from counties.sf import situs

# (PROPLOC as the roll has it, (house_no, street, unit))
CASES = [
    ("0000 2035 44TH                AV0000 ", (2035, "44TH AVE", "")),
    ("0000 3508 SACRAMENTO          ST0000 ", (3508, "SACRAMENTO ST", "")),
    ("0000 0073 HIGH                ST0000 ", (73, "HIGH ST", "")),
    ("0000 0122 NAPLES              ST0000 ", (122, "NAPLES ST", "")),
    ("0000 0441 MASON               ST0510 ", (441, "MASON ST", "510")),
    ("0000 2465 UNION               ST0003 ", (2465, "UNION ST", "3")),
    ("0000 0888 07TH                ST0142 ", (888, "7TH ST", "142")),
    ("0000 1601 FRANKLIN            ST0000 ", (1601, "FRANKLIN ST", "")),
    ("0000 0340 ROOSEVELT           WY0000 ", (340, "ROOSEVELT WAY", "")),
    ("0000 0000 FITZGERALD          AV0000 ", (None, "FITZGERALD AVE", "")),
    ("0000 0900 NORTH POINT         ST0000 ", (900, "NORTH POINT ST", "")),
    ("0000 0077 DOW                 PL0307 ", (77, "DOW PL", "307")),
    ("0000 6600 GEARY               BL0000 ", (6600, "GEARY BLVD", "")),
    ("0000 1177 CALIFORNIA          ST0201 ", (1177, "CALIFORNIA ST", "201")),
    ("0000 2077 JACKSON             ST0017 ", (2077, "JACKSON ST", "17")),
    ("0000 0043 FAIRFIELD           WY0000 ", (43, "FAIRFIELD WAY", "")),
    ("0000 0646 JOOST               AV0000 ", (646, "JOOST AVE", "")),
    ("2520 2514 POLK                ST0000 ", (2514, "POLK ST", "")),          # a range: the second number
    ("2809 2801 TAYLOR              ST0000", (2801, "TAYLOR ST", "")),         # no trailing space
    ("2722A2720 HYDE                ST0000 ", (2720, "HYDE ST", "")),
    ("2636B2632CHYDE                ST0000 ", (2632, "HYDE ST", "")),          # letter suffixes dropped
    ("0000 0870ANORTH POINT         ST0000 ", (870, "NORTH POINT ST", "")),
    ("0000 0285 TELEGRAPH HILL      BL0000 ", (285, "TELEGRAPH HILL BLVD", "")),
    ("0000 0025 BRET HARTE          TE0000 ", (25, "BRET HARTE TER", "")),
    ("0730A0730 GREAT               HW0000 ", (730, "GREAT HWY", "")),
    ("0000 0025 BERGEN              AL0000 ", (25, "BERGEN ALY", "")),
    ("0007 0001 09TH                AV0000 ", (1, "9TH AVE", "")),
    ("0000 0201 02ND                ST0000 ", (201, "2ND ST", "")),
    ("0000 1688 PINE                STE706 ", (1688, "PINE ST", "E706")),
    ("0000 1220 LA PLAYA              0206 ", (1220, "LA PLAYA", "206")),     # no street type
    ("0000 0675 TENNESSEE           ST000A ", (675, "TENNESSEE ST", "A")),
    ("0000 2288 BROADWAY              001S ", (2288, "BROADWAY", "1S")),
    ("0000 0000 I-280 SOUTHBOUND      0000 ", (None, "I-280 SOUTHBOUND", "")),
    ("0000 0000 I-280 N OFF         RA0000 ", (None, "I-280 N OFF RAMP", "")),
    ("", (None, "", "")),
]


class Parse(unittest.TestCase):
    def test_real_samples(self):
        self.assertGreaterEqual(len(CASES), 30)
        for text, want in CASES:
            with self.subTest(text=text):
                self.assertEqual(tuple(situs.parse(text)), want)

    def test_eas_spelling_normalizes_the_same(self):
        # EAS writes the full type and a zero-padded ordinal: both meet the roll's spelling.
        self.assertEqual(situs.street("04TH", "ST"), "4TH ST")
        self.assertEqual(situs.street("44TH", "AVE"), situs.parse(CASES[0][0]).street)
        self.assertEqual(situs.street("BROADWAY", ""), "BROADWAY")

    def test_shared_address_reads_it(self):
        s = situs.parse("0000 0888 07TH                ST0142 ")

        class Rec:
            house_no, fraction, direction, street, unit = s.house_no, "", "", s.street, s.unit
        self.assertEqual(parcels.address(Rec), "888 7th St #142")


if __name__ == "__main__":
    unittest.main()
