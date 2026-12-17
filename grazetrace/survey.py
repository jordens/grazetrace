"""Discover stellar graze limits on a rotating WGS84 ellipsoid."""

import argparse
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

import erfa
import numpy as np
import spiceypy as spice
from astropy import units as u
from astropy.time import Time
from astropy.utils import iers
from scipy.interpolate import CubicSpline
from scipy.spatial import cKDTree

from .fetch import default_data_directory, digest, fetch
from .geometry import REFERENCE_KM, ephemeris_time, unit
from .identity import build_label
from .templating import render_page
from .zodiac import XZ_SHA256, XZ_URL, read_stars

A = 6378.137
B = A * (1 - 1 / 298.257223563)
MAS = u.mas.to(u.rad)


def catalogue_rays(stars, year):
    ra, dec = np.radians([[s[k] for s in stars] for k in ("ra_deg", "dec_deg")])
    ray = erfa.s2c(ra, dec)
    east = erfa.s2c(ra + np.pi / 2, np.zeros_like(ra))
    motion = east * np.array([s["pm_ra_cosdec_mas_yr"] for s in stars])[:, None]
    motion += (
        np.cross(ray, east) * np.array([s["pm_dec_mas_yr"] for s in stars])[:, None]
    )
    years = year - np.array([s["epoch_year"] for s in stars])
    return unit(ray + motion * (years * MAS)[:, None]), motion * MAS


def ephemeris(times):
    et = ephemeris_time(times)
    earth = spice.spkpos("EARTH", et, "J2000", "NONE", "SSB")[0]
    moon, _ = spice.spkpos("MOON", et, "J2000", "LT", "EARTH")
    sun = spice.spkpos("SUN", et, "J2000", "LT", "EARTH")[0]
    rotation = erfa.c2t06a(
        times.tt.jd1, times.tt.jd2, times.ut1.jd1, times.ut1.jd2, 0, 0
    )
    return earth / u.au.to(u.km), moon, sun, rotation


def passages(directions, motion, moon, span_years):
    """Indices of consecutive padded ten-minute cones intersecting each star."""
    if not len(directions):
        return
    # 400 km covers half a grid step at 1.33 km/s; use the actual lunar range.
    # The extra 5 arcsec covers bright-star parallax and coordinate-ray corrections.
    angle = np.arcsin((A + REFERENCE_KM + 400) / np.linalg.norm(moon, axis=1))
    angle += np.max(np.linalg.norm(motion, axis=1)) * span_years / 2 + 5 / 206265
    hits = cKDTree(directions).query_ball_point(unit(moon), 2 * np.sin(angle / 2))
    by_star = defaultdict(list)
    for i, ids in enumerate(hits):
        for star in ids:
            by_star[star].append(i)
    for star, indices in by_star.items():
        for group in np.split(indices, np.flatnonzero(np.diff(indices) > 1) + 1):
            yield star, max(0, group[0] - 2), min(len(moon), group[-1] + 3)


def clipped_parts(rows, bounds):
    """Clip timed polyline segments to lat/lon, reception time and visible sky.

    Interpolate all circumstances at the same crossing fraction. Longitude is
    continuous through each part, including boxes crossing the antimeridian.
    """
    west, south, east, north, first, last = bounds
    rows[:, 1] = np.degrees(np.unwrap(np.radians(rows[:, 1])))
    for turn in range(
        int(np.ceil((west - rows[:, 1].max()) / 360)),
        int(np.floor((east - rows[:, 1].min()) / 360)) + 1,
    ):
        points = rows.copy()
        points[:, 1] += turn * 360
        left, delta = points[:-1], np.diff(points, axis=0)
        lo, hi = np.zeros(len(left)), np.ones(len(left))
        for col, low, high in (
            (0, south, north),
            (1, west, east),
            (2, first, last),
            (3, 0, 90),
        ):
            moving = delta[:, col] != 0
            denom = np.where(moving, delta[:, col], 1)
            a, b = (low - left[:, col]) / denom, (high - left[:, col]) / denom
            lo = np.maximum(lo, np.where(moving, np.minimum(a, b), 0))
            hi = np.minimum(hi, np.where(moving, np.maximum(a, b), 1))
            hi[(~moving) & ((left[:, col] < low) | (left[:, col] > high))] = -1
        part = []
        for i in np.flatnonzero(hi > lo):
            start = left[i] + lo[i] * delta[i]
            if part and not np.allclose(start, part[-1], rtol=0, atol=1e-6):
                yield np.array(part)
                part = []
            if not part:
                part.append(start)
            part.append(left[i] + hi[i] * delta[i])
        if part:
            yield np.array(part)


