import unittest
from unittest.mock import patch

import numpy as np

from grazetrace.terrain import CylindricalLola


class GlobalLimb(unittest.TestCase):
    def test_longitude_seam_and_poles(self):
        samples = np.arange(32, dtype="int16").reshape(4, 8)
        with patch("grazetrace.terrain.rasterio.open") as opened:
            src = opened.return_value.__enter__.return_value
            src.driver, src.width, src.height = "PDS", 8, 4
            src.scales, src.offsets = (0.5,), (1737400,)
            src.read.return_value = np.ma.array(samples)
            terrain = CylindricalLola("native.lbl")
        points = np.array([[1, 0, 0], [0, 0, 1], [0, 0, -1]])
        # At zero longitude and latitude the four centres straddle the seam.
        expected = [samples[1:3, [0, -1]].mean(), samples[0].mean(), samples[-1].mean()]
        np.testing.assert_allclose(
            terrain.patch(points)[0] - terrain.offset, 0.5 * np.array(expected)
        )
