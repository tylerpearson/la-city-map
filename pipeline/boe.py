"""The State Board of Equalization's inflation factors, one statewide table for every county, and
the base-year convention every county's roll follows.

Prop 13 (Revenue and Taxation Code 51(a)(1)(C)) lets a base value rise each roll by the California
CPI change, at most 2%. FACTORS[Y] is the factor of roll Y, the one whose lien date is 1 January Y
(fiscal year Y-(Y+1)): Letter to Assessors No. 2026/002 (2026-01-13), "Final inflation factors for
current and prior years", https://www.boe.ca.gov/proptaxes/pdf/lta26002.pdf. SF checked 2008 on
against its rolls, SD 2001 on against its layer, CC 1996 on against its deeds.

What a county does with the factors (which rolls a sale carries, how its Assessor rounds or
truncates each step) is its own; growth() and trend() are only the plain product. San Diego,
San Francisco, Contra Costa, Sonoma and San Joaquin use the table; LA and San Bernardino read base
years off their rolls.
"""
import math

FACTORS = {
    1976: 1.02, 1977: 1.02, 1978: 1.02, 1979: 1.02, 1980: 1.02, 1981: 1.02, 1982: 1.02, 1983: 1.01,
    1984: 1.02, 1985: 1.02, 1986: 1.02, 1987: 1.02, 1988: 1.02, 1989: 1.02, 1990: 1.02, 1991: 1.02,
    1992: 1.02, 1993: 1.02, 1994: 1.02, 1995: 1.0119, 1996: 1.0111, 1997: 1.02, 1998: 1.02,
    1999: 1.01853, 2000: 1.02, 2001: 1.02, 2002: 1.02, 2003: 1.02, 2004: 1.01867, 2005: 1.02,
    2006: 1.02, 2007: 1.02, 2008: 1.02, 2009: 1.02, 2010: 0.99763, 2011: 1.00753, 2012: 1.02,
    2013: 1.02, 2014: 1.00454, 2015: 1.01998, 2016: 1.01525, 2017: 1.02, 2018: 1.02, 2019: 1.02,
    2020: 1.02, 2021: 1.01036, 2022: 1.02, 2023: 1.02, 2024: 1.02, 2025: 1.02, 2026: 1.02,
}
PROP13_BASE = 1975      # every base value starts no earlier: the 1975-76 roll
FIRST, LAST = min(FACTORS), max(FACTORS)


def base_year_of(date):
    """The base year a change of ownership on `date` (anything with .year and .month) gets, as
    county rolls record it: the year in which its fiscal year (July to June) ends. A sale from July
    to December counts toward the next year: August 2025 is 2026, March 2025 is 2025. Every
    region's published year follows it, so one sale reads one year everywhere."""
    return date.year + (date.month >= 7)


def growth(first, last):
    """The product of the factors of rolls `first` through `last` (1 when first > last), in roll
    order. KeyError for a roll outside the table."""
    return math.prod(FACTORS[y] for y in range(first, last + 1))


def trend(base_year, roll_year):
    """The factor that carries a value set in `base_year` to `roll_year`'s roll: the product of
    every later roll's factor (1 when base_year >= roll_year)."""
    return growth(base_year + 1, roll_year)
