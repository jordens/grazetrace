"""Fixed-site replays of published lunar graze recordings using native LOLA."""

import csv
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import spiceypy as spice
from astropy import units as u
from astropy.time import Time
from astropy.utils import iers

from grazetrace.batch import main as issue
from grazetrace.comparison import comparison_axes, comparison_figure
from grazetrace.fetch import KERNELS, default_data_directory
from grazetrace.geometry import (
    atmospheric_offset,
    location,
    propagated_star,
    shadow_track,
)
from grazetrace.observations import observed_profiles
from grazetrace.preparation import scan_terrain, window_meridians
from grazetrace.reduction import main as reduce_cli
from grazetrace.reduction import match_contacts, reduce_contacts
from grazetrace.shadow import clearance, dark_intervals
from grazetrace.station_prediction import station_contacts
from grazetrace.terrain import load_terrain

DATA = default_data_directory()


class ContactMatching(unittest.TestCase):
    def test_reduction_clock_floors_before_midnight(self):
        profile = {
            "epoch": "2026-03-26T23:59:59.9998",
            "seconds": [0.0, 0.1],
            "angle_deg": [1, 2],
            "ray_m": [0, 1],
            "records": [{"indices": [0], "observer": "A"}],
        }
        clock, _, label, _ = comparison_axes([profile])
        self.assertIn("23:59:00 UTC", label)
        self.assertAlmostEqual(clock[0][0], 59.9998, places=6)

    def test_missing_contact_does_not_shift_the_remaining_pairings(self):
        self.assertEqual(
            match_contacts([0, 0.7, 3.1], ["D", "D", "R"], [0.6, 3], ["D", "R"], 1),
            {1: 0, 2: 1},
        )

    def test_dense_flash_preserves_order_when_closest_contact_is_needed_later(self):
        # A greedy nearest-D assignment would consume the final disappearance first.
        self.assertEqual(
            match_contacts(
                [0.0625, 0.078125, 0.09375], "DRD", [0, 0.03125, 0.09375], "DRD", 0.0625
            ),
            {0: 0, 1: 1, 2: 2},
        )


def recorded_terrain(event, sites, epoch, half):
    centre = Time(epoch)
    star = propagated_star(event["star"], centre)
    windows = [
        (location(site), centre - half * u.s, centre + half * u.s) for site in sites
    ]
    name = scan_terrain(DATA, *window_meridians(windows, star), offline=True)
    if name is None:
        raise unittest.SkipTest(
            "Prepare the event's polar terrain with grazetrace.fetch --event."
        )
    return load_terrain(DATA / name)


has_kernels = unittest.skipUnless(
    all((DATA / k).is_file() for k in KERNELS), "requires reference kernels"
)


@has_kernels
class SouthLeigh(unittest.TestCase):
    def test_recorded_contacts(self):
        with (
            iers.conf.set_temp("auto_download", False),
            spice.KernelPool([str(DATA / k) for k in KERNELS]),
        ):
            for year in (2017, 2020):
                with self.subTest(year=year):
                    source = Path(f"benchmarks/south-leigh-{year}")
                    event = json.loads(source.with_suffix(".json").read_text())
                    with source.with_suffix(".csv").open() as stream:
                        rows = [r for r in csv.DictReader(stream) if r["observed_utc"]]
                    epoch = Time(event["epoch"])
                    utc = [epoch.isot[:10] + "T" + r["observed_utc"] for r in rows]
                    observed = (Time(utc) - epoch).sec
                    site = event["stations"][0]
                    terrain = recorded_terrain(event, [site], epoch, 130)
                    coords = tuple(site[k] for k in ("longitude", "latitude", "height"))
                    star = tuple(propagated_star(event["star"], epoch))
                    _, dark, _ = station_contacts(
                        terrain, coords, star, event["epoch"], 130, 1040, 5
                    )
                    # The 2017 recording ends its timed sequence with a disappearance.
                    # Compare the identified sequence, preserving any interior extras.
                    predicted = np.ravel(dark)
                    window = (predicted >= observed[0] - 1) & (
                        predicted <= observed[-1] + 1
                    )
                    phases = np.tile(["D", "R"], len(dark))
                    np.testing.assert_array_equal(
                        phases[window], [r["contact"] for r in rows]
                    )
                    np.testing.assert_allclose(
                        predicted[window], observed, rtol=0, atol=0.25
                    )


