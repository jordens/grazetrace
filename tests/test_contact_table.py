import unittest
from xml.etree import ElementTree

from grazetrace.contact_table import contact_table


class ContactTable(unittest.TestCase):
    def test_contact_times_and_following_duration_round_independently(self):
        site = {"name": "A", "dark": [[1.00049, 2.00051]]}
        table = ElementTree.fromstring(contact_table([site], active_station="A"))
        times = [button.text for button in table.findall(".//tbody//button")]
        self.assertEqual(times, ["1.000", "2.001"])
        self.assertEqual(table.findtext(".//td[@class='interval']"), "1.000")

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

    def test_only_complete_intervals_below_the_fresnel_length_are_flagged(self):
        site = {
            "name": "A",
            "dark": [[1, 2], [4, 5], [6, 8]],
            "clipped": [False, True],
            "penetration_m": [4, 10, 3],
            "clearance_m": [2, 12],
        }
        table = contact_table([site], fresnel_length_m=10)
        for value in ("+4.0 †", "-2.0 †", "+10.0", "-12.0", "≥ +3.0"):
            self.assertIn(f">{value}</td>", table)
