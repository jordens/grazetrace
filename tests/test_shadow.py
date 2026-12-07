import unittest

import numpy as np

from mooncult.astrometry import contact_modes
from mooncult.shadow import (
    contact_height_response,
    dark_intervals,
    interval_extrema,
    terrain_timing_scale,
)
from mooncult.stations import station_grid
from mooncult.transect import crossing_bands, placement_limits


class StationTimeline(unittest.TestCase):
    def test_placement_boundaries_preserve_pair_identity(self):
        # A maximum and a minimum share +1. One pair replaces another there.
        self.assertEqual(
            placement_limits([-9, 1, 1, -3, 5, 1, 7]),
            [(-3, "pair boundary"), (1, "pair boundary")],
        )
        self.assertEqual(
            placement_limits([-2, 1, 4]), [(-2, "window edge"), (4, "window edge")]
        )
        self.assertEqual(placement_limits([2, 0, 0, 2]), [(0, "pair boundary")])

    def test_finite_terrain_shift_uses_both_flanks(self):
        time = np.arange(6)
        distance = np.array([3, 1, -1, -1.5, 0, 0.5])
        self.assertAlmostEqual(terrain_timing_scale(time, distance, 1.5, 1.25, True), 1)
        self.assertEqual(terrain_timing_scale(time, distance, 1.5, 2, True), "turn")
        self.assertEqual(terrain_timing_scale(time, distance, 4, 1, False), "window")

    def test_astrometry_keeps_common_time_shift_in_both_contacts(self):
        time = np.linspace(-2, 2, 401)
        grid = np.array([-2, 2])
        # Slopes of the relief are +1 and -1 m/s. One shared mode
        # shifts time by 0.1 s and cut height by 0.02 m.
        delay = np.full((2, 1), 0.1)
        height = np.full((2, 1), 0.02)
        modes = contact_modes(time, abs(time) - 1, [(-1, 1)], grid, delay, height)
        np.testing.assert_allclose(modes, [[[-0.08], [-0.12]]])
        modes = contact_modes(
            time, abs(time) - 0.02, [(-0.02, 0.02)], grid, delay, height
        )
        self.assertEqual(modes, [[None, None]])

    def test_clipped_window_and_short_flash(self):
        time = np.array([0, 1, 1.1, 1.2, 4])
        distance = np.array([-1, -1, 1, -1, -1])
        intervals = dark_intervals(time, distance)
        np.testing.assert_allclose(intervals, [[0, 1.05], [1.15, 4]])
        peaks, gaps = interval_extrema(time, distance, intervals)
        np.testing.assert_array_equal(peaks, [0, 3])
        np.testing.assert_array_equal(gaps, [2])
        responses = contact_height_response(time, distance, intervals)
        self.assertIsNone(responses[0][0])
        self.assertIsNone(responses[1][1])
        np.testing.assert_allclose([responses[0][1], responses[1][0]], [0.05, -0.05])

    def test_multi_contact_band(self):
        profile = [0, 5, 2, 4, 0]
        self.assertEqual(crossing_bands(profile), [(0, 2, 2), (2, 4, 4), (4, 5, 2)])
        offsets, _ = station_grid(profile, 2)
        np.testing.assert_allclose(offsets, [2.5, 3.5])
