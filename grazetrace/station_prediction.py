"""Topocentric station timelines and contact-scale terrain and diffraction diagnostics."""

from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from typing import NamedTuple

import numpy as np
from astropy import units as u
from astropy.coordinates import EarthLocation
from astropy.time import Time
from rasterio.errors import RasterioIOError

from .astrometry import contact_modes
from .corridor import closest_approach, ground_point
from .geometry import (
    REFERENCE_KM,
    fresnel_length,
    location,
    shadow_track,
    visible_pointing,
)
from .ground import elevation_accuracy
from .shadow import (
    clearance,
    contact_radial_rates,
    dark_intervals,
    depth_meridians,
    interval_extrema,
    terrain_timing_scale,
)
from .terrain import LolaTerrain, OutsideLunarWindow


class StationTimeline(NamedTuple):
    clearance_m: np.ndarray
    dark: list
    sampling_sensitive: bool
    depth_m: np.ndarray
    seconds: np.ndarray
    sampling_comparison: dict

    def visibility(self, shift):
        """Dark intervals and window boundaries on the campaign time axis."""
        return {
            "window": [self.seconds[0] + shift, self.seconds[-1] + shift],
            "sampling_sensitive": self.sampling_sensitive,
            "sampling_comparison": self.sampling_comparison,
            "dark": [[a + shift, b + shift] for a, b in self.dark],
            "clipped": [bool(self.clearance_m[0] < 0), bool(self.clearance_m[-1] < 0)],
        }


@dataclass(frozen=True)
class ContactScan:
    """Physical model and time sampling shared by the reference cut and station rays."""

    terrain: LolaTerrain
    star: np.ndarray
    half_window: float
    intervals: int
    subdivisions: int
    pressure_scale: float

    @classmethod
    def from_sampling(cls, terrain, star, sampling, pressure_scale):
        half = sampling["half_window"]
        step = sampling["step"]
        intervals = int(np.ceil(2 * half / step))
        subdivisions = max(1, int(np.ceil(step / sampling["station_step"])))
        return cls(terrain, star, half, intervals, subdivisions, pressure_scale)

    def timeline(self, coords, epoch):
        return station_solution(
            self.terrain,
            coords,
            tuple(self.star),
            epoch,
            self.half_window,
            self.intervals,
            self.subdivisions,
            pressure_scale=self.pressure_scale,
        )

    def at_station(self, station, event_epoch, anchor):
        coords = tuple(station[k] for k in ("longitude", "latitude", "height"))
        epoch = station_epoch(
            coords, tuple(self.star), event_epoch, pressure_scale=self.pressure_scale
        )
        centre = Time(epoch)
        centre.precision = 6
        return StationPass(
            station,
            location(station),
            centre,
            (centre - anchor).to_value(u.s),
            self.timeline(coords, epoch),
        )

    def measurements(self, passage, error_grid, modes, *, height_errors, error_warning):
        """Scientific results for this aperture, with times on the campaign clock."""
        timeline = passage.timeline
        seconds, distance, dark = timeline.seconds, timeline.clearance_m, timeline.dark
        rates = contact_radial_rates(seconds, distance, dark)
        peaks, gaps = interval_extrema(seconds, distance, dark)
        result = {
            **timeline.visibility(passage.shift),
            "radial_rate_m_s": rates,
            "penetration_m": (-distance[peaks]).tolist(),
            "penetration_time": (seconds[peaks] + passage.shift).tolist(),
            "clearance_m": distance[gaps].tolist(),
            "clearance_time": (seconds[gaps] + passage.shift).tolist(),
        }
        result["fresnel_s"] = fresnel_times(self, passage, rates)
        result["closest_ray_height_km"] = ray_height_at_passage(
            passage.site, passage.centre, self.star, self.pressure_scale
        )
        if sensitivity := site_sensitivity(self, passage):
            result["site_sensitivity"] = sensitivity
        if error_warning:
            result["terrain_error_warning"] = error_warning
        elif height_errors:
            try:
                result["terrain_contact_errors"] = terrain_contact_errors(self, passage)
            except (RasterioIOError, ValueError) as exc:
                result["terrain_error_warning"] = str(exc)
        if modes is not None:
            result["stellar_contact_modes_s"] = contact_modes(
                seconds, distance, dark, error_grid, *modes
            )
        return result


@dataclass(frozen=True)
class StationPass:
    """Station clearance samples on a local clock centred on closest approach."""

    station: dict
    site: EarthLocation
    centre: Time
    shift: float  # Local time zero in seconds on the campaign clock.
    timeline: StationTimeline

    @property
    def coords(self):
        return tuple(self.station[k] for k in ("longitude", "latitude", "height"))


