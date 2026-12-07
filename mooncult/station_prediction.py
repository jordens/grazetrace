"""Topocentric station timelines and contact-scale terrain and diffraction diagnostics."""

from functools import lru_cache
from typing import NamedTuple

import numpy as np
from astropy import units as u
from astropy.coordinates import EarthLocation
from astropy.time import Time

from .corridor import closest_approach
from .geometry import fresnel_length, shadow_track, visible_pointing
from .shadow import clearance, dark_intervals, depth_meridians, terrain_timing_scale
from .terrain import OutsideLunarWindow


class StationTimeline(NamedTuple):
    clearance_m: np.ndarray
    dark: list
    sampling_sensitive: bool
    depth_m: np.ndarray
    seconds: np.ndarray
    sampling_comparison: dict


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
