import unittest

import numpy as np

from grazetrace.lunar_map import surface_crossings
from grazetrace.profile import depth_colormap


class LunarMap(unittest.TestCase):
    def test_entry_and_reverse_hit_on_sphere(self):
        class Sphere:
            outer_radius = 1001

            def display_radii(self, points):
                return np.full(len(points), 1000)

        impact = 995
        beta = np.arccos(impact / 1000)
        enters, leaves, missing = surface_crossings(
            Sphere(), np.eye(3)[0], np.eye(3)[1], impact, np.linspace(-0.2, 0.2, 1001)
        )
        np.testing.assert_allclose([enters, leaves], [[-beta], [beta]], atol=1e-6)
        self.assertFalse(missing)

    def test_separate_ridges_and_missing_starward_data(self):
        class TwoRidges:
            outer_radius = 1100
            missing = False

            def display_radii(self, points):
                beta = np.arctan2(points[:, 1], points[:, 0])
                # The projected relief crosses zero at ±0.06 and ±0.10.
                relief = 0.02 - abs(abs(beta) - 0.08)
                radius = (1000 + relief) / np.cos(beta)
                if self.missing:
                    radius[beta > 0.09] = np.nan
                return radius

        terrain = TwoRidges()
        args = (
            terrain,
            np.eye(3)[0],
            np.eye(3)[1],
            1000,
            np.linspace(-0.15, 0.15, 301),
        )
        enters, leaves, missing = surface_crossings(*args)
        np.testing.assert_allclose(enters, [-0.10, 0.06], atol=1e-8)
        np.testing.assert_allclose(leaves, [-0.06, 0.10], atol=1e-8)
        self.assertFalse(missing)
        terrain.missing = True
        enters, leaves, missing = surface_crossings(*args)
        np.testing.assert_allclose(enters, [-0.10, 0.06], atol=1e-8)
        np.testing.assert_allclose(leaves, [-0.06], atol=1e-8)
        self.assertTrue(missing)

    def test_depth_luminance_and_endpoints(self):
        palette = depth_colormap()
        rgb = palette(np.arange(palette.N))[:, :3]
        linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
        luminance = linear @ [0.2126, 0.7152, 0.0722]
        self.assertLess(np.ptp(luminance), 0.01)
        # Depth must stay legible on white with distinguishable blue and red ends.
        self.assertLess(luminance.max(), 0.3)
        self.assertGreater(rgb[0, 2] - rgb[0, 0], 0.3)
        self.assertGreater(rgb[-1, 0] - rgb[-1, 2], 0.3)
