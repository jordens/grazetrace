"""Reduce recorded contacts and the station-specific DEM edge to lunar limb coordinates."""

import numpy as np
from astropy import units as u
from astropy.time import Time
from matplotlib.lines import Line2D
from matplotlib.markers import TICKDOWN, TICKUP
from matplotlib.transforms import ScaledTranslation

from .figures import angular_height_axis, report_figure, station_colours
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


def station_limb_figure(campaign):
    """Compare station rays in a shared angular frame, with one identified skyline."""
    fig = report_figure(3.8)
    ax = fig.subplots()
    time, angle = np.asarray(campaign["axis_angle_track"]).T
    relief = np.asarray(campaign["relief"]) / 1000
    sample_time = np.linspace(time[0], time[-1], relief.size)
    sphere = np.asarray(campaign["sphere_height_km"])
    edge = relief - np.interp(sample_time, time, sphere)
    ax.plot(np.interp(sample_time, time, angle), edge, color="0.22", linewidth=0.75)

    colours = station_colours(campaign)
    for site in campaign["stations"]:
        t, a, height = np.asarray(campaign["station_limb_tracks"][site["name"]]).T
        (track,) = ax.plot(
            a,
            height,
            linewidth=0.65,
            color=colours[site["name"]],
        )
        intervals = np.asarray(site["dark"]).reshape(-1, 2)
        for side, marker, sign in ((0, TICKDOWN, -1), (1, TICKUP, 1)):
            contacts = intervals[:, side]
            if site["clipped"][side]:
                contacts = contacts[1:] if side == 0 else contacts[:-1]
            i = np.searchsorted(t, contacts)
            # Keep the contact angle exact. A one-point gap exposes the intersection.
            shift = ScaledTranslation(0, sign / 72, fig.dpi_scale_trans)
            ax.plot(
                a[i],
                height[i],
                linestyle="none",
                marker=marker,
                markersize=3.5,
                markeredgewidth=0.75,
                color=track.get_color(),
                transform=ax.transData + shift,
            )
    if ax.get_ylim()[0] <= 0 <= ax.get_ylim()[1]:
        ax.axhline(0, linewidth=0.6, linestyle=":", color="0.5", zorder=0)
    if scale := campaign.get("height_arcsec_per_km"):
        angular_height_axis(ax, scale, above="reference sphere")
    ax.set(
        xlabel="Axis angle east of lunar north (°)",
        ylabel="Projected height above reference sphere (km)",
    )
    return fig


def comparison_figure(profiles):
    figure = report_figure(5)
    limb, residual = figure.subplots(2, 1, sharex=True, height_ratios=(2, 1))
    for profile in profiles:
        angle = np.asarray(profile["angle_deg"])
        edge = np.asarray(profile["edge_m"])
        records = profile["records"]
        shared_site = len(records) > 1
        (curve,) = limb.plot(
            angle, edge, linewidth=1, label=profile["site"] if shared_site else None
        )
        colour = curve.get_color()
        ray = profile.get("ray_m")
        if ray is not None:
            ray = np.asarray(ray)
            limb.plot(angle, ray, "--", linewidth=1.2, color=colour)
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
    styles = [Line2D([], [], color="0.3", label="DEM limb")]
    if any("ray_m" in profile for profile in profiles):
        styles.append(
            Line2D([], [], color="0.3", linestyle="--", label="Stellar track")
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
    figure.legend(
        handles=styles,
        loc="outside lower center",
        ncols=len(styles),
        frameon=False,
        fontsize="small",
    )
    limb.set_ylabel("Projected height above\nreference sphere (m)")
    residual.axhline(0, color="0.5", linewidth=0.7, zorder=0)
    residual.set_ylabel("Observed − predicted\nheight (m)")
    residual.set_xlabel("Axis angle east of lunar north (°)")
    for ax in (limb, residual):
        ax.spines[["top", "right"]].set_visible(False)
    limb.legend(
        loc="upper left", bbox_to_anchor=(1, 1), frameon=False, fontsize="small"
    )
    return figure
