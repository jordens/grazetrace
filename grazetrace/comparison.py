"""Reduce recorded contacts and the station-specific DEM edge to lunar limb coordinates."""

import numpy as np
from astropy import units as u
from astropy.time import Time
from matplotlib.lines import Line2D
from matplotlib.markers import TICKDOWN, TICKUP

from .figures import CUT_WIDTH, SKYLINE_WIDTH, report_figure
from .geometry import REFERENCE_KM, location, shadow_track
from .shadow import axis_angle, depth_meridians


def observed_profiles(observations, star, terrain, step, pressure_scale=1.0):
    profiles = []
    for site in observations:
        records = [r for r in site["records"] if r.get("dark") or r.get("observed_s")]
        if not records:
            continue
        instants = []
        for record in records:
            contacts = np.ravel(record.get("observed_s", record.get("dark")))
            tolerance = np.broadcast_to(
                record.get("time_accuracy_s", 0), contacts.shape
            )
            if not np.all(np.isfinite(tolerance)) or np.any(tolerance < 0):
                raise ValueError(
                    "Observation time accuracy must be nonnegative finite seconds."
                )
            instants.append(contacts)
            if tolerance.any():
                instants.extend(
                    contacts + fraction * tolerance
                    for fraction in np.linspace(-1, 1, 9)
                )
        knots = np.concatenate(instants)
        seconds = np.union1d(knots, np.arange(knots.min(), knots.max(), step))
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
            contacts = np.ravel(record.get("observed_s", record.get("dark")))
            indices = np.searchsorted(seconds, contacts)
            reports.append(
                {
                    "observer": record["observer"],
                    **({"method": record["method"]} if record.get("method") else {}),
                    "indices": indices.tolist(),
                    **{
                        key: record[key]
                        for key in ("kinds", "observed_minus_calculated_s")
                        if key in record
                    },
                }
            )
            tolerance = np.broadcast_to(
                record.get("time_accuracy_s", 0), contacts.shape
            )
            if tolerance.any():
                clearance = ray_height - edge
                ranges = []
                for t, dt in zip(contacts, tolerance, strict=True):
                    left, right = np.searchsorted(seconds, [t - dt, t + dt])
                    window = clearance[left : right + 1]
                    ranges.append([float(window.min()), float(window.max())])
                reports[-1].update(
                    time_accuracy_s=record["time_accuracy_s"], clearance_range_m=ranges
                )
        profiles.append(
            {
                "site": f"{site['latitude']:.5f}°, {site['longitude']:.5f}°, {site['height']:g} m",
                "angle_deg": angle.tolist(),
                "epoch": site["epoch"],
                "seconds": seconds.tolist(),
                "edge_m": edge.tolist(),
                "ray_m": ray_height.tolist(),
                "records": reports,
            }
        )
    return profiles


def comparison_axes(profiles):
    angles = [np.asarray(p["angle_deg"]) for p in profiles]
    if any("seconds" not in p for p in profiles):
        return (
            angles,
            [np.zeros_like(a) for a in angles],
            "Axis angle east of lunar north (°)",
            "Height above reference sphere (m)",
        )
    earliest = min(
        Time(p["epoch"]) + p["seconds"][min(r["indices"])] * u.s
        for p in profiles
        for r in p["records"]
    )
    origin = Time(earliest.utc.strftime("%Y-%m-%dT%H:%M:00"))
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


def comparison_figure(profiles, *, standalone=True):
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
                    y - edge[indices[sel]],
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
        axes[2].set_ylabel("Observed − calculated (s)")
    axes[-1].set_xlabel(xlabel)
    for ax in axes:
        ax.spines[["top", "right"]].set_visible(False)
    limb.legend(
        loc="upper left", bbox_to_anchor=(1, 1), frameon=False, fontsize="small"
    )
    return figure