def sunlight_gap(cusp, lit, distance):
    """Apparent gap in arcminutes to the smooth Moon's sunlit surface."""
    # The visible quarter of the terminator nearest the graze projects to an
    # ellipse. Approximate it by chords; 1-degree steps sag <0.001 arcmin.
    angle = np.radians(cusp)[:, None]
    theta = np.radians(np.arange(91))
    x = (1 - lit[:, None] / 50) * np.sin(theta)
    y = np.cos(theta)
    dx, dy = np.diff(x), np.diff(y)
    rx, ry = -np.sin(angle) - x[:, :-1], np.cos(angle) - y[:-1]
    f = np.clip((rx * dx + ry * dy) / (dx**2 + dy**2), 0, 1)
    gap = np.min(np.hypot(rx - f * dx, ry - f * dy), axis=1)
    radius = 60 * np.degrees(np.arcsin(REFERENCE_KM / distance))
    return np.where(cusp > 0, radius * gap, 0)


def trace(grid, vectors, bounds, axes, lunar_depth):
    """Contour both stationary cylinder generators in time and axial depth.

    At fixed terrestrial position x, zero radial velocity requires the radial
    normal to be perpendicular to b' + z s', where b is the Earth-fixed axis
    intercept and s the star direction. The remaining constraint is WGS84.
    Contouring in (z,t) follows the curve through folds at rise and set.
    """
    field = CubicSpline(grid, vectors)

    def frame(t):
        b, s, sun = field(t).transpose(1, 0, 2)
        db, ds, _ = field(t, 1).transpose(1, 0, 2)
        return b, s, sun, np.cross(s, db), np.cross(s, ds)

    times = np.arange(grid[0], grid[-1] + 1, 60)
    depth = np.linspace(-160, A + 100, 54)
    b, s, _, v, w = frame(times)
    z = depth[:, None, None]
    centre = b + z * s
    normal = unit(v + z * w)
    for sign, limit in ((1, "N"), (-1, "S")):
        xyz = centre + sign * REFERENCE_KM * normal
        residual = np.sum((xyz / [A, A, B]) ** 2, axis=-1) - 1
        if residual.min() > 0 or residual.max() < 0:
            continue
        contour = axes.contour(depth, times, residual.T, levels=[0])
        curves = contour.allsegs[0]
        contour.remove()
        for curve in curves:
            if len(curve) < 2:
                continue
            z, t = curve[:, :1], curve[:, 1]
            b, s, sun, v, w = frame(t)
            radial = sign * unit(v + z * w)
            xyz = b + z * s + REFERENCE_KM * radial
            lon, lat, _ = erfa.gc2gd(1, xyz * 1000)
            up = erfa.s2c(lon, lat)
            distance = np.interp(t, grid, lunar_depth) - z[:, 0]
            moon = distance[:, None] * s - REFERENCE_KM * radial
            # Altitudes are site-centred; the illuminated limb uses the Sun as seen from the Moon.
            directions = np.stack((unit(s), unit(moon + sun), unit(moon)), axis=1)
            alt, sun_alt, moon_alt = np.degrees(
                np.arcsin(np.clip(np.einsum("tij,tj->ti", directions, up), -1, 1))
            ).T
            sun = unit(sun)
            lit = 50 * (1 - np.sum(s * sun, axis=1))
            # Orthographic distance around the limb from the nearer solar cusp.
            # The projected solar direction points toward the bright limb.
            cusp_angle = np.degrees(
                np.arctan2(
                    -np.sum(radial * np.cross(np.cross(s, sun), s), axis=1),
                    abs(np.sum(radial * np.cross(s, sun), axis=1)),
                )
            )
            rows = np.column_stack(
                (
                    np.degrees(lat),
                    np.degrees(lon),
                    t,
                    alt,
                    sun_alt,
                    cusp_angle,
                    lit,
                    sunlight_gap(cusp_angle, lit, distance),
                    moon_alt,
                )
            )
            for part in clipped_parts(rows, bounds):
                if part[0, 2] > part[-1, 2]:
                    part = part[::-1]
                yield limit, part


