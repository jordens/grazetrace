"""Reduce recorded contacts and the station-specific DEM edge to lunar limb coordinates."""

import numpy as np
from astropy import units as u
from astropy.time import Time
from matplotlib.lines import Line2D

from .figures import CUT_WIDTH, SKYLINE_WIDTH, report_figure
from .geometry import REFERENCE_KM, location, shadow_track
from .shadow import axis_angle, depth_meridians


def observed_profiles(observations, star, terrain, step, pressure_scale=1.0):
    profiles = []
    for site in observations:
        records = [r for r in site["records"] if r["dark"]]
        if not records:
            continue
        contacts = np.concatenate([np.ravel(r["dark"]) for r in records])
        first, last = contacts.min(), contacts.max()
        # Include every reported instant exactly, even between profile samples.
        seconds = np.union1d(contacts, np.arange(first, last, step))
        times = Time(site["epoch"]) + seconds * u.s
        projected, ray, epochs = shadow_track(
            location(site), times, star, pressure_scale=pressure_scale
        )
        radial, direction = depth_meridians(projected, ray, epochs)
        angle = np.degrees(axis_angle(radial, direction))
        angle -= 360 * np.floor(angle[0] / 360)
        if profiles:
            angle += 360 * round((profiles[0]["angle_deg"][0] - angle[0]) / 360)
        ray_height = (np.linalg.norm(projected, axis=1) - REFERENCE_KM) * 1000
        edge = np.empty_like(seconds)
        for start in range(0, len(seconds), 16):
            batch = slice(start, start + 16)
            edge[batch] = (
                terrain.radii(radial[batch], direction[batch]) - 1000 * REFERENCE_KM
            )
        reports = []
        for record in records:
            indices = np.searchsorted(seconds, np.ravel(record["dark"]))
            reports.append(
                {
                    "observer": record["observer"],
                    **({"method": record["method"]} if record.get("method") else {}),
                    "indices": indices.tolist(),
                }
            )
        profiles.append(
            {
                "site": f"{site['latitude']:.5f}°, {site['longitude']:.5f}°, {site['height']:g} m",
                "angle_deg": angle.tolist(),
                "edge_m": edge.tolist(),
                "ray_m": ray_height.tolist(),
                "records": reports,
            }
        )
    return profiles


def comparison_figure(profiles, *, standalone=True):
    figure = report_figure(5)
    limb, residual = figure.subplots(2, 1, sharex=True, height_ratios=(2, 1))
    for profile in profiles:
        angle = np.asarray(profile["angle_deg"])
        edge = np.asarray(profile["edge_m"])
        records = profile["records"]
        shared_site = len(records) > 1
        (curve,) = limb.plot(
            angle,
            edge,
            linewidth=SKYLINE_WIDTH,
            label=profile["site"] if shared_site else None,
        )
        colour = curve.get_color()
        ray = profile.get("ray_m")
        if ray is not None:
            ray = np.asarray(ray)
            limb.plot(angle, ray, "--", linewidth=CUT_WIDTH, color=colour)
        for record in records:
            label = record["observer"]
            if record.get("method"):
                label += " · " + record["method"]
            if not shared_site:
                curve.set_label(label)
            indices = np.asarray(record["indices"])
            # Earlier predictions saved ray heights only at reported contacts.
            height = ray[indices] if ray is not None else np.asarray(record["height_m"])
            marker_colour = None if shared_site else colour
            for side, marker in enumerate(("v", "^")):
                sel = slice(side, None, 2)
                x = angle[indices[sel]]
                y = height[sel]
                (points,) = limb.plot(
                    x,
                    y,
                    marker,
                    fillstyle="none",
                    color=marker_colour,
                    label=label if shared_site and side == 0 else None,
                    zorder=3,
                )
                marker_colour = points.get_color()
                residual.plot(
                    x,
                    y - edge[indices[sel]],
                    marker,
                    fillstyle="none",
                    color=marker_colour,
                )
    styles = [Line2D([], [], color="0.3", linewidth=SKYLINE_WIDTH, label="DEM limb")]
    if any("ray_m" in profile for profile in profiles):
        styles.append(
            Line2D(
                [],
                [],
                color="0.3",
                linewidth=CUT_WIDTH,
                linestyle="--",
                label="Stellar track",
            )
        )
    for marker, label in (("v", "Observed D"), ("^", "Observed R")):
        styles.append(
            Line2D(
                [],
                [],
                color="0.3",
                linestyle="none",
                marker=marker,
                fillstyle="none",
                label=label,
            )
        )
    if standalone:
        figure.legend(
            handles=styles,
            loc="outside lower center",
            ncols=len(styles),
            frameon=False,
            fontsize="small",
        )
    limb.set_ylabel("Projected height above\nreference sphere (m)")
    residual.axhline(0, color="0.5", linewidth=0.7, zorder=0)
    residual.set_ylabel("Ray height at contact\n− DEM skyline (m)")
    residual.set_xlabel("Axis angle east of lunar north (°)")
    for ax in (limb, residual):
        ax.spines[["top", "right"]].set_visible(False)
    limb.legend(
        loc="upper left", bbox_to_anchor=(1, 1), frameon=False, fontsize="small"
    )
    return figure