@lru_cache(maxsize=128)
def station_epoch(coords, star, epoch, pressure_scale=1.0):
    site = EarthLocation.from_geodetic(*coords[:2], coords[2] * u.m)
    centre = closest_approach(
        site, Time(epoch), np.asarray(star), pressure_scale=pressure_scale
    )
    visible_pointing(site, centre, np.asarray(star))
    centre.precision = 6
    return centre.utc.isot


def closest_ray_height(coords, star, epoch, pressure_scale):
    """Signed ray height in km above the lunar sphere at this aperture's closest approach."""
    instant = Time(station_epoch(coords, star, epoch, pressure_scale=pressure_scale))
    site = EarthLocation.from_geodetic(*coords[:2], coords[2] * u.m)
    return ray_height_at_passage(site, instant, np.asarray(star), pressure_scale)


def ray_height_at_passage(site, instant, star, pressure_scale):
    projected, _, _ = shadow_track(
        site, instant.reshape(1), star, pressure_scale=pressure_scale
    )
    return float(np.linalg.norm(projected[0]) - REFERENCE_KM)


@lru_cache(maxsize=128)
def station_solution(
    terrain,
    coords,
    star,
    epoch,
    half_window,
    intervals,
    subdivisions,
    pressure_scale=1.0,
):
    """Signed clearance, dark intervals, count sensitivity, depth and sample times."""
    site = EarthLocation.from_geodetic(
        coords[0] * u.deg, coords[1] * u.deg, coords[2] * u.m
    )
    seconds = np.linspace(-half_window, half_window, intervals * subdivisions + 1)
    times = Time(epoch) + seconds * u.s
    depth = np.empty_like(seconds)
    distance = clearance(
        terrain,
        *shadow_track(site, times, np.asarray(star), pressure_scale=pressure_scale),
        depth_m=depth,
    )
    dark = dark_intervals(seconds, distance)
    coarse = np.unique(
        np.r_[np.arange(0, len(distance), max(2, subdivisions)), len(distance) - 1]
    )
    coarse_dark = dark_intervals(seconds[coarse], distance[coarse])
    sampling = {
        "coarse_step_s": float(seconds[coarse[1]] - seconds[0]),
        "coarse_intervals": len(coarse_dark),
    }
    if dark and len(dark) == len(coarse_dark):
        sampling["max_contact_shift_s"] = float(
            np.max(np.abs(np.subtract(dark, coarse_dark)))
        )
    return StationTimeline(
        distance,
        dark,
        len(dark) != len(coarse_dark),
        depth,
        seconds,
        sampling,
    )


def station_contacts(
    terrain,
    coords,
    star,
    epoch,
    half_window,
    intervals,
    subdivisions,
    pressure_scale=1.0,
):
    return station_solution(
        terrain,
        coords,
        star,
        epoch,
        half_window,
        intervals,
        subdivisions,
        pressure_scale=pressure_scale,
    )[:3]


def terrain_contact_errors(scan, passage):
    """Evaluate the error grid only at unclipped D/R epochs, including ridge changes between samples."""
    timeline = passage.timeline
    time, distance, dark = timeline.seconds, timeline.clearance_m, timeline.dark
    roots = np.asarray(dark).ravel()
    indices = np.flatnonzero((roots > time[0]) & (roots < time[-1]))
    estimates = [[None, None] for _ in dark]
    if not len(indices):
        return estimates
    track = shadow_track(
        passage.site,
        passage.centre + roots[indices] * u.s,
        scan.star,
        pressure_scale=scan.pressure_scale,
    )
    heights, projection = scan.terrain.crest_errors(*depth_meridians(*track))
    for i, h, factor in zip(indices, heights, projection, strict=True):
        if np.isfinite(h) and h >= 0:
            pair, edge = divmod(int(i), 2)
            scale = (
                terrain_timing_scale(time, distance, roots[i], h * factor, edge == 0)
                if h
                else 0.0
            )
            estimates[pair][edge] = {"height_m": float(h), "shift_s": scale}
    return estimates