def search(stars, start, end, bbox):
    if not stars:
        return []
    duration = (end - start).to_value(u.s)
    grid = np.arange(-1800, duration + 2400, 600)
    times = start + grid * u.s
    earth, moon, sun, rotation = ephemeris(times)
    years, unix = times.tcb.jyear, times.unix
    middle = (start.tcb.jyear + end.tcb.jyear) / 2
    directions, motion = catalogue_rays(stars, middle)
    west, south, east, north = np.radians(bbox)
    mid_lat = (north + south) / 2
    reference = A * erfa.s2c((east + west) / 2, mid_lat)
    # For longitudinal spans <= 180 degrees the farthest spherical corner
    # bounds the whole rectangle. Allow for WGS84 geodetic vs spherical XYZ.
    corners = A * erfa.s2c([east, east], [north, south])
    reach = (
        np.max(np.linalg.norm(corners - reference, axis=1)) + 30
        if east - west <= np.pi
        else 2 * A
    )
    from matplotlib.figure import Figure

    axes = Figure().subplots()
    paths = []
    for index, first, stop in passages(directions, motion, moon, duration / 31557600):
        sl = slice(first, stop)
        if grid[first] > duration or grid[stop - 1] < 0:
            continue
        star = stars[index]
        direction = unit(
            directions[index]
            + motion[index] * (years[sl] - middle)[:, None]
            - earth[sl] * ((star["parallax_mas"] or 0) * MAS)
        )
        axis = moon[sl] - np.sum(moon[sl] * direction, axis=1)[:, None] * direction

        vectors = np.einsum(
            "tij,tkj->tki",
            rotation[sl],
            np.stack((axis, direction, sun[sl] - moon[sl]), axis=1),
        )
        # A site displaces the reference intercept by at most its chord distance.
        # 650 km covers half a grid step of lunar motion plus site rotation.
        s = vectors[:, 1]
        offset = reference - (s @ reference)[:, None] * s - vectors[:, 0]
        if not np.any(
            (np.abs(np.linalg.norm(offset, axis=1) - REFERENCE_KM) < reach + 650)
            & (s @ reference > -reach - 650)
        ):
            continue
        for limit, part in trace(
            grid[sl],
            vectors,
            (*bbox, 0, duration),
            axes,
            np.sum(moon[sl] * direction, axis=1),
        ):
            part[:, 2] = np.interp(part[:, 2], grid[sl], unix[sl]).round(1)
            paths.append({"star": star, "limit": limit, "rows": part.round(4).tolist()})
    return sorted(paths, key=lambda p: p["rows"][0][2])


def map_rows(rows):
    """Thin a continuous track for geographic picking and linear UTC interpolation."""
    data = np.asarray(rows)
    # Leaflet draws straight chords in Web Mercator; Scout interpolates a
    # geographic position. Check both at the same fraction along each chord.
    mercator = np.degrees(
        np.arcsinh(np.tan(np.radians(np.clip(data[:, 0], -85.05113, 85.05113))))
    )
    # Keep both ends of observing/style transitions so clipping stays local.
    margins = data[:, [4, 5]]
    transitions = np.nonzero(np.any(np.diff(margins >= 0, axis=0), axis=1))[0]
    keep = {0, len(data) - 1, *transitions, *(transitions + 1)}
    pending = list(pairwise(sorted(keep)))
    while pending:
        i, j = pending.pop()
        if j <= i + 1:
            continue
        delta = data[i + 1 : j] - data[i]
        chord = data[j] - data[i]
        scale = np.array(
            [111.7, 111.7 * np.cos(np.radians(np.min(abs(data[i : j + 1, 0]))))]
        )
        axis = chord[:2] * scale
        fraction = np.clip(
            (delta[:, :2] * scale) @ axis / max(axis @ axis, 1e-20), 0, 1
        )
        residual = delta - fraction[:, None] * chord
        # 2 km of ground displacement, 5 seconds at the selected point, and
        # 0.25 degrees of star/Sun altitude are ample for the regional map.
        score = np.maximum(
            np.linalg.norm(residual[:, :2] * scale, axis=1) / 2,
            np.max(abs(residual[:, 2:6]) / [5, 0.25, 0.25, 0.25], axis=1),
        )
        score = np.maximum(score, abs(residual[:, 7]) / 0.01)
        northing = (
            mercator[i + 1 : j] - mercator[i] - fraction * (mercator[j] - mercator[i])
        )
        score = np.maximum(score, np.hypot(northing, residual[:, 1]) * scale[1] / 2)
        k = score.argmax()
        if score[k] > 1:
            split = i + 1 + k
            keep.add(split)
            pending.extend(((i, split), (split, j)))
    return data[sorted(keep)].round(3).tolist()


