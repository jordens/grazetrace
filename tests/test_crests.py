import base64
import unittest
import zlib
from unittest.mock import patch

import numpy as np

from grazetrace.crests import crest_columns, crest_raster
from grazetrace.figures import report_figure
from grazetrace.geometry import unit
from grazetrace.lighting import front_surface_angles, sunlight
from grazetrace.profile import draw_sunlight


class ProjectedCrests(unittest.TestCase):
    def test_projected_terminator_on_a_sphere(self):
        class Sphere:
            outer_radius = 1000.1
            sun_step_m = 2.0

            def display_radii(self, directions):
                return np.full(directions.shape[:-1], 1000.0)

        # Observer at -y; sunlight 75° from +x towards +y. Local noon
        # ends at depth angle -15°, hence apparent height R(cos(15°)-1).
        radial = np.tile([1.0, 0, 0], (3, 1))
        ray = np.tile([0.0, 1, 0], (3, 1))
        angle = np.radians(75)
        sun = 1e8 * np.tile([np.cos(angle), np.sin(angle), 0], (3, 1))
        times = np.arange(3.0)
        with (
            patch("grazetrace.crests.depth_meridians", return_value=(radial, ray)),
            patch("grazetrace.crests.spice.spkpos", return_value=(sun, None)),
        ):
            field = crest_raster(Sphere(), times, radial, ray, times, np.zeros(3))
        face = field["face_sunlight"]
        levels = np.asarray(face["levels_m"])
        states = np.frombuffer(
            zlib.decompress(base64.b64decode(face["pixels"])), np.int8
        ).reshape(len(levels), 3)
        boundary = 1000 * (np.cos(np.radians(15)) - 1)
        self.assertTrue(np.all(states[levels < boundary - 5] == 0))
        self.assertTrue(np.all(states[(levels > boundary + 5) & (levels < 0)] == 1))
        self.assertTrue(np.all(states[levels > 0] == -2))

        # Sunlit crests use the illumination clock; the contact grid can be finer.
        axis = report_figure(3).subplots()
        fine = np.linspace(0, 2, 11)
        draw_sunlight(
            axis, {"skyline_sunlight": [0, 1, 0], "crests": field}, fine, fine
        )
        (segment,) = axis.collections[-1].get_segments()
        np.testing.assert_allclose(segment[[0, -1]], [[0.5, 0.5], [1.5, 1.5]])

    def test_foreground_hides_the_lower_part_of_a_distant_ridge(self):
        heights = np.array([0, 5, 1, 9, 0.0])
        angles = np.arange(5.0)
        levels = np.array([4.0, 7.0, 10.0])
        beta, missing = front_surface_angles(heights, angles, heights + 1, levels)
        np.testing.assert_allclose(beta, [0.8, 2.75, np.nan])
        self.assertFalse(missing.any())
        heights[1] = np.nan
        beta, missing = front_surface_angles(heights, angles, np.full(5, 6.0), levels)
        np.testing.assert_array_equal(missing, [True, False, False])
        np.testing.assert_allclose(beta, [np.nan, 2.75, np.nan])

    def test_ridge_casts_shadow_above_local_level(self):
        class Ridge:
            outer_radius = 1031
            sun_step_m = 2

            def display_radii(self, direction):
                ridge = np.maximum(0, 1 - abs(direction[..., 1] - 0.1) / 0.04)
                return np.where(direction[..., 2] > 0.05, np.nan, 1000 + 30 * ridge)

        # All three Suns have the same positive elevation. Only the first ray
        # crosses the ridge; the third runs out of surveyed terrain.
        directions = unit(np.array([[0.05, 1, 0], [0.05, -1, 0], [0.05, 0, 1]]))
        origins = np.tile([1000.0, 0, 0], (3, 1))
        np.testing.assert_array_equal(
            sunlight(Ridge(), origins, directions), [0, 1, -1]
        )

    def test_prominence_uses_the_saddle_and_stops_at_missing_terrain(self):
        # Two high summits flank a shallow ripple at height 9.
        height = np.array([[0, 10, 8, 9, 6, 12, 0], [0, 10, 8, np.nan, 6, 12, 0]])
        columns = crest_columns(
            height, [1000, 1000], np.arange(-3, 4) / 100, 0, 14, 14, prominence=3
        )
        self.assertEqual(np.flatnonzero(np.isfinite(columns[:, 0])).tolist(), [10, 12])
        self.assertEqual(np.flatnonzero(np.isfinite(columns[:, 1])).tolist(), [12])

    def test_hidden_ridges_and_coincident_heights(self):
        profile = [0, 7, 0, 4, 0, 0, 4, 0, 8, 0, 0]
        tan_beta = np.arange(-5, 6) / 100
        columns = crest_columns(
            np.array([profile, profile], dtype=float), [1000, 1000], tan_beta, 0, 10, 10
        )
        expected = np.full(10, np.nan)
        expected[[4, 7, 8]] = [1.004 * -0.02, 1.007 * -0.04, 1.008 * 0.03]
        np.testing.assert_allclose(columns[:, 0], expected)

    def test_plateau_shoulder_and_missing_terrain(self):
        height = np.array([[0, 3, 3, 3, 1], [4, 3, 3, 3, 1], [0, 3, np.nan, 3, 1]])
        columns = crest_columns(height, [1000] * 3, np.arange(-2, 3) / 100, 0, 5, 5)
        np.testing.assert_allclose(columns[3], [-0.01003, np.nan, np.nan])

    def test_sphere_has_one_projected_crest(self):
        angle = np.linspace(-0.02, 0.02, 201)
        height = 1737400 * np.cos(angle) - 1737400
        columns = crest_columns(height[None, :], [1737400], np.tan(angle), -399, 1, 400)
        self.assertEqual(columns[-1, 0], 0)
        self.assertEqual(np.isfinite(columns).sum(), 1)
