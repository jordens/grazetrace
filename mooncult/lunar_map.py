"""Body-fixed terrain and exterior portions of one station's swept stellar ray."""

import base64
import io
from itertools import pairwise

import numpy as np
from astropy import units as u
from matplotlib.collections import LineCollection
from matplotlib.ticker import MaxNLocator
from scipy.interpolate import make_interp_spline

from .figures import mark_extremum, report_figure
from .geometry import REFERENCE_KM, shadow_track, unit
from .lighting import front_surface_angles
from .shadow import depth_meridians

HIT_SPACING_M = 60.0


def exterior_hits(terrain, radial, ray, impact, angle):
    """Earthward and starward surface angles; gaps stay NaN on each affected side."""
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
    return [
        front_surface_angles(
            height[order], angle[order], upper[order], np.array([0.0])
        )[0][0]
        for order in (slice(None), slice(None, None, -1))
    ]


def lunar_map(
    terrain,
    site,
    centre,
    star,
    dark,
    half_window,
    clock_offset,
    *,
    skyline,
    stride,
    gaps,
    basis,
    pressure_scale=1.0,
):
    """Render a station locator from the local DEM and its nominal dark intervals."""
    # At fixed depth angle, u' = n' cos(beta) + s' sin(beta).
    # Estimate the speed of the moving meridian in the lunar body frame.
    epochs = centre + np.array([-half_window, 0, half_window]) * u.s
    motion = shadow_track(site, epochs, star, pressure_scale=pressure_scale)
    n, s = depth_meridians(*motion)
    angular_step = np.hypot(
        np.linalg.norm(np.diff(n, axis=0), axis=1),
        np.linalg.norm(np.diff(s, axis=0), axis=1),
    )
    sweep_m_s = terrain.outer_radius * angular_step.max() / half_window
    # Each strip belongs to one dark interval, including sub-display-width pairs.
    midpoints, edges, contacts = [], [], []
    for interval, (start, end) in enumerate(dark):
        nodes = np.linspace(
            start,
            end,
            max(2, int(np.ceil((end - start) * sweep_m_s / HIT_SPACING_M)) + 1),
        )
        edges.extend(pairwise(nodes))
        midpoints.extend((nodes[:-1] + nodes[1:]) / 2)
        contacts.extend(
            (2 * interval + side, t, label)
            for side, (t, label) in enumerate(((start, "D"), (end, "R")))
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
    crest_times, relief, depth = skyline.T
    times = np.unique(
        np.r_[
            -half_window,
            0,
            half_window,
            ticks,
            crest_times[::stride],
            midpoints,
            np.ravel(edges),
            [t for _, t, _ in contacts],
        ]
    )
    track = shadow_track(
        site, centre + times * u.s, star, pressure_scale=pressure_scale
    )
    radial, rays = depth_meridians(*track)
    impact = np.linalg.norm(track[0], axis=1) * 1000
    normal, across, up = basis
    basis = basis[1:]
    # Interpolate the moving meridian, preserving every sampled winning depth.
    weights = unit(
        np.column_stack((np.interp(crest_times, times, impact) + relief, depth))
    )
    projected_meridians = REFERENCE_KM * (np.stack((radial, rays), axis=1) @ basis.T)
    meridians = make_interp_spline(times, projected_meridians, k=1)(crest_times)
    crest_xy = np.einsum("ni,nij->nj", weights, meridians)
    # Sweep each winning depth angle over its own half-step on either side.
    # Adjacent winners on different ridges therefore leave separate strokes.
    half_steps = np.diff(meridians, axis=0) / 2
    starts, ends = crest_xy.copy(), crest_xy.copy()
    starts[1:] -= np.einsum("ni,nij->nj", weights[1:], half_steps)
    ends[:-1] += np.einsum("ni,nij->nj", weights[:-1], half_steps)

    def project(i, angle):
        q = radial[i] * np.cos(angle) + rays[i] * np.sin(angle)
        return REFERENCE_KM * (basis @ q)

    band = np.arccos(np.clip(impact.min() / terrain.outer_radius, 0, 1)) + 0.0001
    angles = np.linspace(
        -band, band, 2 * int(np.ceil(band * terrain.outer_radius / HIT_SPACING_M)) + 1
    )
    # One projected stroke per side per dark time cell. NaN leaves an unresolved hit open.
    hit_strokes = np.full((2, len(edges), 2, 2), np.nan)
    frame = [
        project(i, 0)
        for i in np.searchsorted(times, np.r_[-half_window, ticks, half_window])
    ]
    frame.extend((crest_xy.min(axis=0), crest_xy.max(axis=0)))
    incomplete = False
    for cell, ((a, b), t) in enumerate(zip(edges, midpoints)):
        i = np.searchsorted(times, t)
        lo, hi = np.searchsorted(times, [a, b])
        hits = exterior_hits(terrain, radial[i], rays[i], impact[i], angles)
        incomplete |= not np.all(np.isfinite(hits))
        for side, hit in enumerate(hits):
            if np.isfinite(hit):
                frame.append(project(i, hit))
                hit_strokes[side, cell] = project(lo, hit), project(hi, hit)
    markers = {"D": [], "R": []}
    contact_points = {}
    contact_latlon = {}
    contact_at = {}
    if contacts:
        indices = np.searchsorted(times, [t for _, t, _ in contacts])
        depth = np.empty(len(indices))
        rho = terrain.radii(radial[indices], rays[indices], depth_m=depth)
        for i, beta, (key, t, label) in zip(indices, np.arctan2(depth, rho), contacts):
            q = radial[i] * np.cos(beta) + rays[i] * np.sin(beta)
            point = REFERENCE_KM * (basis @ q)
            contact_latlon[key] = np.degrees(
                [np.arctan2(q[2], np.hypot(q[0], q[1])), np.arctan2(q[1], q[0])]
            ).tolist()
            contact_at[t] = point
            contact_points[key] = point
            frame.append(point)
            markers[label].append(point)

    low, high = np.min(frame, axis=0), np.max(frame, axis=0)
    pad = max(3, 0.07 * max(high - low))
    low, high = low - pad, high + pad
    step = max(high - low) / 540
    x, y = [np.arange(a, b + step, step) for a, b in zip(low, high)]
    xx, yy = np.meshgrid(x / REFERENCE_KM, y / REFERENCE_KM)
    zz = np.sqrt(np.maximum(0, 1 - xx**2 - yy**2))
    q = xx[..., None] * across + yy[..., None] * up + zz[..., None] * normal
    elevation = (
        terrain.display_radii(q.reshape(-1, 3)).reshape(xx.shape) / 1000 - REFERENCE_KM
    )
    fig = report_figure(8.25)
    ax = fig.subplots()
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

    def trace(strokes, joins, color, label, width):
        ax.add_collection(
            LineCollection(
                joins, colors=color, linewidths=0.7, linestyles=(0, (3, 3)), zorder=2.5
            )
        )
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

    for strokes, color, label in zip(
        hit_strokes, ("#2065ad", "#bf3530"), ("Earthward hit", "Starward hit")
    ):
        if not np.isfinite(strokes).any():
            continue
        joins = [
            (strokes[i, 1], strokes[i + 1, 0])
            for i in range(len(edges) - 1)
            if edges[i][1] == edges[i + 1][0]
        ]
        for (a, b), (first, last) in zip(edges, strokes):
            if a in contact_at:
                joins.append((contact_at[a], first))
            if b in contact_at:
                joins.append((last, contact_at[b]))
        trace(strokes, joins, color, label, 1.4)
    trace(
        np.stack((starts, ends), axis=1),
        np.stack((ends[:-1], starts[1:]), axis=1),
        "#222222",
        "Skyline crest",
        0.9,
    )
    if len(gaps):
        mark_extremum(ax, *crest_xy[gaps].T, "clearance")
    for label, marker in (("D", "v"), ("R", "^")):
        if markers[label]:
            ax.scatter(
                *np.array(markers[label]).T,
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
    scan_x = REFERENCE_KM * (radial @ across)
    steps = np.diff(scan_x)
    if np.all(steps > 0) or np.all(steps < 0):
        upper = ax.secondary_xaxis("top")
        upper.set_xlabel("Time on zero-depth trace (s)")
        upper.set_xticks(
            scan_x[np.searchsorted(times, ticks)],
            labels=[f"{t + clock_offset:g}" for t in ticks],
        )
        for label, t in zip(upper.get_xticklabels(), ticks):
            if t == -clock_offset:
                label.set_weight("bold")
    if np.all(low <= 0) and np.all(high >= 0):
        ax.plot(0, 0, "+", color="#222", ms=9, label="Mean-limb map origin", zorder=5)
    ax.set(
        aspect="equal",
        xlim=(low[0], high[0]),
        ylim=(low[1], high[1]),
        xlabel="Along-scan distance (km)",
        ylabel="Reference depth (km, + starward)",
    )
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.10), ncols=4, frameon=False)
    if incomplete:
        fig.supxlabel(
            "Gaps in hit lines within dark intervals indicate unresolved terrain.",
            fontsize=8,
        )
    output = io.BytesIO()
    fig.set_dpi(125)
    fig.savefig(output, format="png", dpi=125)
    # Use the final constrained layout, including the legend and secondary axis.
    to_figure = ax.transData + fig.transFigure.inverted()
    return {
        "lunar_map_png": base64.b64encode(output.getvalue()).decode("ascii"),
        "lunar_contact_latlon_deg": contact_latlon,
        "lunar_contact_positions": {
            key: to_figure.transform(point).tolist()
            for key, point in contact_points.items()
        },
    }