MAP_ROW_SCALE = np.array([1000, 1000, 10, 1000, 1000, 1000, 1000, 100, 1000])


def encode_map_rows(rows):
    """Encode the map's decimal grid as an initial point and integer differences."""
    points = np.rint(np.asarray(rows) * MAP_ROW_SCALE)
    return np.diff(points.astype(np.int64), axis=0, prepend=0).tolist()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Map regional mean-limb stellar grazes on WGS84."
    )
    period = parser.add_mutually_exclusive_group(required=True)
    parser.add_argument("--version", action="version", version=build_label())
    period.add_argument("--year", type=int)
    period.add_argument("--start", help="inclusive UTC date or epoch")
    parser.add_argument("--end", help="exclusive UTC date or epoch with --start")
    parser.add_argument("--bbox", required=True, metavar="WEST,SOUTH,EAST,NORTH")
    parser.add_argument("--max-vmag", type=float, default=6.5)
    parser.add_argument("--data", type=Path, default=default_data_directory())
    parser.add_argument("--catalogue", type=Path, help="local CDS I/291 xz80q.dat")
    parser.add_argument(
        "--output", type=Path, required=True, help="standalone HTML calendar and map"
    )
    args = parser.parse_args(argv)
    if bool(args.start) != bool(args.end):
        parser.error("supply --start and --end together")
    try:
        start = Time(args.start or f"{args.year:04}-01-01")
        end = Time(args.end or f"{args.year + 1:04}-01-01")
        west, south, east, north = map(float, args.bbox.split(","))
        if not (
            -180 <= west <= 180
            and -180 <= east <= 180
            and -90 <= south < north <= 90
            and west != east
            and (west, east) != (180, -180)
            and end > start
            and np.isfinite(args.max_vmag)
        ):
            raise ValueError("invalid bounding box, interval or magnitude")
    except (ValueError, TypeError) as error:
        parser.error(str(error))
    bbox = (west, south, east + 360 if east < west else east, north)
    write_calendar(
        args.output,
        (start, end),
        bbox,
        args.max_vmag,
        data=args.data,
        catalogue=args.catalogue,
    )


def write_calendar(
    output,
    interval,
    bbox,
    faintest,
    *,
    data=None,
    catalogue=None,
    title="Lunar graze calendar",
):
    """Write a standalone calendar for a UTC interval and continuous-longitude box."""
    start, end = interval
    data = default_data_directory() if data is None else data
    if catalogue is None:
        fetch(data, files={XZ_URL: XZ_SHA256})
        catalogue = data / "xz80q.dat"
    fetch(data, ["de440s.bsp"])
    stars = read_stars(catalogue, faintest)
    with (
        spice.KernelPool([str(data / "de440s.bsp")]),
        iers.conf.set_temp("auto_download", False),
    ):
        paths = search(stars, start, end, bbox)
        table_end = Time(
            iers.earth_orientation_table.get()["MJD"][-1], format="mjd"
        ).isot[:10]
    metadata = {
        "start": start.isot,
        "end": end.isot,
        "bbox": bbox,
        "title": title,
        "faintest": faintest,
        "catalogue_sha256": digest(catalogue),
        "row_scale": MAP_ROW_SCALE.tolist(),
        "eop_end": table_end,
        "stars": {p["star"]["source"]: p["star"] for p in paths},
    }
    tracks = [
        {
            "star": p["star"]["source"],
            "limit": p["limit"],
            "deltas": encode_map_rows(map_rows(p["rows"])),
        }
        for p in paths
    ]
    output.write_text(
        render_page("survey.html", standalone=True, paths=tracks, survey=metadata),
        encoding="utf-8",
    )
    print(f"{len(stars)} catalogue entries; {len(paths)} regional stretches → {output}")
    return metadata
