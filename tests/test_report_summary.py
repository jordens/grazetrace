import unittest
from datetime import UTC, datetime

from grazetrace.report_notes import observing_summary


class StationSummary(unittest.TestCase):
    def test_selected_window_spans_midnight_independently_of_array(self):
        epoch = datetime(2026, 12, 31, 23, 59, 59, 500000, tzinfo=UTC)
        sites = [{"name": "A", "window": [-60, 60]}, {"name": "B", "window": [-1, 2]}]
        campaign = {
            "active_station": "B",
            "closest_approach": "2027-01-01T00:00:00.125Z",
        }
        note = observing_summary(campaign, sites, epoch)
        self.assertIn("Closest approach 2027-01-01 00:00:00.125 UTC", note)
        self.assertIn(
            "Station prediction window 2026-12-31 23:59:58–2027-01-01 00:00:02 UTC",
            note,
        )
        self.assertIn(
            "Array prediction window 2026-12-31 23:58:59–2027-01-01 00:01:00 UTC",
            observing_summary({}, sites, epoch),
        )
