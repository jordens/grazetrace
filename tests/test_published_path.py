"""Sky geometry along Occult's published 2024 Spica southern limit."""

import json
import unittest
from pathlib import Path

import erfa
import numpy as np
import spiceypy as spice
from astropy import units as u
from astropy.coordinates import EarthLocation
from astropy.time import Time
from astropy.utils import iers

from grazetrace.corridor import ground_point, mean_limit, transect_geometry
from grazetrace.fetch import KERNELS, default_data_directory
from grazetrace.geometry import (
    location,
    observing_circumstances,
    propagated_star,
    shadow_track,
    target_pointing,
    unit,
)
from grazetrace.shadow import axis_angle, depth_meridians

DATA = default_data_directory()


@unittest.skipUnless(
    all((DATA / k).is_file() for k in KERNELS), "requires SPICE kernels"
)
class SpicaPath(unittest.TestCase):
    def test_transect_transports_a_lunar_meridian(self):
        event = json.loads(Path("events/berlin.json").read_text())
        epoch = Time(event["epoch"])
        star = propagated_star(event["star"], epoch)
        seconds = np.arange(-120, 121, 2)
        offset_m = -2000
        with (
            iers.conf.set_temp("auto_download", False),
            spice.KernelPool([str(DATA / k) for k in KERNELS]),
        ):
            site, centre, axis = mean_limit(location(event["reference"]), epoch, star)
            times, reference, scale, delay = transect_geometry(
                site, axis, centre, seconds, star, 1
            )
            displaced = shadow_track(
                ground_point(site, axis, offset_m), times + offset_m * delay * u.s, star
            )
            angle_change = axis_angle(*depth_meridians(*displaced)) - axis_angle(
                *depth_meridians(*reference)
            )
        radius_km = np.linalg.norm(reference[0], axis=1)
        np.testing.assert_allclose(angle_change * radius_km * 1000, 0, atol=2)
        radius_change_m = 1000 * (np.linalg.norm(displaced[0], axis=1) - radius_km)
        np.testing.assert_allclose(radius_change_m, offset_m * scale, atol=2)

    def test_published_solar_cusps(self):
        star = json.loads(Path("benchmarks/spica-2024.json").read_text())["star"]
        rows = [
            ("10:53:49", -107, 33 + 25 / 60 + 32.5 / 3600, 13.08, "S"),
            ("11:17:09", -89.5, 65 + 42 / 60 + 26.4 / 3600, -12.35, "N"),
        ]
        with (
            iers.conf.set_temp("auto_download", False),
            spice.KernelPool([str(DATA / k) for k in KERNELS]),
        ):
            for clock, lon, lat, angle, cusp in rows:
                instant = Time("2024-11-27T" + clock)
                site = location({"latitude": lat, "longitude": lon, "height": 0})
                info = observing_circumstances(
                    site, instant, propagated_star(star, instant), star
                )
                self.assertEqual(info["solar_cusp_angle"]["cusp"], cusp)
                self.assertAlmostEqual(
                    info["solar_cusp_angle"]["degrees"], angle, delta=0.05
                )

    def test_solar_chord_against_finite_distance_deflection(self):
        event = json.loads(Path("events/berlin.json").read_text())
        times = Time([event["epoch"]])
        site = location(event["reference"])
        star = propagated_star(event["star"], times[0])
        et = (times.tdb - Time("J2000", scale="tdb")).to_value(u.s)
        with (
            iers.conf.set_temp("auto_download", False),
            spice.KernelPool([str(DATA / k) for k in KERNELS]),
        ):
            projected, ray, passage = shadow_track(site, times, star)
            info = observing_circumstances(site, times[0], star, event["star"])
            earth, _ = spice.spkpos("EARTH", et, "J2000", "NONE", "SSB")
            sun, _ = spice.spkpos("SUN", et, "J2000", "NONE", "SSB")
            moon, _ = spice.spkpos("MOON", passage, "J2000", "NONE", "SSB")
            moon_now, _ = spice.spkpos("MOON", et, "J2000", "NONE", "SSB")
            observer = earth + site.get_gcrs_posvel(times)[0].xyz.to_value(u.km).T
        p = unit(star - observer)
        from_sun = observer - sun
        e = unit(from_sun)
        au = np.linalg.norm(from_sun, axis=1) / u.au.to(u.km)
        length = np.sum((moon - observer) * p, axis=1)
        # A fictitious source on the chord at lunar range and the distant
        # star share the short leg. Subtract their local angular deflections.
        q = unit(from_sun + length[:, None] * p)
        expected = unit(p + (erfa.ldsun(p, e, au) - erfa.ld(1.0, p, q, e, au, 1e-6)))
        self.assertLess(float(np.linalg.norm(expected - ray) * length.item()), 2e-6)

        # Reconstruct the uncorrected catalogue intercept in the adopted plane
        # directly from the ephemeris and compare to the summed field-sheet terms.
        n = unit(projected[0])
        axes = np.array([n, np.cross(ray[0], n)])
        shifts = info["ray_shifts_m"]
        ra, dec = np.radians([event["star"]["ra_deg"], event["star"]["dec_deg"]])
        catalogue = np.array(
            [np.cos(ra) * np.cos(dec), np.sin(ra) * np.cos(dec), np.sin(dec)]
        )
        separation = (observer - moon)[0]
        straight = separation - catalogue * (separation @ ray[0]) / (catalogue @ ray[0])
        np.testing.assert_allclose(
            sum(
                np.array(shifts[k])
                for k in ("space_motion", "parallax", "solar_bending", "atmosphere")
            ),
            1000 * (axes @ (projected[0] - straight)),
            atol=1e-3,
        )
        np.testing.assert_allclose(
            shifts["lunar_centre"], 1000 * (axes @ (moon_now - moon)[0]), atol=1e-3
        )
        self.assertLess(np.dot(shifts["solar_bending"], axes @ (sun - observer)[0]), 0)

    def test_published_limit(self):
        event = json.loads(Path("benchmarks/spica-2024.json").read_text())
        path = np.genfromtxt(
            "benchmarks/spica-occult-path.csv",
            delimiter=",",
            names=True,
            dtype=None,
            encoding="utf-8",
        )
        sites = EarthLocation.from_geodetic(
            path["longitude_deg"] * u.deg,
            path["latitude_deg"] * u.deg,
            path["ellipsoidal_height_m"] * u.m,
        )
        times = Time(path["utc"])
        star = propagated_star(event["star"], Time(event["epoch"]))
        with (
            iers.conf.set_temp("auto_download", False),
            spice.KernelPool([str(DATA / k) for k in KERNELS]),
        ):
            radii = []
            for seconds in (-5, 0, 5):
                projected, _, _ = shadow_track(sites, times + seconds * u.s, star)
                radii.append(np.linalg.norm(projected, axis=1))
            pointing = target_pointing(sites, times, star)
        before, centre, after = radii
        minimum_seconds = 2.5 * (before - after) / (before - 2 * centre + after)
        # Whole-second UT, whole-degree centre pointing and a refracted sea-level limit.
        np.testing.assert_allclose(minimum_seconds, 0, atol=1.5)
        np.testing.assert_allclose(
            pointing.alt.deg, path["moon_alt_deg"], rtol=0, atol=0.6
        )
        np.testing.assert_allclose(
            pointing.az.deg, path["moon_az_deg"], rtol=0, atol=0.6
        )
        np.testing.assert_allclose(centre, 1737.4, rtol=0, atol=0.65)
