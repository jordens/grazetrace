import json
import unittest
from pathlib import Path

import numpy as np
import spiceypy as spice
from astropy.coordinates import AltAz, get_body
from astropy.time import Time
from astropy.utils import iers

from grazetrace.fetch import default_data_directory
from grazetrace.geometry import location, propagated_star, stellar_ray, target_pointing
from grazetrace.preparation import track_preview
from grazetrace.survey import clipped_parts, map_rows, search


class RegionalSearch(unittest.TestCase):
    def test_map_keeps_timing_fold_on_a_straight_track(self):
        rows = [
            [0, x, t, 30, -15, -0.5, 50, 0] for x, t in enumerate([0, 10, 20, 30, 15])
        ]
        self.assertEqual(map_rows(rows), [rows[0], rows[3], rows[4]])

    def test_crosses_box_between_samples_at_dateline(self):
        rows = np.array([[10, 178, 0, 10], [10, -178, 8, 10]], dtype=float)
        [part] = clipped_parts(rows, (179, 0, 181, 20, 0, 8))
        np.testing.assert_allclose(part[:, 1:3], [[179, 2], [181, 6]])

    @unittest.skipUnless(
        (default_data_directory() / "de440s.bsp").exists(), "needs DE440s"
    )
    def test_rheinsberg_southern_limit_and_scout(self):
        event = json.loads(Path("events/zc3380-2027.json").read_text())
        # Test the common direction-only catalogue path all the way into Scout.
        star = dict(event["star"], parallax_mas=None)
        with (
            spice.KernelPool([str(default_data_directory() / "de440s.bsp")]),
            iers.conf.set_temp("auto_download", False),
        ):
            [path] = search(
                [star],
                Time("2027-01-12"),
                Time("2027-01-13"),
                (12.80, 53.0, 12.98, 53.15),
            )
            self.assertEqual(path["limit"], "S")
            lat, lon, unix, altitude, sun, cusp, _, gap, moon = path["rows"][
                len(path["rows"]) // 2
            ]
            # The documented Rheinsberg event is a dark graze in twilight/night.
            self.assertAlmostEqual(altitude, 22, delta=1)
            self.assertLess(abs(moon - altitude), 0.3)
            self.assertAlmostEqual(sun, -20, delta=1)
            self.assertGreater(cusp, 0)
            self.assertAlmostEqual(gap, 3, delta=0.5)
            epoch = Time(unix, format="unix")
            reference = {"latitude": lat, "longitude": lon, "height": 0}
            observer = location(reference)
            lunar_centre = get_body("moon", epoch, observer, ephemeris="builtin")
            self.assertAlmostEqual(
                moon,
                lunar_centre.transform_to(
                    AltAz(obstime=epoch, location=observer)
                ).alt.deg,
                delta=0.02,
            )
            nodes = track_preview(
                dict(event, star=star, epoch=epoch.isot, reference=reference)
            )
            middle = nodes[len(nodes) // 2]
            self.assertLess(abs(middle[2] - unix), 20)
            self.assertLess(
                np.hypot(middle[0] - lat, (middle[1] - lon) * 0.6) * 112, 20
            )
            self.assertLess(abs((epoch - Time("2027-01-12T17:34")).sec), 60)

    def test_direction_only_has_no_observer_parallax(self):
        event = json.loads(Path("events/zc3380-2027.json").read_text())
        epoch = Time(event["epoch"])
        star = propagated_star(dict(event["star"], parallax_mas=None), epoch)
        rays = stellar_ray(star, np.array([[0, 0, 0], [1e8, -1e8, 0]]))
        np.testing.assert_array_equal(rays[0], rays[1])
        with iers.conf.set_temp("auto_download", False):
            self.assertGreater(
                target_pointing(location(event["reference"]), epoch, star).alt.deg, 20
            )
