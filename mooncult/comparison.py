"""Reduce recorded contacts and the station-specific DEM edge to lunar limb coordinates."""

import numpy as np
from astropy import units as u
from astropy.time import Time
from matplotlib.lines import Line2D
from matplotlib.markers import TICKDOWN, TICKUP
from matplotlib.transforms import ScaledTranslation

from .figures import height_axis, report_figure, station_colours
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


def matched_angle_clock(campaign):
    """Selected-station (time, angle) samples in increasing angle order, or None."""
    scan = np.asarray(campaign["axis_angle_track"])
    if scan[-1, 1] < scan[0, 1]:
        scan = scan[::-1]
    if not np.all(np.diff(scan[:, 1]) > 0):
        return None
    low, high = scan[[0, -1], 1]
    for site in campaign["stations"]:
        t, angle, _ = np.asarray(campaign["station_limb_tracks"][site["name"]]).T
        left, right = site["clipped"]
        contacts = np.ravel(site["dark"])
        angles = np.interp(contacts[int(left) : len(contacts) - int(right)], t, angle)
        if (
            angle.max() < low
            or angle.min() > high
            or np.any((angles < low) | (angles > high))
        ):
            return None
    return scan


def synoptic_skyline(campaign):
    """Selected skyline samples in seconds, lunar axis degrees and km above the sphere."""
    time, angle = np.asarray(campaign["axis_angle_track"]).T
    relief = np.asarray(campaign["relief"]) / 1000
    sample_time = np.linspace(time[0], time[-1], relief.size)
    sphere = np.asarray(campaign["sphere_height_km"])
    edge = relief - np.interp(sample_time, time, sphere)
    return sample_time, np.interp(sample_time, time, angle), edge


def contact_edge_difference_m(campaign):
    """Largest displayed height discrepancy at other stations' comparable contacts."""
    _, angles, edge = synoptic_skyline(campaign)
    if angles[-1] < angles[0]:
        angles, edge = angles[::-1], edge[::-1]
    if not np.all(np.diff(angles) > 0):
        return None
    largest = None
    for site in campaign["stations"]:
        if site["name"] == campaign["active_station"]:
            continue
        t, angle, height = np.asarray(campaign["station_limb_tracks"][site["name"]]).T
        contacts = np.ravel(site["dark"])
        left, right = site["clipped"]
        i = np.searchsorted(t, contacts[int(left) : len(contacts) - int(right)])
        reference = np.interp(angle[i], angles, edge, left=np.nan, right=np.nan)
        delta = np.abs(height[i] - reference)
        if np.any(np.isfinite(delta)):
            largest = max(largest or 0, 1000 * np.nanmax(delta))
    return largest


def draw_station_limb(ax, campaign, clock, *, inspect):
    """Use the selected scan's clock for aligned geometry, or each track's native angle."""
    time, angle, edge = synoptic_skyline(campaign)
    edge_x = time if clock is not None else angle
    ax.plot(edge_x, edge, color="0.22", linewidth=0.75)
    terrain_bounds = ax.dataLim.frozen()

    colours = station_colours(campaign)
    for site in campaign["stations"]:
        t, a, height = np.asarray(campaign["station_limb_tracks"][site["name"]]).T
        x = (
            a
            if clock is None
            else np.interp(a, clock[:, 1], clock[:, 0], left=np.nan, right=np.nan)
        )
        (track,) = ax.plot(
            x,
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
            terrain_bounds.update_from_data_xy(
                np.column_stack((x[i], height[i])), ignore=False
            )
            # Keep the contact angle exact. A one-point gap exposes the intersection.
            shift = ScaledTranslation(0, sign / 72, ax.figure.dpi_scale_trans)
            ax.plot(
                x[i],
                height[i],
                linestyle="none",
                marker=marker,
                markersize=3.5,
                markeredgewidth=0.75,
                color=track.get_color(),
                transform=ax.transData + shift,
            )
            if inspect and site["name"] == campaign["active_station"]:
                first = 2 if side == 0 and site["clipped"][0] else side
                for j, index in enumerate(i):
                    ax.plot(
                        x[index],
                        height[index],
                        "o",
                        markersize=9,
                        fillstyle="none",
                        color=track.get_color(),
                        gid=f"inspect-synoptic-{first + 2 * j}",
                    )
    # Clear stellar tracks can extend far above the relief. Frame the terrain
    # and the edge actually sampled at every station's contact.
    ax.dataLim.set(terrain_bounds)
    ax.autoscale_view()
    if ax.get_ylim()[0] <= 0 <= ax.get_ylim()[1]:
        ax.axhline(0, linewidth=0.6, linestyle=":", color="0.5", zorder=0)
    height_axis(ax, campaign.get("height_arcsec_per_km"), above="reference sphere")
    if clock is not None:
        ax.set_xlim(time[0], time[-1])
        ax.tick_params(bottom=False, labelbottom=False)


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
