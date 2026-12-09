import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from astropy.coordinates import Angle
from rasterio.io import MemoryFile
from rasterio.transform import from_origin

from grazetrace.sightline import sightline


class StationBearing(unittest.TestCase):
    def test_surface_and_incomplete_coverage(self):
        sky = SimpleNamespace(
            az=Angle([20, 0, 0], "deg"), alt=Angle([25, 30, 30], "deg")
        )
        with (
            patch("grazetrace.sightline.target_pointing", return_value=sky),
            MemoryFile() as memory,
            memory.open(
                driver="GTiff",
                width=1,
                height=2,
                count=1,
                dtype="float32",
                nodata=-9999,
                transform=from_origin(-0.001, 0.002, 0.002, 0.001),
            ) as raster,
        ):
            raster.write(np.array([[-9999], [10]], dtype="float32"), 1)
            # The far end crosses into the missing northern pixel.
            args = ((0, 0, 0), "2026-01-01", 60, (1, 0, 0))
            result = sightline(*args, (raster,))
            self.assertNotIn("surface", result)
            self.assertAlmostEqual(result["end"][0], 0.00181, places=5)
            raster.write(np.full((2, 1), 10, dtype="float32"), 1)
            sightline.cache_clear()
            surface = sightline(*args, (raster,))["surface"]
            self.assertEqual(surface["distance"], 5)
            # The limiting sample is on the first bearing, east of the centre sightline.
            lat, lon = surface["point"]
            self.assertAlmostEqual(lat * 110574, 5 * np.cos(np.deg2rad(20)), places=3)
            self.assertAlmostEqual(lon * 111319, 5 * np.sin(np.deg2rad(20)), places=3)
            self.assertAlmostEqual(
                surface["margin"], 25 - np.degrees(np.arctan2(10, 5)), places=4
            )
