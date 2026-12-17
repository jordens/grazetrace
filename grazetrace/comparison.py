"""Reduce recorded contacts and the station-specific DEM edge to lunar limb coordinates."""

from datetime import UTC, datetime

import numpy as np
from astropy import units as u
from astropy.time import Time
from matplotlib.lines import Line2D
from matplotlib.markers import TICKDOWN, TICKUP

from .figures import CUT_WIDTH, SKYLINE_WIDTH, report_figure


def comparison_axes(profiles):
    angles = [np.asarray(p["angle_deg"]) for p in profiles]
    if any("seconds" not in p for p in profiles):
        return (
            angles,
            [np.zeros_like(a) for a in angles],
            "Axis angle east of projected lunar north (°)",
            "Height above reference sphere (m)",
        )
    earliest = min(
        Time(p["epoch"]) + p["seconds"][min(r["indices"])] * u.s
        for p in profiles
        for r in p["records"]
    )
    utc = earliest.utc.ymdhms
    origin = Time(
        datetime(utc.year, utc.month, utc.day, utc.hour, utc.minute, tzinfo=UTC)
    )
    clock = [
        (Time(p["epoch"]) - origin).to_value(u.s) + np.asarray(p["seconds"])
        for p in profiles
    ]
    rays = [np.asarray(p["ray_m"]) for p in profiles]
    label = f"Seconds after {origin.isot[:19]} UTC"
    low, high = min(a.min() for a in angles), max(a.max() for a in angles)
    for angle, time, ray, profile in zip(angles, clock, rays, profiles, strict=True):
        if angle[0] > angle[-1]:
            angle, time, ray = angle[::-1], time[::-1], ray[::-1]
        if angle[0] <= low and angle[-1] >= high and np.all(np.diff(angle) > 0):
            return (
                [np.interp(a, angle, time) for a in angles],
                [np.interp(a, angle, ray) for a in angles],
                label + " at matched limb angle · " + profile["records"][0]["observer"],
                "Height above reference ray (m)",
            )
    return clock, rays, label, "Height above each station ray (m)"


def comparison_figure(profiles, *, standalone=True, pairing_gate=None):
    timing = any(
        "observed_minus_calculated_s" in r for p in profiles for r in p["records"]
    )
    figure = report_figure(6.5 if timing else 5)
    ratios = (2, 1, 1) if timing else (2, 1)
    axes = figure.subplots(len(ratios), 1, sharex=True, height_ratios=ratios)
    limb, residual = axes[:2]
    times, bases, xlabel, ylabel = comparison_axes(profiles)
    for profile, x_series, base in zip(profiles, times, bases, strict=True):
        edge = np.asarray(profile["edge_m"])
        records = profile["records"]
        shared_site = len(records) > 1
        (curve,) = limb.plot(
            x_series,
            edge - base,
            linewidth=SKYLINE_WIDTH,
            label=profile["site"] if shared_site else None,
        )
        colour = curve.get_color()
        ray = profile.get("ray_m")
        if ray is not None:
            ray = np.asarray(ray)
            limb.plot(x_series, ray - base, "--", linewidth=CUT_WIDTH, color=colour)
        for record in records:
            label = record["observer"]
            if record.get("method"):
                label += " · " + record["method"]
            if not shared_site:
                curve.set_label(label)
            indices = np.asarray(record["indices"])
            # Earlier predictions saved ray heights only at reported contacts.
            height = ray[indices] if ray is not None else np.asarray(record["height_m"])
            clearance = (
                np.asarray(record["ray_minus_skyline_m"])
                if "ray_minus_skyline_m" in record
                else height - edge[indices]
            )
            marker_colour = None if shared_site else colour
            for side, marker in enumerate((TICKDOWN, TICKUP)):
                sel = (
                    np.array(record["kinds"]) == "DR"[side]
                    if "kinds" in record
                    else slice(side, None, 2)
                )
                x = x_series[indices[sel]]
                y = height[sel]
                (points,) = limb.plot(
                    x,
                    y - base[indices[sel]],
                    marker=marker,
                    linestyle="none",
                    color=marker_colour,
                    label=label if shared_site and side == 0 else None,
                    zorder=3,
                )
                marker_colour = points.get_color()
                residual.plot(
                    x,
                    clearance[sel],
                    marker=marker,
                    linestyle="none",
                    color=marker_colour,
                )
                if bounds := record.get("clearance_range_m"):
                    low, high = np.asarray(bounds)[sel].T
                    residual.vlines(x, low, high, color=marker_colour, linewidth=0.6)
                if differences := record.get("observed_minus_calculated_s"):
                    axes[2].plot(
                        x,
                        np.asarray(differences, dtype=float)[sel],
                        marker=marker,
                        linestyle="none",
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
    for marker, label in ((TICKDOWN, "Observed D"), (TICKUP, "Observed R")):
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
    limb.set_ylabel(ylabel)
    residual.axhline(0, color="0.5", linewidth=0.7, zorder=0)
    residual.set_ylabel("Ray height at contact\n− DEM skyline (m)")
    if timing:
        axes[2].axhline(0, color="0.5", linewidth=0.7, zorder=0)
        label = "Observed − calculated (s)"
        if pairing_gate is not None:
            label += f"\nPairing gate ±{pairing_gate:g} s"
        axes[2].set_ylabel(label)
    axes[-1].set_xlabel(xlabel)
    for ax in axes:
        ax.spines[["top", "right"]].set_visible(False)
    limb.legend(
        loc="upper left", bbox_to_anchor=(1, 1), frameon=False, fontsize="small"
    )
    return figure
