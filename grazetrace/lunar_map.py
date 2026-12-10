"""Body-fixed terrain and surface crossings of one station's swept stellar ray."""

import base64
import io
from dataclasses import dataclass
from itertools import pairwise

import numpy as np
from astropy import units as u
from matplotlib.collections import LineCollection
from matplotlib.ticker import MaxNLocator
from scipy.interpolate import make_interp_spline

from .figures import mark_extremum, report_figure
from .geometry import REFERENCE_KM, shadow_track, unit
from .identity import generator
from .shadow import depth_meridians, interval_extrema

HIT_SPACING_M = 60.0


def surface_crossings(terrain, radial, ray, impact, angle):
    """Angles entering and leaving solid terrain in order of increasing depth."""
    cosine = np.cos(angle)
    points = radial * cosine[:, None] + ray * np.sin(angle)[:, None]
    height = terrain.display_radii(points) * cosine - impact
    if not np.any(height >= 0):
        # A shallow dark interval can fit entirely between map depth samples.
        depth = np.empty(1)
        rho = terrain.radii(radial[None], ray[None], depth_m=depth)[0]
        if rho >= impact:
            beta = np.arctan2(depth[0], rho)
            i = np.searchsorted(angle, beta)
            angle = np.insert(angle, i, beta)
            height = np.insert(height, i, rho - impact)
    upper = terrain.outer_radius * np.cos(angle) - impact
    known = np.isfinite(height)
    inside = height >= 0
    left = np.flatnonzero(known[:-1] & known[1:] & (inside[:-1] != inside[1:]))
    fraction = height[left] / (height[left] - height[left + 1])
    crossings = angle[left] + fraction * (angle[left + 1] - angle[left])
    return (
        crossings[~inside[left]],
        crossings[inside[left]],
        np.any(~known & (upper >= 0)),
    )


@dataclass
class ProjectedLimb:
    """Station geometry in the lunar map plane (km). Contacts use timeline indices."""

    basis: np.ndarray
    crest_segments: np.ndarray
    clearance_peaks: np.ndarray
    earthward: list
    starward: list
    contact_points: dict
    contact_latlon_deg: dict
    time_ticks: np.ndarray
    time_x: np.ndarray
    incomplete: bool


