import unittest
from xml.etree import ElementTree

from grazetrace.contact_table import contact_table


class ContactTable(unittest.TestCase):
    def test_times_and_durations_show_milliseconds_with_catalogue_modes(self):
        site = {
            "name": "A",
            "dark": [[1.00049, 2.00051]],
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
                ["D", "1.000", "12.102", "+100", "1.000 *", "+8.7", "12.086"],
                ["R", "2.001", "12.065", "-25", None, None, None],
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
            [["R", "3.000", "5.000", "-2.5"], ["D", "8.000", "≥ 4.000", "≥ +6.0"]],
        )
        # Map highlights use indices in the original sequence, including window edges.
        self.assertEqual(
            [row.find(".//button").get("data-contact") for row in rows], ["1", "2"]
        )
        self.assertIn(
            "dark at window start · duration ≥ 3.000 s · penetration ≥ 4.0 m", table
        )

    def test_entirely_dark_window_has_bounds_without_contacts(self):
        site = {"name": "A", "dark": [[-5, 6.0009]], "clipped": [True, True]}
        table = contact_table([site])
        self.assertIn("Dark throughout this window · duration ≥ 11.000 s", table)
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
