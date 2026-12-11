import json
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import spiceypy as spice
from astropy import units as u
from astropy.time import Time
from astropy.utils import iers
from matplotlib.markers import TICKUP
from scipy.integrate import quad

from grazetrace.astrometry import cut_errors
from grazetrace.campaign import editable_project, issued_project
from grazetrace.comparison import comparison_axes
from grazetrace.fetch import KERNELS, default_data_directory
from grazetrace.figures import report_figure
from grazetrace.geometry import (
    atmospheric_offset,
    bright_limb_gap,
    location,
    pressure_ratio,
    propagated_star,
    shadow_track,
    unit,
)
from grazetrace.observations import observed_profiles
from grazetrace.predict import (
    earth_orientation,
    nearest_utc_minute,
    orientation_scales,
    predict,
)
from grazetrace.profile import draw_terrain_profile, focus_contacts, profile_figure
from grazetrace.report_notes import astrometry_notes
from grazetrace.session import PlanningSession
from grazetrace.station_prediction import StationTimeline, compare_crossings
from grazetrace.station_tracks import (
    contact_edge_difference_m,
    count_guide_reference,
    draw_station_limb,
    matched_angle_clock,
)
from grazetrace.terrain import load_terrain

DATA = default_data_directory()


def timeline_panels(event):
    return {
        axis.get_label(): axis for axis in profile_figure(event, timeline=True).axes
    }