@has_kernels
class PaintRock(unittest.TestCase):
    def test_issue_reopen_and_reduce_one_aperture(self):
        event = json.loads(Path("benchmarks/paint-rock-2024.json").read_text())
        site = event["stations"][0]
        event["stations"] = [site]
        with (
            iers.conf.set_temp("auto_download", False),
            spice.KernelPool([str(DATA / k) for k in KERNELS]),
        ):
            terrain = recorded_terrain(event, [site], event["epoch"], 150)
            event["terrain"] = next(iter(terrain.checksums))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, saved = root / "event.json", root / "issued.json"
            source.write_text(json.dumps(event))
            with patch.object(
                sys,
                "argv",
                [
                    "predict",
                    str(source),
                    str(saved),
                    "--data",
                    str(DATA),
                    "--project-only",
                    "--station-step",
                    "0.025",
                ],
            ):
                issue()
            project = json.loads(saved.read_text())
            prediction = project["prediction"]
            station = prediction["stations"][site["name"]]
            start, end = station["dark"][1]
            epoch = Time(prediction["epoch"])
            epoch.precision = 6
            observed = root / "recording.csv"
            with observed.open("w", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(
                    [
                        "station",
                        "observed_utc",
                        "reported_kind",
                        "adopted_kind",
                        "time_accuracy_s",
                    ]
                )
                for t, raw, adopted in [
                    (start, "D", "D"),
                    ((start + end) / 2, "R", "R"),
                    (end, "D", "R"),
                ]:
                    writer.writerow(
                        [site["name"], (epoch + t * u.s).isot + "Z", raw, adopted, 0.1]
                    )
            reduce_cli(
                [
                    str(saved),
                    str(observed),
                    "--data",
                    str(DATA),
                    "--output",
                    str(root / "result.1"),
                    "--gate",
                    "0.75",
                ]
            )
            with (root / "result.1.csv").open() as stream:
                first, unmatched, last = csv.DictReader(stream)
            self.assertIn(
                "Pairing gate ±0.75 s",
                (root / "result.1.svg").read_text(encoding="utf-8"),
            )
            self.assertEqual(unmatched["pairing_gate"], "0.75")
            self.assertEqual((last["reported_kind"], last["adopted_kind"]), ("D", "R"))
            self.assertEqual(unmatched["calculated_utc"], "")
            self.assertTrue(np.isfinite(float(unmatched["ray_minus_skyline_m"])))
            for row in (first, last):
                self.assertLess(abs(float(row["observed_minus_calculated_s"])), 1e-6)
                self.assertLess(abs(float(row["ray_minus_skyline_m"])), 1)
            # A failed second replacement restores the previous CSV.
            (root / "failed.csv").write_text("previous reduction")
            (root / "failed.svg").mkdir()
            with self.assertRaises(OSError):
                reduce_cli(
                    [
                        str(saved),
                        str(observed),
                        "--data",
                        str(DATA),
                        "--output",
                        str(root / "failed"),
                    ]
                )
            self.assertEqual((root / "failed.csv").read_text(), "previous reduction")
            project["stations"][0]["height"] += 100
            with self.assertRaisesRegex(ValueError, "inputs differ"):
                reduce_contacts(project, [first], DATA, 1)
            del prediction["provenance"]["replay_sha256"]
            with self.assertRaisesRegex(ValueError, "predates replay"):
                reduce_contacts(project, [first], DATA, 1)
            for model in ("solar-monopole-midpoint", "unknown", None):
                prediction["ray_model"] = model
                with self.assertRaisesRegex(ValueError, "issued ray model"):
                    reduce_contacts(project, [], DATA, 1)

    def test_contacts_at_both_instruments(self):
        event = json.loads(Path("benchmarks/paint-rock-2024.json").read_text())
        epoch = event["epoch"]
        star = tuple(propagated_star(event["star"], Time(epoch)))
        with (
            iers.conf.set_temp("auto_download", False),
            spice.KernelPool([str(DATA / k) for k in KERNELS]),
        ):
            terrain = recorded_terrain(event, event["observations"], epoch, 115)
            for site in event["observations"]:
                coords = tuple(site[k] for k in ("longitude", "latitude", "height"))
                observed = site["records"][0]["dark"]
                with self.subTest(coords=coords):
                    _, intervals, _ = station_contacts(
                        terrain, coords, star, epoch, 115, 920, 5
                    )
                    np.testing.assert_allclose(intervals, observed, rtol=0, atol=0.5)
                    # Feeding the model's own contact times through the observation
                    # reduction should put the measured points back on the edge.
                    replay = dict(
                        site,
                        records=[
                            {
                                "observer": "model",
                                "dark": intervals,
                                "time_accuracy_s": 0.1,
                            }
                        ],
                    )
                    (profile,) = observed_profiles(
                        [replay], np.asarray(star), terrain, 20
                    )
                    (report,) = profile["records"]
                    residual = (
                        np.array(profile["ray_m"])[report["indices"]]
                        - np.array(profile["edge_m"])[report["indices"]]
                    )
                    np.testing.assert_allclose(residual, 0, atol=1)
                    lo, hi = np.array(report["clearance_range_m"]).T
                    self.assertTrue(np.all((lo <= residual) & (residual <= hi)))
                    _, (base,), _, _ = comparison_axes([profile])
                    np.testing.assert_allclose(base, profile["ray_m"])
                    self.assertEqual(len(comparison_figure([profile]).axes), 2)


@has_kernels
class Tunstall(unittest.TestCase):
    def test_video_contact_sequence(self):
        event = json.loads(Path("benchmarks/tunstall-2019.json").read_text())
        site = event["stations"][0]
        coords = tuple(site[k] for k in ("longitude", "latitude", "height"))
        star = tuple(propagated_star(event["star"], Time(event["epoch"])))
        with (
            iers.conf.set_temp("auto_download", False),
            spice.KernelPool([str(DATA / k) for k in KERNELS]),
        ):
            window_centre = "2019-03-26T03:30:27.5"
            terrain = recorded_terrain(event, [site], window_centre, 92.5)
            distance, dark, _ = station_contacts(
                terrain, coords, star, window_centre, 92.5, 740, 5
            )
            seconds = np.linspace(-92.5, 92.5, len(distance))
            times = Time(window_centre) + seconds * u.s
            instrument = location(site)
            p, ray, passage = shadow_track(instrument, times, np.asarray(star))
            position, _ = instrument.get_gcrs_posvel(times)
            air = atmospheric_offset(instrument, times, position, ray)
            vacuum = dark_intervals(seconds, clearance(terrain, p - air, ray, passage))
        # Whole-second contacts on Appleton's video, relative to 03:30 UTC.
        video = next(
            r
            for r in event["observations"][0]["records"]
            if r["observer"] == "James Appleton"
        )
        offset = (
            Time(window_centre) - Time(event["observations"][0]["epoch"])
        ).to_value("s")
        np.testing.assert_allclose(
            np.asarray(vacuum) + offset, video["dark"], rtol=0, atol=2
        )
        # Standard air produces a shallow extra D/R near the first observed R.
        # Keep this discrepancy explicit; see benchmarks/tunstall.md.
        first, dip, last = dark
        np.testing.assert_allclose(
            np.asarray([first, last]) + offset, video["dark"], rtol=0, atol=2
        )
        self.assertLess(dip[0] - first[1], 0.6)
        self.assertLess(dip[1] - dip[0], 0.1)
        inside = (seconds >= dip[0]) & (seconds <= dip[1])
        self.assertLess(-distance[inside].min(), 1)


if __name__ == "__main__":
    # An explicitly requested observation replay requires its reference data.
    result = unittest.main(exit=False).result
    if result.skipped:
        raise SystemExit("Required replay skipped: " + result.skipped[0][1])
    raise SystemExit(0 if result.wasSuccessful() else 1)
