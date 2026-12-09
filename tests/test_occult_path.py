import unittest

from grazetrace.occult import annual_paths, read_path


class PublishedPath(unittest.TestCase):
    def test_annual_midnight_and_rounded_coordinate(self):
        events, omitted = annual_paths("""Grazing Occultations
# 1: DEC. 31, 2026  STAR:    MOON: 30% SUNLIT, WAXING
 SOUTHERN LIMIT GRAZE   SAO 123, MAG. 5.6
EAST LONG.  NORTH LAT. UNIVERS.TIME
- 1 0 0   39 59 60   23 59 59.9  30 180 1.7 -11 170 12DA
  0 0 0   40 30 0     0  0  1.3  29 181 1.8 -12 171 13DA
# 2: JAN. 1, 2027 BODY: Mars MOON: 80% SUNLIT
""")
        self.assertEqual(omitted, ["#2 planetary target"])
        self.assertEqual(events[0]["target"], "SAO 123")
        self.assertEqual(events[0]["rows"][0][0], 40)
        self.assertEqual(
            events[0]["rows"][1], (40.5, 0, "2027-01-01T00:00:01.300000Z", 29, -12)
        )

    def test_signed_zero_and_date_rollover(self):
        target, altitude, rows = read_path(
            """Grazing Occultation of    123 AB   Magnitude 6
Date: 2026 Dec 31 23h 59m, to 2027 Jan 01 0h 1m
Nominal site altitude 25m
E. Longit. Latitude U.T.
-  0 30  0   - 0 15 0   23 59 59
+  0 15 30    1 30 0    0  0  3
Path coordinates are referred to WGS84
"""
        )
        self.assertEqual((target, altitude), ("123 AB", 25))
        self.assertEqual(rows[0], (-0.25, -0.5, "2026-12-31T23:59:59Z"))
        self.assertEqual(rows[1], (1.5, 15.5 / 60, "2027-01-01T00:00:03Z"))
