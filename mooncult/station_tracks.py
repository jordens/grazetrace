"""Register station tracks and contacts by lunar axis angle for the planning plot."""

import numpy as np
from matplotlib.markers import TICKUP
from matplotlib.transforms import Bbox, ScaledTranslation

from .figures import CUT_WIDTH, SKYLINE_WIDTH, station_colours


def contact_times(site):
    """True D/R times in order, excluding sampled window boundaries."""
    times = np.ravel(site["dark"])
    left, right = site.get("clipped", (False, False))
    return times[int(left) : len(times) - int(right)]


def contact_height_bounds(tracks, stations):
    """Bounds of all contact ticks relative to each selectable stellar cut (km)."""
    angles, heights = [], []
    for station in stations:
        time, angle, height = np.asarray(tracks[station["name"]]).T
        contacts = contact_times(station)
        angles.extend(np.interp(contacts, time, angle))
        heights.extend(np.interp(contacts, time, height))
    low = high = 0.0
    for track in tracks.values():
        _, angle, height = np.asarray(track).T
        if angle[-1] < angle[0]:
            angle, height = angle[::-1], height[::-1]
        if np.all(np.diff(angle) > 0):
            reference = np.interp(angles, angle, height, left=np.nan, right=np.nan)
            delta = heights - reference
            low = min(low, np.nanmin(delta, initial=0))
            high = max(high, np.nanmax(delta, initial=0))
    return low, high


def mark_contacts(axis, x, height, colour):
    shift = ScaledTranslation(0, 1.75 / 72, axis.figure.dpi_scale_trans)
    axis.plot(
        x,
        height,
        linestyle="none",
        marker=TICKUP,
        markersize=3.5,
        markeredgewidth=0.75,
        color=colour,
        transform=axis.transData + shift,
    )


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
        angles = np.interp(contact_times(site), t, angle)
        if (
            angle.max() < low
            or angle.min() > high
            or np.any((angles < low) | (angles > high))
        ):
            return None
    return scan


def count_guide_reference(campaign):
    """Shared angle nearest selected closest approach and its selected reception time."""
    tracks = campaign.get("station_limb_tracks")
    if not tracks:
        return None
    time, angle = np.asarray(campaign["axis_angle_track"]).T
    low, high = min(angle[0], angle[-1]), max(angle[0], angle[-1])
    for samples in (angle, *(np.asarray(track)[:, 1] for track in tracks.values())):
        steps = np.diff(samples)
        if not (np.all(steps > 0) or np.all(steps < 0)):
            return None
        low = max(low, min(samples[0], samples[-1]))
        high = min(high, max(samples[0], samples[-1]))
    if low > high:
        return None
    # Each station scan is centred in time on its own closest approach.
    centre = (time[0] + time[-1]) / 2
    target = np.clip(np.interp(centre, time, angle), low, high)
    if angle[0] > angle[-1]:
        angle, time = angle[::-1], time[::-1]
    return target, np.interp(target, angle, time)


def synoptic_skyline(campaign):
    """Selected skyline in lunar axis degrees and kilometres above the reference sphere."""
    time, angle = np.asarray(campaign["axis_angle_track"]).T
    relief = np.asarray(campaign["relief"]) / 1000
    sample_time = np.linspace(time[0], time[-1], relief.size)
    sphere = np.asarray(campaign["sphere_height_km"])
    edge = relief - np.interp(sample_time, time, sphere)
    return np.interp(sample_time, time, angle), edge


def contact_edge_difference_m(campaign):
    """Largest displayed height discrepancy at other stations' comparable contacts."""
    angles, edge = synoptic_skyline(campaign)
    if angles[-1] < angles[0]:
        angles, edge = angles[::-1], edge[::-1]
    if not np.all(np.diff(angles) > 0):
        return None
    largest = None
    for site in campaign["stations"]:
        if site["name"] == campaign["active_station"]:
            continue
        t, angle, height = np.asarray(campaign["station_limb_tracks"][site["name"]]).T
        i = np.searchsorted(t, contact_times(site))
        reference = np.interp(angle[i], angles, edge, left=np.nan, right=np.nan)
        delta = np.abs(height[i] - reference)
        if np.any(np.isfinite(delta)):
            largest = max(largest or 0, 1000 * np.nanmax(delta))
    return largest


def draw_station_limb(ax, campaign, clock, *, inspect, counts=None):
    """Compare station tracks on the selected ray cut, or on an independent angle axis."""
    terrain_bounds = Bbox.null()
    if clock is None:
        angle, edge = synoptic_skyline(campaign)
        ax.plot(angle, edge, color="0.22", linewidth=SKYLINE_WIDTH)
        terrain_bounds = ax.dataLim.frozen()
    scan = np.asarray(campaign["axis_angle_track"])
    sphere = campaign["sphere_height_km"]
    reference = count_guide_reference(campaign) if counts is not None else None

    colours = station_colours(campaign)
    for site in campaign["stations"]:
        t, a, height = np.asarray(campaign["station_limb_tracks"][site["name"]]).T
        x = (
            a
            if clock is None
            else np.interp(a, clock[:, 1], clock[:, 0], left=np.nan, right=np.nan)
        )
        colour = colours[site["name"]]
        selected = site["name"] == campaign["active_station"]
        if reference is not None and not selected:
            angle, time = reference
            angles, radii = (a, height) if a[0] < a[-1] else (a[::-1], height[::-1])
            cut = np.interp(angle, angles, radii) + np.interp(time, scan[:, 0], sphere)
            counts.axhline(cut, linestyle="--", linewidth=CUT_WIDTH, color=colour)
        if clock is None:
            ax.plot(x, height, linewidth=CUT_WIDTH, color=colour)
        else:
            height = height + np.interp(x, scan[:, 0], sphere)
            if not selected:
                ax.plot(x, height, "--", linewidth=CUT_WIDTH, color=colour)
        indices = np.searchsorted(t, contact_times(site))
        terrain_bounds.update_from_data_xy(
            np.column_stack((x[indices], height[indices])), ignore=False
        )
        mark_contacts(ax, x[indices], height[indices], colour)
        if clock is None and inspect and selected:
            for j, index in enumerate(indices, start=int(site["clipped"][0])):
                ax.plot(
                    x[index],
                    height[index],
                    "o",
                    markersize=9,
                    fillstyle="none",
                    color=colour,
                    gid=f"inspect-synoptic-{j}",
                )
    # Clear stellar tracks can extend far above the relief. Frame the terrain
    # and the edge actually sampled at every station's contact.
    if clock is not None:
        if "plot_limits" in campaign:
            return
        low, high = ax.get_ylim()
        padding = 0.04 * (high - low)
        ax.set_ylim(
            min(low, terrain_bounds.ymin - padding),
            max(high, terrain_bounds.ymax + padding),
        )
        return
    ax.dataLim.set(terrain_bounds)
    ax.autoscale()
    if limits := campaign.get("plot_limits"):
        ax.set_ylim(*limits["sphere_km"])
        angles = [
            np.asarray(track)[:, 1]
            for track in campaign["station_limb_tracks"].values()
        ]
        ax.set_xlim(min(a.min() for a in angles), max(a.max() for a in angles))
    if ax.get_ylim()[0] <= 0 <= ax.get_ylim()[1]:
        ax.axhline(0, linewidth=0.6, linestyle=":", color="0.5", zorder=0)
    ax.set_ylabel("Above reference sphere (km)")
