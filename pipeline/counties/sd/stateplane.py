"""California State Plane zone 6, NAD83, US survey feet (EPSG:2230) to longitude and latitude: the
parcel layer's x_coord/y_coord (SanGIS's approximate parcel centroid). Lambert conformal conic with
two standard parallels on GRS 80 (EPSG guidance note 7-2, section 1.3.1.1). NAD83 and WGS 84
differ by about a meter here, under the 6-decimal rounding's 0.1 m."""
import math

FT = 1200 / 3937                     # US survey foot, meters
A, F = 6378137.0, 1 / 298.257222101  # GRS 80
E = math.sqrt(F * (2 - F))
LAT1, LAT2, LAT0 = (math.radians(d + m / 60) for d, m in ((33, 53), (32, 47), (32, 10)))
LON0 = math.radians(-116.25)
X0, Y0 = 2_000_000.0, 500_000.0      # false easting and northing, meters


def _m(lat):
    return math.cos(lat) / math.sqrt(1 - (E * math.sin(lat)) ** 2)


def _t(lat):
    s = E * math.sin(lat)
    return math.tan(math.pi / 4 - lat / 2) / ((1 - s) / (1 + s)) ** (E / 2)


N = (math.log(_m(LAT1)) - math.log(_m(LAT2))) / (math.log(_t(LAT1)) - math.log(_t(LAT2)))
AF = A * _m(LAT1) / (N * _t(LAT1) ** N)
R0 = AF * _t(LAT0) ** N


def to_lonlat(x_ft, y_ft):
    """(lon, lat) in degrees, 6 decimals, of a zone 6 point in US survey feet."""
    dx, dy = x_ft * FT - X0, R0 - (y_ft * FT - Y0)
    r = math.copysign(math.hypot(dx, dy), N)
    t = (r / AF) ** (1 / N)
    theta = math.atan2(dx, dy)
    lat = math.pi / 2 - 2 * math.atan(t)
    for _ in range(8):
        s = E * math.sin(lat)
        lat = math.pi / 2 - 2 * math.atan(t * ((1 - s) / (1 + s)) ** (E / 2))
    return round(math.degrees(theta / N + LON0), 6), round(math.degrees(lat), 6)
