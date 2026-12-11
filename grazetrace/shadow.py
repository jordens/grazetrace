"""Terrain clearance and occulted intervals at one site."""

from itertools import pairwise

import numpy as np
import spiceypy as spice

from .geometry import unit


def depth_meridians(projected, ray, lunar_epochs):
    """Radial and starward unit vectors of each ray in lunar DEM coordinates."""
    rotation = np.array(
        [spice.pxform("J2000", "MOON_ME_DE440_ME421", t) for t in lunar_epochs]
    )
    radial = np.einsum("ijk,ik->ij", rotation, unit(projected))
    directions = np.einsum("ijk,ik->ij", rotation, ray)
    return radial, directions


def axis_angle(radial, starward):
    """Unwrapped radians east of projected lunar north along a body-fixed track."""
    east = np.cross([0, 0, 1], starward)
    return np.unwrap(np.arctan2(np.sum(radial * east, axis=1), radial[:, 2]))


def skyline_radii(terrain, radial, directions, *, sides=False, depth_m=None):
    """Projected skyline radii in metres, with optional attaining depths."""
    result = np.empty((len(radial), 2) if sides else len(radial))
    for start in range(0, len(result), 64):
        batch = slice(start, start + 64)
        result[batch] = terrain.radii(
            radial[batch],
            directions[batch],
            sides=sides,
            depth_m=None if depth_m is None else depth_m[batch],
        )
    return result


def clearance(terrain, projected, ray, lunar_epochs, *, sides=False, depth_m=None):
    """Signed metres outside the silhouette; depth_m receives the winning terrain depths."""
    radial, directions = depth_meridians(projected, ray, lunar_epochs)
    radius = 1000 * np.linalg.norm(projected, axis=1)
    return (radius[:, None] if sides else radius) - skyline_radii(
        terrain, radial, directions, sides=sides, depth_m=depth_m
    )


def dark_intervals(time, distance):
    """Clip the linear clearance interpolant to its negative half-line."""
    intervals = []
    for t, u_, a, b in zip(
        time[:-1], time[1:], distance[:-1], distance[1:], strict=True
    ):
        if min(a, b) >= 0:
            continue
        start, end = t, u_
        if a >= 0 or b >= 0:
            crossing = t + (u_ - t) * a / (a - b)
            if a >= 0:
                start = crossing
            else:
                end = crossing
        if intervals and intervals[-1][1] == start:
            intervals[-1][1] = end
        else:
            intervals.append([start, end])
    return intervals


def interval_extrema(time, distance, dark):
    """Indices of deepest occultation and greatest clearance in each enclosed R–D gap."""

    def peak(start, end, select):
        left = time.searchsorted(start)
        right = time.searchsorted(end, side="right")
        return left + select(distance[left:right])

    return (
        np.array([peak(a, b, np.argmin) for a, b in dark], dtype=int),
        np.array(
            [peak(b, c, np.argmax) for (_, b), (c, _) in pairwise(dark)],
            dtype=int,
        ),
    )


def contact_radial_rates(time, clearance, intervals):
    """Skyline rise relative to the ray (m/s) on each linear crossing segment."""

    def rate(root):
        i = np.searchsorted(time, root)
        if i == 0 or i == len(time) or root == time[i]:
            return None
        return float((clearance[i - 1] - clearance[i]) / (time[i] - time[i - 1]))

    return [[rate(d), rate(r)] for d, r in intervals]


def terrain_timing_scale(time, clearance, root, outward_m, disappearance):
    """Largest timing shift at ±outward_m on the two monotone limbs of this crossing."""
    shifts = []
    for direction in (-1, 1):
        i = (
            np.searchsorted(time, root, side="left") - 1
            if direction < 0
            else np.searchsorted(time, root, side="right")
        )
        sign = -direction if disappearance else direction
        previous_time, previous_height = root, 0.0
        while 0 <= i < len(time):
            height = sign * clearance[i]
            if height < previous_height:
                return "turn"
            if height >= outward_m:
                crossing = np.interp(
                    outward_m, [previous_height, height], [previous_time, time[i]]
                )
                shifts.append(abs(crossing - root))
                break
            previous_time, previous_height = time[i], height
            i += direction
        else:
            return "window"
    return max(shifts)
