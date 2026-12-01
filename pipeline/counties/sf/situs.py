"""The FY2026-27 roll's PROPLOC situs, fixed width:

    [0:4]  range end ("0000" when the parcel has one number), [4] its letter suffix
    [5:9]  house number, [9] its letter suffix
    [10:30] street name, space padded, ordinals zero padded ("02ND")
    [30:32] street type code ("ST", "AV", ...; blank for "BROADWAY", "THE EMBARCADERO")
    [32:36] unit, zero padded ("0000": none)

e.g. "2809 2801 TAYLOR              ST0000" is 2801 Taylor St (2801-2809). The street is returned
upper case with its type, like LA's SitusStreet ("TAYLOR ST", "2ND AVE"). Letter suffixes on the
number are dropped (the shared address has no place for them; about 0.6% of rows).
"""
import re
from typing import NamedTuple

# The roll's two-letter street types, as the Enterprise Addressing System spells them.
STREET_TYPES = {
    "AV": "AVE", "BL": "BLVD", "WY": "WAY", "TE": "TER", "HW": "HWY", "CR": "CIR", "AL": "ALY",
    "PK": "PARK", "PZ": "PLZ", "SW": "STWY", "RW": "ROW", "WK": "WALK", "XI": "XING", "RA": "RAMP",
    "PG": "PSGE",
}
ORDINAL = re.compile(r"\b0+(\d+(?:ST|ND|RD|TH))\b")


class Situs(NamedTuple):
    house_no: int | None
    street: str   # "TAYLOR ST"; "" when the roll has none
    unit: str     # "" when none


def street(name, kind):
    """("02ND", "AV") -> "2ND AVE"."""
    name = ORDINAL.sub(r"\1", " ".join(name.split()))
    kind = kind.strip()
    return " ".join(p for p in (name, STREET_TYPES.get(kind, kind)) if p)


def parse(proploc):
    text = (proploc or "").ljust(36)
    digits = text[5:9].strip()
    number = int(digits) if digits.isdigit() else 0
    unit = text[32:36].strip().lstrip("0")
    return Situs(number or None, street(text[10:30], text[30:32]), unit)
