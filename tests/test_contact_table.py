import unittest
from xml.etree import ElementTree

from grazetrace.contact_table import contact_table, timing_with_uncertainty


class ContactTable(unittest.TestCase):
    def test_small_catalogue_uncertainty_is_visible_in_seconds(self):
        self.assertEqual(timing_with_uncertainty(1, 0.0004), "1.0000(4)")
        self.assertEqual(timing_with_uncertainty(12.334, 0.005), "12.334(5)")

    def test_duration_preserves_common_stellar_shift_and_contact_turn(self):
        site = {
            "name": "A",
            "dark": [[1, 2]],
            "penetration_m": [8.7],
            "contact_angle_deg": [[12.102, 12.065]],
            "penetration_angle_deg": [12.086],
            "limb_response_s_per_m": [[-0.01, 0.04]],
            "stellar_contact_modes_s": [[[0.001], [0.001]]],
            "terrain_contact_errors": [[{"shift_s": 0.0004}, {"shift_s": "turn"}]],
        }
        table = contact_table([site])
        rows = ElementTree.fromstring(table).findall(".//tbody/tr")
        self.assertEqual(
            [[td.text for td in row.findall("td")] for row in rows],
            [
                ["D", "1.0000(10)", "12.102", "1.000(0) *", "+8.7", "12.086"],
                ["R", "2.0000(10)", "12.065", None, None, None],
            ],
        )

    def test_bright_gap_belongs_to_reappearance_and_window_edges_are_not_contacts(self):
        site = {
            "name": "A",
            "dark": [[0, 3], [8, 12]],
            "clipped": [True, True],
            "penetration_m": [4, 6],
            "clearance_m": [2.5],
        }
        table = contact_table([site], active_station="A")
        rows = ElementTree.fromstring(table).findall(".//tbody/tr")
        self.assertEqual(
            [
                ["".join(td.itertext()).strip() for td in row.findall("td")]
                for row in rows
            ],
            [["R", "3.00", "5.00", "-2.5"], ["D", "8.00", "≥ 4.00", "≥ +6.0"]],
        )
        # Map highlights use indices in the original sequence, including window edges.
        self.assertEqual(
            [row.find(".//button").get("data-contact") for row in rows], ["1", "2"]
        )
        self.assertIn(
            "dark at window start · duration ≥ 3.00 s · penetration ≥ 4.0 m", table
        )

    def test_entirely_dark_window_has_bounds_without_contacts(self):
        site = {"name": "A", "dark": [[-5, 6]], "clipped": [True, True]}
        table = contact_table([site])
        self.assertIn("Dark throughout this window · duration ≥ 11.00 s", table)
        self.assertNotIn("<td>D</td>", table)
        self.assertNotIn("<td>R</td>", table)

    def test_fresnel_units_and_complete_shallow_intervals(self):
        site = {
            "name": "A",
            "dark": [[1, 2], [4, 5], [6, 8]],
            "clipped": [False, True],
            "fresnel_s": [[0.0376, None], [None, None], [None, None]],
            "penetration_m": [4, 10, 3],
            "clearance_m": [2, 12],
        }
        table = contact_table([site], fresnel_length_m=10)
        self.assertNotIn("<th>Fresnel timescale (s)</th>", table)
        for value in ("+4.0 †", "-2.0 †", "+10.0", "-12.0", "≥ +3.0"):
            self.assertIn(f">{value}</td>", table)
