"""Topocentric station timelines and contact-scale terrain and diffraction diagnostics."""

from dataclasses import dataclass
from functools import lru_cache
from typing import NamedTuple

import numpy as np
from astropy import units as u
from astropy.coordinates import EarthLocation
from astropy.time import Time
from rasterio.errors import RasterioIOError

from .corridor import closest_approach
from .geometry import fresnel_length, shadow_track, visible_pointing
from .shadow import (
    clearance,
    contact_height_response,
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

    def diagnostics(
        self, site, epoch, timeline, shift, *, fresnel, height_errors, error_warning
    ):
        """Contact slopes and uncertainties, plus indices of the bright-interval extrema."""
        seconds, distance, dark = timeline.seconds, timeline.clearance_m, timeline.dark
        responses = contact_height_response(seconds, distance, dark)
        peaks, gaps = interval_extrema(seconds, distance, dark)
        result = {
            "limb_response_s_per_m": responses,
            "penetration_m": (-distance[peaks]).tolist(),
            "penetration_time": (seconds[peaks] + shift).tolist(),
            "clearance_m": distance[gaps].tolist(),
            "clearance_time": (seconds[gaps] + shift).tolist(),
        }
        if fresnel:
            result["fresnel_s"] = fresnel_times(
                self.terrain,
                site,
                epoch,
                self.star,
                seconds,
                distance,
                dark,
                responses,
                pressure_scale=self.pressure_scale,
            )
        if error_warning:
            result["terrain_error_warning"] = error_warning
        elif height_errors:
            try:
                result["terrain_contact_errors"] = terrain_contact_errors(
                    self.terrain,
                    site,
                    epoch,
                    self.star,
                    seconds,
                    distance,
                    dark,
                    pressure_scale=self.pressure_scale,
                )
            except (RasterioIOError, ValueError) as exc:
                result["terrain_error_warning"] = str(exc)
        return result, gaps


@lru_cache(maxsize=128)
def station_epoch(coords, star, epoch, pressure_scale=1.0):
    site = EarthLocation.from_geodetic(*coords[:2], coords[2] * u.m)
    centre = closest_approach(
        site, Time(epoch), np.asarray(star), pressure_scale=pressure_scale
    )
    visible_pointing(site, centre, np.asarray(star))
    centre.precision = 6
    return centre.utc.isot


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


def terrain_contact_errors(
    terrain, site, epoch, star, time, distance, dark, pressure_scale=1.0
):
    """Evaluate the error grid only at unclipped D/R epochs, including ridge changes between samples."""
    roots = np.asarray(dark).ravel()
    indices = np.flatnonzero((roots > time[0]) & (roots < time[-1]))
    estimates = [[None, None] for _ in dark]
    if not len(indices):
        return estimates
    track = shadow_track(
        site, epoch + roots[indices] * u.s, star, pressure_scale=pressure_scale
    )
    heights, projection = terrain.crest_errors(*depth_meridians(*track))
    for i, h, factor in zip(indices, heights, projection):
        if np.isfinite(h) and h >= 0:
            pair, edge = divmod(int(i), 2)
            scale = (
                terrain_timing_scale(time, distance, roots[i], h * factor, edge == 0)
                if h
                else 0.0
            )
            estimates[pair][edge] = {"height_m": float(h), "shift_s": scale}
    return estimates


def fresnel_times(
    terrain, site, epoch, star, time, distance, dark, responses, pressure_scale=1.0
):
    """Local straight-edge crossing times at 550 nm for isolated, regular contacts."""
    roots = np.ravel(dark)
    result = [[None, None] for _ in dark]
    indices = np.flatnonzero([v is not None for pair in responses for v in pair])
    if not len(indices):
        return result
    instants = epoch + roots[indices] * u.s
    p, ray, passage = shadow_track(site, instants, star, pressure_scale=pressure_scale)
    radial, direction = depth_meridians(p, ray, passage)
    tangent = np.cross(direction, radial)
    receive = (instants.tdb - Time("J2000", scale="tdb")).to_value(u.s)
    length = fresnel_length(receive - passage)
    delta = (length / (1000 * np.linalg.norm(p, axis=1)))[:, None]
    # Sample both sides of the limb on the optical length scale.
    try:
        edges = [
            terrain.radii(
                np.cos(k * delta) * radial + np.sin(k * delta) * tangent, direction
            )
            for k in (-1, 0, 1)
        ]
    except OutsideLunarWindow:
        return result
    gradients = np.diff(edges, axis=0) / length
    for j, i in enumerate(indices):
        a, b = divmod(int(i), 2)
        rate = 1 / responses[a][b]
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