def project_limb(scan, passage, basis):
    """Project crest pixels, ray crossings and contact points onto the station map."""
    # At fixed depth angle, u' = n' cos(beta) + s' sin(beta).
    # Estimate the speed of the moving meridian in the lunar body frame.
    terrain, half_window = scan.terrain, scan.half_window
    timeline, clock_offset = passage.timeline, passage.shift
    _, gaps = interval_extrema(timeline.seconds, timeline.clearance_m, timeline.dark)
    epochs = passage.centre + np.array([-half_window, 0, half_window]) * u.s
    motion = shadow_track(
        passage.site, epochs, scan.star, pressure_scale=scan.pressure_scale
    )
    n, s = depth_meridians(*motion)
    angular_step = np.hypot(
        np.linalg.norm(np.diff(n, axis=0), axis=1),
        np.linalg.norm(np.diff(s, axis=0), axis=1),
    )
    sweep_m_s = terrain.outer_radius * angular_step.max() / half_window
    # Each strip belongs to one dark interval, including sub-display-width pairs.
    midpoints, edges, contacts = [], [], []
    for interval, (start, end) in enumerate(timeline.dark):
        nodes = np.linspace(
            start,
            end,
            max(2, int(np.ceil((end - start) * sweep_m_s / HIT_SPACING_M)) + 1),
        )
        edges.extend(pairwise(nodes))
        midpoints.extend((nodes[:-1] + nodes[1:]) / 2)
        contacts.extend(
            (2 * interval + side, t)
            for side, t in enumerate((start, end))
            if -half_window < t < half_window
        )
    ticks = (
        MaxNLocator(nbins=5).tick_values(
            clock_offset - half_window, clock_offset + half_window
        )
        - clock_offset
    )
    ticks = ticks[abs(ticks) <= half_window]
    if abs(clock_offset) <= half_window:
        ticks = np.union1d(ticks, [-clock_offset])
    crest_times = timeline.seconds
    times = np.unique(
        np.r_[
            -half_window,
            0,
            half_window,
            ticks,
            crest_times[:: scan.subdivisions],
            midpoints,
            np.ravel(edges),
            [t for _, t in contacts],
        ]
    )
    track = shadow_track(
        passage.site,
        passage.centre + times * u.s,
        scan.star,
        pressure_scale=scan.pressure_scale,
    )
    radial, rays = depth_meridians(*track)
    impact = np.linalg.norm(track[0], axis=1) * 1000
    map_axes = basis[1:]
    # Interpolate the moving meridian, preserving every sampled winning depth.
    weights = unit(
        np.column_stack(
            (
                np.interp(crest_times, times, impact) - timeline.clearance_m,
                timeline.depth_m,
            )
        )
    )
    projected_meridians = REFERENCE_KM * (np.stack((radial, rays), axis=1) @ map_axes.T)
    meridians = make_interp_spline(times, projected_meridians, k=1)(crest_times)
    crest_xy = np.einsum("ni,nij->nj", weights, meridians)
    # Sweep each winning depth angle over its own half-step on either side.
    # Adjacent winners on different ridges therefore leave separate strokes.
    half_steps = np.diff(meridians, axis=0) / 2
    starts, ends = crest_xy.copy(), crest_xy.copy()
    starts[1:] -= np.einsum("ni,nij->nj", weights[1:], half_steps)
    ends[:-1] += np.einsum("ni,nij->nj", weights[:-1], half_steps)

    band = np.arccos(np.clip(impact.min() / terrain.outer_radius, 0, 1)) + 0.0001
    angles = np.linspace(
        -band, band, 2 * int(np.ceil(band * terrain.outer_radius / HIT_SPACING_M)) + 1
    )
    earthward, starward = [], []
    incomplete = False
    for (a, b), t in zip(edges, midpoints, strict=True):
        i = np.searchsorted(times, t)
        lo, hi = np.searchsorted(times, [a, b])
        enters, leaves, missing = surface_crossings(
            terrain, radial[i], rays[i], impact[i], angles
        )
        incomplete |= missing or not (enters.size or leaves.size)
        for hits, strokes in ((enters, earthward), (leaves, starward)):
            weights = np.column_stack((np.cos(hits), np.sin(hits)))
            segments = np.stack(
                (weights @ projected_meridians[lo], weights @ projected_meridians[hi]),
                axis=1,
            )
            strokes.extend(segments)
    contact_points = {}
    contact_latlon = {}
    if contacts:
        indices = np.searchsorted(times, [t for _, t in contacts])
        depth = np.empty(len(indices))
        rho = terrain.radii(radial[indices], rays[indices], depth_m=depth)
        for i, beta, (key, _) in zip(
            indices, np.arctan2(depth, rho), contacts, strict=True
        ):
            q = radial[i] * np.cos(beta) + rays[i] * np.sin(beta)
            point = REFERENCE_KM * (map_axes @ q)
            contact_latlon[key] = np.degrees(
                [np.arctan2(q[2], np.hypot(q[0], q[1])), np.arctan2(q[1], q[0])]
            ).tolist()
            contact_points[key] = point

    scan_x = REFERENCE_KM * (radial @ map_axes[0])
    steps = np.diff(scan_x)
    if not (np.all(steps > 0) or np.all(steps < 0)):
        ticks = np.empty(0)
    return ProjectedLimb(
        basis=basis,
        crest_segments=np.stack((starts, ends), axis=1),
        clearance_peaks=crest_xy[gaps],
        earthward=earthward,
        starward=starward,
        contact_points=contact_points,
        contact_latlon_deg=contact_latlon,
        time_ticks=ticks + clock_offset,
        time_x=scan_x[np.searchsorted(times, ticks)],
        incomplete=incomplete,
    )