def site_sensitivity(scan, passage):
    """Recalculate the same UTC window at the specified aperture displacements."""
    lon, lat, height = passage.coords
    station = passage.station
    tests = {}
    source = station.get("height_source")
    sample = station.get("mapped_surface") or {}
    accuracy = elevation_accuracy(source) if source == sample.get("source") else None
    dh = station.get("height_test_m", accuracy[0] if accuracy else None)
    if dh:
        tests["height"] = dh, [(lon, lat, height + sign * dh) for sign in (-1, 1)]
    if radius := station.get("position_test_m"):
        longitude, latitude = np.radians([lon, lat])
        east = np.array([-np.sin(longitude), np.cos(longitude), 0])
        north = np.array(
            [
                -np.cos(longitude) * np.sin(latitude),
                -np.sin(longitude) * np.sin(latitude),
                np.cos(latitude),
            ]
        )
        points = []
        for axis in (east, north):
            for sign in (-1, 1):
                point = ground_point(passage.site, axis, sign * radius)
                points.append((point.lon.deg, point.lat.deg, height))
        tests["horizontal"] = radius, points
    result = {}
    for key, (metres, coords) in tests.items():
        try:
            shifted = [
                scan.timeline(point, passage.centre.utc.isot) for point in coords
            ]
        except (OutsideLunarWindow, RasterioIOError):
            result[key] = {"metres": metres, "unavailable": True}
            continue
        result[key] = {"metres": metres, **compare_crossings(passage.timeline, shifted)}
    return result


def compare_crossings(nominal, shifted):
    """Match D/R on the same excursion between adjacent nominal clearance extrema."""
    t = nominal.seconds
    roots = np.ravel(nominal.dark)
    interior = np.flatnonzero((roots > t[0]) & (roots < t[-1]))
    separators = [t[0]]
    for i, j in pairwise(interior):
        lo, hi = np.searchsorted(t, roots[[i, j]], side="left")
        values = nominal.clearance_m[lo:hi]
        extreme = np.argmax if i % 2 else np.argmin
        separators.append(
            t[lo + extreme(values)] if len(values) else (roots[i] + roots[j]) / 2
        )
    separators.append(t[-1])
    shifts = [[None, None] for _ in nominal.dark]
    counts = []
    for trial in shifted:
        other = np.ravel(trial.dark)
        ids = np.flatnonzero((other > t[0]) & (other < t[-1]))
        counts.append(len(ids))
        for n, i in enumerate(interior):
            lo, hi = separators[n : n + 2]
            found = ids[(other[ids] > lo) & (other[ids] < hi)]
            pair, edge = divmod(int(i), 2)
            if len(found) != 1 or found[0] % 2 != edge:
                shifts[pair][edge] = "changed"
            elif shifts[pair][edge] != "changed":
                shifts[pair][edge] = max(
                    shifts[pair][edge] or 0, abs(other[found[0]] - roots[i])
                )
    return {"shift_s": shifts, "counts": counts}


def fresnel_times(scan, passage, rates):
    """Local straight-edge crossing times at 550 nm for isolated, regular contacts."""
    timeline = passage.timeline
    time, distance, dark = timeline.seconds, timeline.clearance_m, timeline.dark
    roots = np.ravel(dark)
    result = [[None, None] for _ in dark]
    indices = np.flatnonzero([v is not None for pair in rates for v in pair])
    if not len(indices):
        return result
    instants = passage.centre + roots[indices] * u.s
    p, ray, lunar_epochs = shadow_track(
        passage.site, instants, scan.star, pressure_scale=scan.pressure_scale
    )
    radial, direction = depth_meridians(p, ray, lunar_epochs)
    tangent = np.cross(direction, radial)
    receive = (instants.tdb - Time("J2000", scale="tdb")).to_value(u.s)
    length = fresnel_length(receive - lunar_epochs)
    delta = (length / (1000 * np.linalg.norm(p, axis=1)))[:, None]
    # Sample both sides of the limb on the optical length scale.
    try:
        edges = [
            scan.terrain.radii(
                np.cos(k * delta) * radial + np.sin(k * delta) * tangent, direction
            )
            for k in (-1, 0, 1)
        ]
    except OutsideLunarWindow:
        return result
    gradients = np.diff(edges, axis=0) / length
    for j, i in enumerate(indices):
        a, b = divmod(int(i), 2)
        rate = -rates[a][b]  # Rate of clearance, positive when the star emerges.
        tau = length[j] * np.hypot(1, gradients[:, j].mean()) / abs(rate)
        root = roots[i]
        left, right = root - tau, root + tau
        if left <= (roots[i - 1] if i else time[0]) or right >= (
            roots[i + 1] if i + 1 < len(roots) else time[-1]
        ):
            continue
        # Withhold the estimate at a turn, sharp corner or changing crossing speed.
        if abs(np.diff(np.arctan(gradients[:, j]))[0]) > np.radians(15):
            continue
        predicted = np.array([-tau, tau]) * rate
        actual = np.interp([left, right], time, distance)
        if np.all(abs(actual - predicted) <= 0.25 * abs(predicted)):
            result[a][b] = float(tau)
    return result
