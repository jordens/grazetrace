import unittest

import numpy as np
from rasterio.io import MemoryFile
from rasterio.transform import from_origin

from grazetrace.terrain import PolarLola


class PolarLimb(unittest.TestCase):
    def test_encoded_heights_require_conversion_to_metres(self):
        with MemoryFile() as memory:
            with memory.open(
                driver="GTiff",
                width=2,
                height=2,
                count=1,
                dtype="float32",
                crs="IAU_2015:30135",
                transform=from_origin(-60, 60, 60, 60),
            ) as dem:
                dem.scales = (0.5,)
            with self.assertRaisesRegex(ValueError, "unscaled"):
                PolarLola(memory.name)

    def test_ridge_at_known_stereographic_depth(self):
        radius = 1737400
        step = 1000
        samples = np.zeros((2, 500), dtype="float32")
        # On the equatorward ray from the pole, x = 2 R tan(beta/2).
        # A winning ridge on a block boundary must survive terrain pruning.
        samples[:, 256] = 900
        samples[:, 243] = 300
        with MemoryFile() as memory:
            with memory.open(
                driver="GTiff",
                width=500,
                height=2,
                count=1,
                dtype="float32",
                crs="IAU_2015:30135",
                transform=from_origin(-250000, 900, step, step),
            ) as dem:
                dem.write(samples, 1)
            terrain = PolarLola(memory.name)
        pole = np.array([0, 0, -1])
        beta = 2 * np.arctan(6500 / (2 * radius))
        expected = (radius + 900) * np.cos(beta)
        other = (radius + 300) * np.cos(beta)
        radials = np.repeat(pole[None, :], 2, axis=0)
        directions = np.array([[0, -1, 0], [0, 1, 0]])
        np.testing.assert_allclose(
            terrain.radii(radials, directions, sides=True),
            [[expected, other], [other, expected]],
            rtol=0,
            atol=0.25,
        )
        depth = np.empty(2)
        np.testing.assert_allclose(
            terrain.radii(radials, directions, depth_m=depth),
            expected,
            rtol=0,
            atol=0.25,
        )
        np.testing.assert_allclose(
            depth, np.array([-1, 1]) * (radius + 900) * np.sin(beta), rtol=0, atol=1
        )
        with self.assertRaisesRegex(ValueError, "does not cover"):
            terrain.radius(pole, np.array([1, 0, 0]))

    def test_interior_maximum_between_four_centres(self):
        for pole, code in ((-1, 30135), (1, 30130)):
            with self.subTest(pole=pole):
                self.check_interior_maximum(pole, code)

    def check_interior_maximum(self, hemisphere, code):
        radius = 1737400
        # Along x=y the two high off-diagonal samples produce a 500 m
        # arch. Both endpoints of the traversed patch have zero elevation.
        samples = np.zeros((401, 401), dtype="float32")
        samples[198, 203] = samples[197, 202] = 1000
        with MemoryFile() as memory:
            with memory.open(
                driver="GTiff",
                width=401,
                height=401,
                count=1,
                dtype="float32",
                crs=f"IAU_2015:{code}",
                transform=from_origin(-200500, 200500, 1000, 1000),
            ) as dem:
                dem.write(samples, 1)
            terrain = PolarLola(memory.name)
        direction = np.array([-hemisphere, 1, 0]) / np.sqrt(2)
        pole = np.array([0, 0, hemisphere])
        origin = 2 * np.arctan(2000 * np.sqrt(2) / (2 * radius))
        radial = pole * np.cos(origin) + direction * np.sin(origin)
        starward = direction * np.cos(origin) - pole * np.sin(origin)
        edge = terrain.radius(radial, starward)
        beta = 2 * np.arctan(2500 * np.sqrt(2) / (2 * radius))
        midpoint = pole * np.cos(beta) + direction * np.sin(beta)
        np.testing.assert_allclose(
            terrain.display_radii(midpoint[None]), radius + 500, rtol=0, atol=1e-6
        )
        lower = (radius + 500) * np.cos(beta - origin)
        self.assertGreaterEqual(edge + 0.25, lower)
        self.assertLessEqual(edge, radius + 500)
        terrain.height[198, 203] = np.nan
        self.assertTrue(np.isnan(terrain.display_radii(midpoint[None])[0]))
        with self.assertRaisesRegex(ValueError, "missing lunar terrain"):
            terrain.radius(radial, starward)