def lunar_map(terrain, limb):
    """Render the projected limb and register its contact highlights on the image."""
    frame = np.vstack(
        (
            limb.crest_segments.reshape(-1, 2),
            np.reshape(limb.earthward, (-1, 2)),
            np.reshape(limb.starward, (-1, 2)),
            *limb.contact_points.values(),
        )
    )
    low, high = frame.min(axis=0), frame.max(axis=0)
    pad = max(0.1, 0.04 * max(high - low))
    low, high = low - pad, high + pad
    step = max(high - low) / 540
    x, y = [np.arange(a, b + step, step) for a, b in zip(low, high, strict=True)]
    xx, yy = np.meshgrid(x / REFERENCE_KM, y / REFERENCE_KM)
    zz = np.sqrt(np.maximum(0, 1 - xx**2 - yy**2))
    normal, across, up = limb.basis
    q = xx[..., None] * across + yy[..., None] * up + zz[..., None] * normal
    elevation = (
        terrain.display_radii(q.reshape(-1, 3)).reshape(xx.shape) / 1000 - REFERENCE_KM
    )
    # Size the page to the map. Fixed space in inches accommodates the two
    # horizontal rulers while the data rectangle keeps square kilometres.
    fig = report_figure(1)
    fig.set_layout_engine(None)
    width = fig.get_figwidth()
    left, right, bottom, top = 0.85, 0.2, 0.55 + 0.25 * limb.incomplete, 0.55
    map_width = width - left - right
    dx, dy = high - low
    map_height = map_width * dy / dx
    height = bottom + map_height + top
    fig.set_figheight(height)
    ax = fig.add_axes(
        (left / width, bottom / height, map_width / width, map_height / height)
    )
    if np.isfinite(elevation).any():
        ax.imshow(
            elevation,
            origin="lower",
            extent=[
                x[0] - step / 2,
                x[-1] + step / 2,
                y[0] - step / 2,
                y[-1] + step / 2,
            ],
            cmap="Greys",
            alpha=0.23,
        )
        levels = MaxNLocator(nbins=8, steps=[1, 2, 5, 10]).tick_values(
            np.nanmin(elevation), np.nanmax(elevation)
        )
        contours = ax.contour(
            x, y, elevation, levels=levels, colors="#949494", linewidths=0.4
        )
        ax.clabel(contours, fmt="%g", fontsize=8, colors="#626262")

    for strokes, color, label, width in (
        (limb.earthward, "#2065ad", "Earthward edge", 1.4),
        (limb.starward, "#bf3530", "Starward edge", 1.4),
        (limb.crest_segments, "#222222", "Skyline crest", 0.9),
    ):
        if not len(strokes):
            continue
        ax.add_collection(
            LineCollection(
                strokes,
                colors=color,
                linewidths=width,
                capstyle="round",
                zorder=3,
                label=label,
            )
        )

    # Each cut supplies one winning depth. Join successive winners at their
    # shared time-cell boundary, independently of the number of surface crossings.
    ax.add_collection(
        LineCollection(
            np.stack((limb.crest_segments[:-1, 1], limb.crest_segments[1:, 0]), axis=1),
            colors="#444444",
            linewidths=0.6,
            linestyles=(0, (3, 3)),
            zorder=2.5,
            label="Crest depth change",
        )
    )

    if len(limb.clearance_peaks):
        mark_extremum(ax, *limb.clearance_peaks.T, "clearance")
    for parity, (label, marker) in enumerate((("D", "v"), ("R", "^"))):
        points = [
            point for index, point in limb.contact_points.items() if index % 2 == parity
        ]
        if points:
            ax.scatter(
                *np.array(points).T,
                marker=marker,
                s=26,
                facecolor="white",
                edgecolor="#151515",
                linewidth=0.9,
                zorder=4,
                label=label,
            )
    # Time labels follow the zero-depth meridian; exterior ridges can project
    # to different along-scan positions at the same instant.
    if limb.time_ticks.size:
        upper = ax.secondary_xaxis("top")
        upper.set_xlabel("Time on zero-depth trace (s)")
        upper.set_xticks(
            limb.time_x,
            labels=[f"{seconds:g}" for seconds in limb.time_ticks],
        )
        for label, t in zip(upper.get_xticklabels(), limb.time_ticks, strict=True):
            if t == 0:
                label.set_weight("bold")
    if np.all(low <= 0) and np.all(high >= 0):
        ax.plot(0, 0, "+", color="#222", ms=9, label="Mean-limb map origin", zorder=5)
    ax.set(
        aspect="equal",
        xlim=(low[0], high[0]),
        ylim=(low[1], high[1]),
        xlabel="Projected along-scan distance (km)",
        ylabel="Reference depth (km, + starward)",
    )
    if limb.incomplete:
        fig.supxlabel(
            "Some terrain crossings are unresolved.",
            fontsize=8,
        )
    output = io.BytesIO()
    fig.set_dpi(125)
    fig.savefig(output, format="png", dpi=125, metadata={"Software": generator()})
    # Contact highlights use the final rendered axis position.
    to_figure = ax.transData + fig.transFigure.inverted()
    return {
        "lunar_map_png": base64.b64encode(output.getvalue()).decode("ascii"),
        "lunar_contact_latlon_deg": limb.contact_latlon_deg,
        "lunar_contact_positions": {
            key: to_figure.transform(point).tolist()
            for key, point in limb.contact_points.items()
        },
    }