class CampaignClock(unittest.TestCase):
    def test_depth_colours_share_the_visible_skyline_and_crest_range(self):
        event = {
            "relief": [0, 0, 0, 0],
            "limb_depth_km": [150, -34, 20, 20],
            "crests": {
                "depth_unit": "km",
                "markers": [(1, -10, -34), (2, -500, 140), (3, -10, 78)],
            },
        }
        for right, limit in [(2, 40), (3, 80)]:
            axis = report_figure(3).subplots()
            axis.set(xlim=(1, right), ylim=(-0.1, 0.1))
            draw_terrain_profile(axis, event, np.arange(4), standalone=False)
            crests, skyline = axis.collections
            self.assertEqual(crests.get_clim(), (-limit, limit))
            np.testing.assert_allclose(
                skyline.get_colors()[1], crests.to_rgba(-34), atol=1 / 255
            )

    def test_observer_note_uses_adopted_iers_series_or_applied_rotation(self):
        site = location({"latitude": 52.4, "longitude": 13.5, "height": 87})
        with iers.conf.set_temp("auto_download", False):
            table = iers.earth_orientation_table.get()
            final = iers.IERS_B.open()
            for flag in ("B", "I", "P"):
                indices = np.flatnonzero(table["UT1Flag"] == flag)
                if not len(indices):
                    continue
                i = indices[len(indices) // 2]
                day = table["MJD"][i]
                epoch = Time(day.value + 0.25, format="mjd")
                measured = orientation_scales(epoch, site)
                published = (
                    final["e_UT1_UTC"][np.searchsorted(final["MJD"], day)]
                    if flag == "B"
                    else table["e_UT1_UTC_A"][i]
                )
                self.assertAlmostEqual(
                    measured["ut1_error_ms"], published.to_value(u.ms)
                )
                campaign = {"earth_orientation": earth_orientation(epoch)}
                (note,) = astrometry_notes(campaign, {}, measured)
                self.assertIn("east–west", note.text)
                self.assertIn("polar-motion uncertainties", note.text)
                del measured["ut1_error_ms"], measured["pole_errors_mas"]
                (note,) = astrometry_notes(campaign, {}, measured)
                self.assertIn("UT1−UTC", note.text)
                self.assertIn("polar-motion tilt", note.text)

    def test_displaced_crossings_can_appear_or_vanish_in_the_window(self):
        time = np.arange(7)
        clear = StationTimeline(np.ones(7), [], False, None, time, {})
        dark = clear._replace(
            dark=[[0, 1.5], [3.5, 5.5]], clearance_m=np.array([-2, -1, 1, 2, -2, -1, 1])
        )
        displaced = dark._replace(dark=[[0, 1.75]])
        self.assertEqual(
            compare_crossings(clear, [dark]), {"shift_s": [], "counts": [3]}
        )
        self.assertEqual(
            compare_crossings(dark, [displaced]),
            {"shift_s": [[None, 0.25], ["changed", "changed"]], "counts": [1]},
        )

    def test_timeline_reads_outermost_first_even_when_ground_offsets_disagree(self):
        event = {
            "epoch": "2027-01-01T00:00:00Z",
            "profile": [[-1, 0], [1, 0]],
            "stations": [
                {"name": "B", "dark": [], "offset": 1, "closest_ray_height_km": -2},
                {"name": "A", "dark": [], "offset": -1, "closest_ray_height_km": 0.1},
            ],
        }

        def top_to_bottom():
            axis = timeline_panels(event)["timeline"]
            return [
                label.get_text()
                for label in sorted(
                    axis.get_yticklabels(),
                    key=lambda label: axis.transData.transform(label.get_position())[1],
                    reverse=True,
                )
            ]

        self.assertEqual(top_to_bottom(), ["A", "B"])
        del event["stations"][0]["closest_ray_height_km"]
        self.assertEqual(top_to_bottom(), ["B", "A"])

    def test_synoptic_projection_preserves_contacts_and_frames_terrain(self):
        # A scans angles 14, 11, 10 at seconds 0, 2, 4. B reaches 11 at second 21.
        event = {
            "active_station": "A",
            "axis_angle_track": [[0, 14], [2, 11], [4, 10]],
            "relief": [0, 1000, 0],
            "sphere_height_km": [0, 0, 0],
            "stations": [
                {"name": "A", "dark": [], "clipped": [False, False]},
                {"name": "B", "dark": [[21, 22]], "clipped": [False, False]},
            ],
            "station_limb_tracks": {
                "A": [[0, 14, 0], [2, 11, 0], [4, 10, 0]],
                "B": [[20, 10, 100], [21, 11, 1], [22, 12, 2], [23, 13, 90]],
            },
        }

        def display():
            axis = report_figure(3).subplots()
            clock = matched_angle_clock(event)
            axis.set_ylim(-0.2, 1.1)
            draw_station_limb(axis, event, clock, inspect=False)
            contacts = [
                x
                for line in axis.lines
                if line.get_marker() == TICKUP
                for x in line.get_xdata()
            ]
            self.assertLess(axis.get_ylim()[1], 3)
            self.assertGreaterEqual(axis.get_ylim()[1], 2)
            return clock, contacts

        clock, contacts = display()
        self.assertIsNotNone(clock)
        np.testing.assert_allclose(contacts, [2, 4 / 3])
        self.assertAlmostEqual(contact_edge_difference_m(event), 4000 / 3)
        event.update(epoch="2026-01-01T00:00:00Z", profile=[[0, 0], [4, 0]])
        panels = timeline_panels(event)
        limb, timeline, counts = panels["limb"], panels["timeline"], panels["counts"]
        self.assertAlmostEqual(limb.bbox.xmax, counts.bbox.xmin)
        self.assertEqual(counts.get_xlim()[0], 0)
        self.assertAlmostEqual(limb.bbox.ymin, timeline.bbox.ymax)
        self.assertEqual(limb.get_xlim(), (0, 4))
        ticks = [float(tick.get_text()) for tick in limb.get_xticklabels()]
        self.assertGreaterEqual(len(ticks), 4)
        np.testing.assert_allclose(np.diff(ticks), np.diff(ticks)[0])
        # A quarter of the *angular* span (14° → 13°) takes only 2/3 s.
        xy = limb.transData.transform([(0, 0), (2 / 3, 0), (4, 0)])[:, 0]
        self.assertAlmostEqual((xy[1] - xy[0]) / (xy[2] - xy[0]), 0.25)
        self.assertGreaterEqual(timeline.get_xlim()[1], 22)
        self.assertTrue(focus_contacts(event, panels))
        low, high = limb.get_xlim()
        self.assertLess(low, 4 / 3)  # B's contact on A's angle-registered clock.
        self.assertLess(high, 4)
        self.assertGreater(timeline.get_xlim()[1], 22)  # B's actual reception UTC.
        # A reaches closest approach at 11 degrees. Shortening B's coverage
        # only moves the guide once that angle falls outside the overlap.
        event["station_limb_tracks"]["B"][0][1] = 10.5
        self.assertEqual(count_guide_reference(event), (11, 2))
        event["sphere_height_km"] = [-1, -2, -4]
        counts = timeline_panels(event)["counts"]
        (guide,) = (line for line in counts.lines if line.get_label() == "B")
        np.testing.assert_allclose(guide.get_ydata(), 1 - 2)
        event["station_limb_tracks"]["B"][0][1] = 11.5
        event["station_limb_tracks"]["B"][1][1] = 11.75
        np.testing.assert_allclose(count_guide_reference(event), (11.5, 5 / 3))
        event["station_limb_tracks"]["B"][1][1] = 11
        event["sphere_height_km"] = [0, 0, 0]
        event["station_limb_tracks"]["B"][2][1] = 15
        clock, contacts = display()
        self.assertIsNone(clock)
        np.testing.assert_equal(contacts, [11, 15])
        panels = timeline_panels(event)
        limb, synoptic = panels["limb"], panels["synoptic"]
        self.assertAlmostEqual(
            limb.bbox.height / np.ptp(limb.get_ylim()),
            synoptic.bbox.height / np.ptp(synoptic.get_ylim()),
        )
        self.assertTrue(focus_contacts(event, panels))
        self.assertLess(synoptic.get_xlim()[0], 11)
        self.assertGreater(synoptic.get_xlim()[1], 15)
        event["axis_angle_track"][-1][1] = 16
        self.assertIsNone(matched_angle_clock(event))
        self.assertIsNone(count_guide_reference(event))
        self.assertIsNone(contact_edge_difference_m(event))

    def test_round_across_midnight_and_leap_second(self):
        for utc, minute in (
            ("2026-12-30T23:59:30", "2026-12-31T00:00"),
            ("2016-12-31T23:59:30.4", "2016-12-31T23:59"),
            ("2016-12-31T23:59:60", "2017-01-01T00:00"),
        ):
            self.assertEqual(nearest_utc_minute(Time(utc)), Time(minute))


class AtmosphericPath(unittest.TestCase):
    def test_incoming_asymptote_at_low_altitude(self):
        site = location({"longitude": 0, "latitude": 0, "height": 0})
        times = Time(["2019-03-26T03:30"])
        with iers.conf.set_temp("auto_download", False):
            position, _ = site.get_gcrs_posvel(times)
            up = unit(
                position.xyz.to_value(u.m).T[0]
            )  # Geodetic normal at the equator.
            east = unit(np.cross([0, 0, 1], up))
            altitude = np.deg2rad(17)
            ray = up * np.sin(altitude) + east * np.cos(altitude)
            (offset,) = atmospheric_offset(site, times, position, ray[None, :])
            reading = {
                "hpa": 1013.25,
                "height": 840,
                "latitude": 0,
                "longitude": 0,
                "utc": "2019-03-26T03:30:00Z",
            }
            scale = pressure_ratio({"pressure_reading": reading})
            (measured,) = atmospheric_offset(site, times, position, ray[None, :], scale)
            np.testing.assert_allclose(measured, offset * np.exp(0.1))

        # First moment of ray curvature, integrated along straight-ray distance
        # in scale heights. This avoids the production height quadrature.
        radius = 6371000 / 8400

        def moment(s):
            r = np.sqrt(radius**2 + 2 * radius * s * np.sin(altitude) + s**2)
            return s * np.exp(radius - r) * radius / r

        expected = 2.3 * quad(moment, 0, np.inf)[0] * (up - ray * np.sin(altitude))
        np.testing.assert_allclose(1000 * offset, expected, atol=1e-5, rtol=0)


class BrightLimb(unittest.TestCase):
    def test_quarter_moon_and_conjunction(self):
        eye = np.array([0.0, 0.0, 384400.0])
        east = np.array([1.0, 0.0, 0.0])
        sun = 1.496e8 * east
        self.assertEqual(bright_limb_gap(eye, sun, east), 0.0)
        # At quadrature the central meridian is the terminator. The opposite
        # limb is one apparent lunar radius away, up to solar parallax.
        radius = 3600 * np.degrees(np.arcsin(1737.4 / eye[2]))
        self.assertAlmostEqual(bright_limb_gap(eye, sun, -east), radius, delta=0.1)
        self.assertIsNone(bright_limb_gap(eye, -1000 * eye, east))


@unittest.skipUnless(
    all((DATA / f).exists() for f in [*KERNELS, "ldem_16.lbl", "ldem_16.img"]),
    "integration test requires grazetrace.fetch",
)
class StationWindows(unittest.TestCase):
    def test_cut_covariance_matches_perturbed_stellar_rays(self):
        event = json.loads(Path("events/berlin.json").read_text())
        site = location(event["reference"])
        epoch = Time(event["epoch"])
        times = epoch + np.array([-1, 0, 1]) * u.s
        catalogue = dict(
            event["star"],
            astrometry_errors=[0, 0, 0.1, 0.2, 0],
            astrometry_correlations=[0, 0, 0, 0, 0, 0, 0, -0.8, 0, 0],
        )
        star = propagated_star(catalogue, epoch)
        with (
            iers.conf.set_temp("auto_download", False),
            spice.KernelPool([str(DATA / k) for k in KERNELS]),
        ):
            delay, height = cut_errors(catalogue, epoch, site, times, star)
            p, ray, _ = shadow_track(site, times, star)
            radial = unit(p[1])
            tangent = np.cross(ray[1], radial)
            velocity = 500 * (p[2] - p[0])
            trials = []
            for key, sigma in [("parallax_mas", 0.1), ("pm_ra_cosdec_mas_yr", 0.2)]:
                positions = []
                for sign in (-1, 1):
                    trial = dict(catalogue, **{key: catalogue[key] + sign * sigma})
                    pos, _, _ = shadow_track(
                        site, times[1:2], propagated_star(trial, epoch)
                    )
                    positions.append(pos[0])
                delta = 500 * (positions[1] - positions[0])
                shift = delta @ tangent / (velocity @ tangent)
                trials.append([shift, delta @ radial - shift * (velocity @ radial)])
        jacobian = np.asarray(trials).T
        expected = jacobian @ [[1, -0.8], [-0.8, 1]] @ jacobian.T
        modes = np.stack((delay[1], height[1]))
        np.testing.assert_allclose(modes @ modes.T, expected, rtol=0.001)

    def test_selecting_distant_station_preserves_contacts(self):
        event = json.loads(Path("events/berlin.json").read_text())
        sites = [
            {
                "name": "East",
                "longitude": 13.17559,
                "latitude": 52.33283,
                "height": 76.2,
                "height_source": "Copernicus GLO-90",
                "mapped_surface": {
                    "dataset": "GLO-90",
                    "source": "Copernicus GLO-90",
                    "height": 75.2,
                    "kind": "surface",
                },
                "height_test_m": 10,  # Obsolete manual override in a saved station.
            },
            {"name": "West", "longitude": 10, "latitude": 53.72036, "height": 0},
        ]
        terrain = load_terrain(DATA / "ldem_16.lbl")
        event["sampling"] = {"step": 1, "station_step": 1, "half_window": 150}
        with (
            iers.conf.set_temp("auto_download", False),
            spice.KernelPool([str(DATA / k) for k in KERNELS]),
        ):
            views = [
                predict(
                    dict(event, timeline_epoch=event["epoch"])
                    if active is sites[0]
                    else event,
                    terrain,
                    reference=active,
                    sites=sites,
                )
                for active in sites
            ]
            nearby = dict(sites[0], name="Ground", height=0, height_source="manual")
            nearby.pop("mapped_surface")
            local = predict(event, terrain, reference=nearby, sites=[sites[0], nearby])
            self.assertEqual(local["map_scan"]["height_m"], nearby["height"])
            # Compare the plotted limb ordinate at actual station UTCs away from
            # the zero crossings, where an inverted sign would be visible.
            view = views[0]
            samples = [80, 150, 210]
            times = np.asarray(view["profile"])[samples, 0]
            recording = dict(
                sites[0],
                epoch=view["epoch"],
                records=[{"observer": "East", "observed_s": times.tolist()}],
            )
            profiles = observed_profiles(
                [recording],
                propagated_star(event["star"], Time(event["epoch"])),
                terrain,
                1,
                pressure_ratio(event),
            )
            (x,), (base,), _, _ = comparison_axes(profiles)
            profile = profiles[0]
            indices = profile["records"][0]["indices"]
            origin = Time(
                (Time(view["epoch"]) + times[0] * u.s).utc.strftime("%Y-%m-%dT%H:%M:00")
            )
            np.testing.assert_allclose(
                x[indices],
                times + (Time(view["epoch"]) - origin).sec,
                atol=1e-6,
                rtol=0,
            )
            np.testing.assert_allclose(
                (np.asarray(profile["edge_m"]) - base)[indices],
                np.asarray(view["relief"])[samples],
                atol=1e-4,
                rtol=0,
            )
        # A portable project can be recomputed in batch with the same station results.
        original = issued_project(dict(views[0], inputs={"event": event}))
        batch_input = dict(
            editable_project(original),
            terrain="ldem_16.lbl",
            scouting={"ground": [], "surface": []},
        )
        with PlanningSession(DATA) as session:
            with patch(
                "grazetrace.predict.placement_profile", side_effect=AssertionError
            ):
                compact = session.predict(None, batch_input, project_only=True)
            editor = session.predict(None, batch_input, defer_terrain_map=True)
            self.assertNotIn("lunar_map_png", editor)
            self.assertEqual(editor["epoch"], views[0]["epoch"])
            self.assertEqual(
                issued_project(editor)["prediction"]["stations"],
                compact["prediction"]["stations"],
            )
            saved = issued_project(editor)
            selected = dict(saved, active_station=saved["stations"][-1]["name"])
            with patch(
                "grazetrace.station_prediction.ContactScan.measurements",
                side_effect=AssertionError,
            ):
                detail_view = session.station_view(selected)
            self.assertEqual(
                detail_view["provenance"], saved["prediction"]["provenance"]
            )
            self.assertEqual(detail_view["issued_project"], selected)
            detail = session.station_terrain_map(editable_project(editor))
            self.assertEqual(
                detail["lunar_contact_positions"], views[0]["lunar_contact_positions"]
            )
        self.assertEqual(
            compact["prediction"]["stations"], original["prediction"]["stations"]
        )
        east, west = views[0]["stations"]
        shifts = compact["prediction"]["stations"]["East"]["site_sensitivity"]["height"]
        self.assertEqual(shifts["metres"], 4)
        self.assertEqual(len(shifts["shift_s"]), len(east["dark"]))
        self.assertNotIn("site_sensitivity", west)
        self.assertNotIn("height_test_m", compact["stations"][0])
        for view in views:
            project = issued_project(dict(view, inputs={"event": event}))
            self.assertNotIn("prediction", editable_project(project))
            for site in sites:
                issued = project["prediction"]["stations"][site["name"]]
                self.assertEqual(len(issued["dark"]), len(issued["penetration_m"]))
                self.assertEqual(len(issued["dark"]), len(issued["fresnel_s"]))
                if issued["dark"]:
                    self.assertEqual(
                        len(issued["dark"]), len(issued["radial_rate_m_s"])
                    )
            self.assertNotIn("lunar_map_png", project["prediction"])
        panels = [timeline_panels(view) for view in views]
        reference_limits = []
        for view, axes in zip(views, panels, strict=True):
            low, high = axes["limb"].get_ylim()
            edge = np.asarray(view["relief"]) / 1000
            self.assertLess(low, edge.min())
            self.assertGreater(high, edge.max())
            sphere = view["sphere_height_km"]
            reference_limits.append(np.array([low, high]) - sphere[len(sphere) // 2])
        np.testing.assert_allclose(*reference_limits, atol=1e-6)
        np.testing.assert_allclose(
            panels[0]["counts"].get_xlim(), panels[1]["counts"].get_xlim()
        )
        self.assertEqual(views[1]["epoch"], "2026-12-30T02:19:00.000000Z")
        rebase = (Time(views[1]["epoch"]) - Time(views[0]["epoch"])).sec
        for view in views:
            c = view["circumstances"]
            seconds, angle = np.asarray(view["axis_angle_track"]).T
            self.assertTrue(np.all(np.diff(seconds) > 0))
            self.assertTrue(np.all(np.diff(angle) < 0) or np.all(np.diff(angle) > 0))
            for site in view["stations"]:
                samples, angles, _ = np.asarray(
                    view["station_limb_tracks"][site["name"]]
                ).T
                contacts = np.ravel(site["dark"])
                np.testing.assert_array_equal(
                    samples[np.searchsorted(samples, contacts)], contacts
                )
                self.assertLess(abs(angles.mean() - angle.mean()), 180)
            self.assertTrue(0.49 < view["height_arcsec_per_km"] < 0.59)
            self.assertEqual(view["profile_reference_distance_km"], 384400)
            # Riedel's independently published phase and dark southern graze.
            self.assertEqual(round(100 * c["disc_illuminated_fraction"]), 57)
            low, high = c["skyline_sun_range_deg"]
            self.assertLess(low, high)
            self.assertLess(high, 0)
        self.assertGreater(east["window"][0] - west["window"][0], 150)
        self.assertEqual(views[0]["lunar_origin_deg"], views[1]["lunar_origin_deg"])
        self.assertEqual(views[0]["star_radec_deg"], views[1]["star_radec_deg"])
        self.assertEqual(views[0]["star_altaz_deg"], views[1]["star_altaz_deg"])
        self.assertEqual(
            views[0]["reference_closest_approach"],
            views[1]["reference_closest_approach"],
        )
        self.assertEqual(
            views[0]["offset_reference"]["azimuth_deg"],
            views[1]["offset_reference"]["azimuth_deg"],
        )
        for i, view in enumerate(views):
            self.assertAlmostEqual(
                view["offset_reference"]["local_zero_m"], view["stations"][i]["offset"]
            )
        self.assertGreater(len(east["dark"]), 1)
        self.assertGreater(len(west["dark"]), 1)
        for a, b in zip(views[0]["stations"], views[1]["stations"], strict=True):
            self.assertEqual(a["offset"], b["offset"])
            np.testing.assert_allclose(
                a["dark"], np.asarray(b["dark"]) + rebase, atol=1e-8, rtol=0
            )
            np.testing.assert_allclose(
                a["window"], np.asarray(b["window"]) + rebase, atol=1e-8, rtol=0
            )
