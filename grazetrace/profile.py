"""Lunar skyline, station timelines and cross-track placement plots."""

import base64
import zlib
from datetime import UTC, datetime

import numpy as np
from astropy import units as u
from matplotlib import colormaps
from matplotlib.collections import LineCollection
from matplotlib.colors import ListedColormap
from matplotlib.markers import TICKUP
from matplotlib.patches import Patch, Polygon
from matplotlib.ticker import MaxNLocator
from matplotlib.transforms import ScaledTranslation

from .campaign import contact_indices
from .crests import marker_coordinates
from .figures import (
    CUT_WIDTH,
    SKYLINE_WIDTH,
    reading_grid,
    report_figure,
    station_colours,
    station_labels,
    stations_outermost_first,
)
from .geometry import location
from .station_tracks import (
    contact_times,
    count_guide_reference,
    draw_station_limb,
    mark_contacts,
    matched_angle_clock,
    synoptic_skyline,
)
from .transect import crossing_bands


def depth_colormap():
    """Neutral to the sRGB gamut boundary at constant relative luminance."""
    luminance = 0.18
    rgb = colormaps["coolwarm"]([0.0, 1.0])[:, :3]
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    chroma = linear - (linear @ [0.2126, 0.7152, 0.0722])[:, None]
    # Travel from grey along each endpoint's chromatic direction until the
    # first channel reaches 0 or 1. Every point on either ray has the same Y.
    scale = np.min(np.where(chroma > 0, 1 - luminance, -luminance) / chroma, axis=1)
    depth = np.linspace(-1, 1, 257)
    ends = chroma * scale[:, None]
    linear = np.clip(
        luminance + abs(depth[:, None]) * ends[(depth > 0).astype(int)], 0, 1
    )
    srgb = np.where(
        linear <= 0.0031308, 12.92 * linear, 1.055 * linear ** (1 / 2.4) - 0.055
    )
    return ListedColormap(srgb, name="lunar_depth")


def limb_key(ridge):
    """Caption key for marks actually drawn on the report axes."""
    notes = []
    crests = next(
        (c for c in ridge.collections if c.get_gid() == "terrain-crests"), None
    )
    if crests is not None and crests.get_cmap().name == "lunar_depth":
        limit = crests.get_clim()[1]
        notes.append(
            f"Skyline and interior crest depth runs from blue ({limit:g} km earthward) through grey (lunar centre plane) to red ({limit:g} km starward)."
        )
    if any(line.get_gid() == "reference-sphere" for line in ridge.lines):
        notes.append("The dotted curve is the reference sphere.")
    marks = {c.get_gid() for c in ridge.collections}
    if "sunlight" in marks:
        notes.append(
            "Gold marks directly sunlit terrain. Grey shading marks unresolved solar visibility."
        )
    return " ".join(notes)


def draw_sunlight(ridge, campaign, trace_time, relief):
    if "skyline_sunlight" not in campaign:
        return []
    light = np.asarray(campaign["skyline_sunlight"])
    time = np.linspace(trace_time[0], trace_time[-1], len(light))
    face = campaign["crests"]["face_sunlight"]
    levels = np.asarray(face["levels_m"]) / 1000
    states = np.frombuffer(
        zlib.decompress(base64.b64decode(face["pixels"])), dtype=np.int8
    ).reshape(len(levels), -1)
    lit, missing = (states == 1), (states == -1)
    if lit.any() or missing.any():
        overlay = np.zeros((*states.shape, 4))
        overlay[lit] = (1, 0.73, 0.20, 0.53)
        overlay[missing] = (0.55, 0.55, 0.58, 0.32)
        mesh = ridge.pcolormesh(
            face["time"],
            levels,
            overlay,
            shading="nearest",
            rasterized=True,
            zorder=1,
            gid="sunlight",
        )
        bottom = min(levels[0] - (levels[1] - levels[0]), relief.min())
        outline = np.vstack(
            (
                (trace_time[0], bottom),
                np.column_stack((trace_time, relief)),
                (trace_time[-1], bottom),
            )
        )
        mesh.set_clip_path(Polygon(outline, transform=ridge.transData))
    # Each illumination sample colours its half-step interval on the fine skyline.
    edges = np.r_[time[0], (time[:-1] + time[1:]) / 2, time[-1]]
    for state, colour in [(1, "#f5b52e"), (-1, "#a6a6af")]:
        runs = np.flatnonzero(np.diff(np.r_[False, light == state, False]))
        segments = []
        for start, stop in runs.reshape(-1, 2):
            left, right = edges[[start, stop]]
            inside = trace_time[
                np.searchsorted(trace_time, left, side="right") : np.searchsorted(
                    trace_time, right
                )
            ]
            x = np.r_[left, inside, right]
            segments.append(np.column_stack((x, np.interp(x, trace_time, relief))))
        if segments:
            ridge.add_collection(
                LineCollection(
                    segments,
                    colors=colour,
                    linewidths=3 * SKYLINE_WIDTH,
                    zorder=1.8,
                    gid="sunlight",
                )
            )
    keys = []
    if lit.any() or np.any(light == 1):
        keys.append(
            Patch(color="#f5b52e", label="Sunlit face or crest (solar centre visible)")
        )
    if missing.any() or np.any(light == -1):
        keys.append(Patch(color="#a6a6af", label="Solar visibility unresolved"))
    return keys


def draw_terrain_profile(ridge, campaign, time, *, standalone):
    """Colour the skyline and interior crests on the same visible depth scale."""
    relief = np.asarray(campaign["relief"]) / 1000
    trace_time = np.linspace(time[0], time[-1], relief.size)
    left, right = ridge.get_xlim()
    low, high = ridge.get_ylim()

    def in_view(t, h):
        return (left <= t) & (t <= right) & (low <= h) & (h <= high)

    depth = np.asarray(campaign.get("limb_depth_km", []))
    if field := campaign.get("crests"):
        times, levels, colours = marker_coordinates(field)
        if "markers" not in field:
            # Previously issued rasters include the skyline in the top occupied bin.
            _, _, low_m, high_m = field["extent"]
            bin_km = (high_m - low_m) / (1000 * field["shape"][0])
            below = levels < np.interp(times, trace_time, relief) - bin_km
            times, levels, colours = times[below], levels[below], colours[below]
        visible = in_view(times, levels)
        times, levels, colours = times[visible], levels[visible], colours[visible]
        if "depth_unit" in field:
            cmap = depth_colormap()
            visible_depth = depth[in_view(trace_time, relief)] if depth.size else depth
            peak = max(
                np.max(abs(colours), initial=0), np.max(abs(visible_depth), initial=0)
            )
            limit = max(10, 10 * np.ceil(peak / 10))
            low_colour = -limit
        else:
            cmap = ListedColormap(["#904722", "#2a5e87", "#4e4763"])
            low_colour, limit = 1, 3
        crests = ridge.scatter(
            times,
            levels,
            c=colours,
            s=(2.75 * SKYLINE_WIDTH) ** 2,
            linewidths=0,
            cmap=cmap,
            vmin=low_colour,
            vmax=limit,
            zorder=1.5,
            gid="terrain-crests",
        )
        if standalone and "depth_unit" in field:
            figure_height = ridge.figure.get_figheight()
            key = ridge.figure.colorbar(
                crests,
                cax=ridge.figure.add_axes(
                    [0.38, 0.58 / figure_height, 0.3, 0.055 / figure_height]
                ),
                orientation="horizontal",
                ticks=[-limit, 0, limit],
            )
            key.set_ticklabels(
                [
                    f"{limit:g} km earthward",
                    "Skyline and crest depth · 0 km",
                    f"{limit:g} km starward",
                ]
            )
            key.ax.tick_params(length=2, labelsize=8, pad=2)
    if depth.size and field and "depth_unit" in field:
        # One colour per attained sample. Switch colours halfway between
        # times; interpolating depth would invent terrain between ridges.
        points = np.column_stack((trace_time, relief))
        colours = crests.cmap(crests.norm(depth), bytes=True)
        changes = np.flatnonzero(np.any(np.diff(colours, axis=0), axis=1)) + 1
        runs = np.split(points, changes)
        joins = (points[changes - 1] + points[changes]) / 2
        segments = [
            np.vstack((joins[max(0, i - 1) : i], run, joins[i : i + 1]))
            for i, run in enumerate(runs)
        ]
        ridge.add_collection(
            LineCollection(
                segments,
                colors=colours[np.r_[0, changes]] / 255,
                linewidths=SKYLINE_WIDTH,
                gid="occulting-limb",
            )
        )
    else:
        ridge.plot(trace_time, relief, color="#202b30", linewidth=SKYLINE_WIDTH)


def draw_limb(ridge, counts, campaign, time, *, standalone):
    relief = np.asarray(campaign["relief"]) / 1000
    trace_time = np.linspace(time[0], time[-1], relief.size)
    floor = np.min(campaign.get("side_relief", campaign["relief"])) / 1000
    low = min(-0.2, floor - 0.1)
    high = max(0.2, relief.max() + 0.1)
    if sphere := campaign.get("sphere_height_km"):
        ridge.plot(
            np.linspace(time[0], time[-1], len(sphere)),
            sphere,
            color="#495760",
            linestyle=":",
            linewidth=0.65,
            zorder=1.8,
            gid="reference-sphere",
            label="Reference sphere",
        )
    ray_colour = station_colours(campaign).get(campaign.get("active_station"), "0.25")
    ridge.axhline(0, color=ray_colour, linewidth=CUT_WIDTH, zorder=4)
    counts.axhline(0, color=ray_colour, linewidth=CUT_WIDTH)
    ridge.set_ylim(*campaign.get("plot_limits", {}).get("relief_km", (low, high)))
    ridge.set_ylabel("Above reference ray (km)")
    sunlight = draw_sunlight(ridge, campaign, trace_time, relief)
    handles, _ = ridge.get_legend_handles_labels()
    if standalone and (handles or sunlight):
        ridge.figure.legend(
            handles=[*handles, *sunlight],
            loc="lower center",
            ncols=4,
            frameon=False,
            fontsize="small",
        )
    ridge.spines[["top", "right"]].set_visible(False)


def limb_horizontal_axis(ridge, campaign):
    """Space the terrain and contact marks by angle; keep their sampled UTC coordinates."""
    scan = np.asarray(campaign.get("axis_angle_track", [])).reshape(-1, 2)
    if len(scan) > 1 and (
        np.all(np.diff(scan[:, 1]) > 0) or np.all(np.diff(scan[:, 1]) < 0)
    ):
        sample_time, arc = (scan if scan[0, 1] < scan[-1, 1] else scan[::-1]).T
        time, angle = scan.T
        sign = np.sign(angle[-1] - angle[0])
        ridge.set_xscale(
            "function",
            functions=(
                lambda t: sign * np.interp(t, time, angle),
                lambda x: np.interp(sign * x, arc, sample_time),
            ),
        )
        left, right = ridge.get_xlim()
        lo, hi = sorted(np.interp([left, right], time, angle))
        ticks = MaxNLocator(nbins=6).tick_values(lo, hi)
        ticks = ticks[(ticks >= lo) & (ticks <= hi)]
        tick_times = np.interp(ticks, arc, sample_time)
        reference = count_guide_reference(campaign)
        labels = [f"{tick:g}" for tick in ticks]
        if reference is not None and left <= reference[1] <= right:
            guide, instant = reference
            # The count ruler starts at the right spine. Keep its zero and the
            # reference label legible even when the shared scan ends there.
            keep = np.abs(ticks - guide) > 0.09 * (hi - lo)
            tick_times = np.append(tick_times[keep], instant)
            labels = [f"{tick:g}" for tick in ticks[keep]] + [f"{guide:.3f}"]
        ridge.set_xticks(tick_times, labels=labels)
        ridge.set_axisbelow(True)
        ridge.grid(axis="x", linewidth=0.5, color="0.80")
        station = campaign.get("active_station")
        ridge.set_xlabel(
            "Axis angle east of lunar north (°)" + (f" · {station}" if station else "")
        )
        if reference is not None and left <= reference[1] <= right:
            tick = ridge.xaxis.get_major_ticks()[-1]
            tick.label2.set_weight("bold")
            if instant > right - 0.09 * (right - left):
                tick.label2.set_ha("right")
                tick.label2.set_transform(
                    tick.label2.get_transform()
                    + ScaledTranslation(-5 / 72, 0, ridge.figure.dpi_scale_trans)
                )
            tick.tick2line.set_markersize(6)
    else:
        ridge.set_xlabel("Reference reception time (s from timeline origin)")
        reading_grid(ridge)
    ridge.tick_params(axis="x", top=True, labeltop=True, bottom=False, labelbottom=False)
    ridge.xaxis.set_label_position("top")


def draw_timeline(ax, ridge, campaign, time, reference, *, standalone):
    bounds = [time[0], time[-1]]
    labels = []
    colours = station_colours(campaign)
    codes = station_labels(campaign["stations"])
    recordings = campaign.get("inputs", {}).get("event", {}).get("observations", [])
    for site in stations_outermost_first(campaign):
        colour = colours[site["name"]]
        i = len(labels)
        name = site["name"] if standalone else codes[site["name"]]
        endpoints = contact_indices(site)
        count = len(endpoints)
        labels.append(
            f"{name} · {count}" if campaign.get("station_limb_tracks") else name
        )
        if "window" in site:
            start, end = site["window"]
            bounds.extend((start, end))
            ax.hlines(i, start, end, color="#a6b0a7", linewidth=1)
            for clipped, x, marker in zip(
                site["clipped"], (start, end), ("<", ">"), strict=True
            ):
                if clipped:
                    ax.plot(x, i, marker, color=colour)
        intervals = [(a, b - a) for a, b in site["dark"]]
        if intervals:
            bounds.extend((site["dark"][0][0], site["dark"][-1][1]))
        ax.broken_barh(intervals, (i - 0.26, 0.52), facecolors=colour)
        if ridge is not None and site["name"] == campaign.get("active_station"):
            contacts = np.ravel(site["dark"])
            for j in endpoints:
                for panel, axis, y in (("limb", ridge, 0), ("timeline", ax, i)):
                    axis.plot(
                        contacts[j],
                        y,
                        marker="o",
                        markersize=9,
                        fillstyle="none",
                        markeredgecolor=colour,
                        markeredgewidth=1.6,
                        zorder=8,
                        gid=f"inspect-{panel}-{j}",
                    )
        for start, duration in intervals:
            if duration < (time[-1] - time[0]) / 800:
                ax.plot(start + duration / 2, i, "|", color=colour, markersize=7)
        for observation in recordings:
            if any(
                observation[k] != site[k] for k in ("latitude", "longitude", "height")
            ):
                continue
            origin = datetime.fromisoformat(observation["epoch"])
            shift = (origin - reference).total_seconds()
            for record in observation["records"]:
                row = len(labels)
                labels.append(f"Observed · {record['observer']}")
                for a, b in record["dark"]:
                    ax.broken_barh(
                        [(shift + a, b - a)],
                        (row - 0.19, 0.38),
                        facecolors="#555877",
                    )
                    bounds.extend((a + shift, b + shift))
    ax.set(
        yticks=range(len(labels)),
        yticklabels=labels,
        ylim=(len(labels) - 0.4, -0.6),
        xlim=(min(bounds), max(bounds)),
        ylabel="Station",
    )
    reading_grid(ax)
    ax.spines[["top", "right"]].set_visible(False)


def focus_contacts(campaign, panels):
    """Frame station intervals in UTC and contact marks in their displayed coordinates."""
    ridge = panels.get("limb")
    sites = campaign["stations"]
    if ridge is None or not any(len(contact_indices(s)) for s in sites):
        return False
    utc = np.concatenate([contact_times(s) for s in sites])
    time = np.asarray(campaign["profile"])[:, 0]
    relief = np.asarray(campaign["relief"]) / 1000
    sample_time = np.linspace(time[0], time[-1], len(relief))

    def frame(axis, x, height, include):
        ticks = [line for line in axis.lines if line.get_marker() == TICKUP]
        horizontal = np.concatenate([include, *[line.get_xdata() for line in ticks]])
        horizontal = horizontal[np.isfinite(horizontal)]
        if not len(horizontal):
            return
        left, right = horizontal.min(), horizontal.max()
        dx = max(0.08 * (right - left), np.ptp(axis.get_xlim()) / 200)
        axis.set_xlim(left - dx, right + dx)
        within = (x >= left) & (x <= right)
        levels = np.concatenate([height[within], *[line.get_ydata() for line in ticks]])
        if axis is ridge:
            levels = np.append(levels, 0)
        levels = levels[np.isfinite(levels)]
        if len(levels):
            low, high = levels.min(), levels.max()
            dy = max(0.08 * (high - low), 0.001)
            axis.set_ylim(low - dy, high + dy)

    selected = next(
        (s for s in sites if s["name"] == campaign.get("active_station")), None
    )
    frame(
        ridge,
        sample_time,
        relief,
        contact_times(selected) if selected else np.array([]),
    )
    left, right = ridge.get_xlim()
    ridge.set_xlim(max(left, time[0]), min(right, time[-1]))
    pad = max(0.08 * np.ptp(utc), np.ptp(time) / 200)
    panels["timeline"].set_xlim(utc.min() - pad, utc.max() + pad)
    if independent := panels.get("synoptic"):
        frame(independent, *synoptic_skyline(campaign), np.array([]))
        grid = ridge.get_subplotspec().get_gridspec()
        heights = list(grid.get_height_ratios())
        spans = np.array([np.ptp(axis.get_ylim()) for axis in (ridge, independent)])
        heights[:2] = sum(heights[:2]) * spans / spans.sum()
        grid.set_height_ratios(heights)
        ridge.figure.subplots_adjust()
    return True


def profile_figure(campaign, *, timeline=False, standalone=False, focus=False):
    time, nominal = np.asarray(campaign["profile"], dtype=float).T
    if len(time) < 2 or not np.all(np.diff(time) > 0) or not np.isfinite(nominal).all():
        raise ValueError("expected finite profile offsets at increasing times")
    reference = datetime.fromisoformat(campaign["epoch"])
    if reference.utcoffset() is None:
        raise ValueError("the profile epoch needs a time zone")
    reference = reference.astimezone(UTC)
    origin = reference.replace(tzinfo=None)
    clock = origin.isoformat(sep=" ") if standalone else origin.time().isoformat()
    time_label = f"Seconds from {clock} UTC"
    sites = campaign["stations"]
    figure = report_figure(6.3)
    if timeline and all("dark" in site for site in sites):
        ridge = None
        if "relief" in campaign:
            observations = (
                campaign.get("inputs", {}).get("event", {}).get("observations", [])
            )
            rows = len(sites) + sum(len(site["records"]) for site in observations)
            timeline_height = max(0.7, 0.21 * rows)
            synoptic = bool(campaign.get("station_limb_tracks"))
            clock = matched_angle_clock(campaign) if synoptic else None
            independent = synoptic and clock is None
            heights = [
                4.8,
                *([3.2, 0.55] if independent else []),
                timeline_height,
            ]
            bottom = 1.2 if standalone else 0.53
            figure_height = sum(heights) + bottom + 0.45
            figure.set_figheight(figure_height)
            figure.set_layout_engine(None)
            grid = figure.add_gridspec(
                len(heights),
                2,
                width_ratios=(8, 1.15),
                height_ratios=heights,
            )
            ridge = figure.add_subplot(grid[0, 0], label="limb")
            ax = figure.add_subplot(grid[-1, 0], label="timeline")
            ridge.set_xlim(time[0], time[-1])
            counts = figure.add_subplot(grid[0, 1], sharey=ridge, label="counts")
            draw_limb(ridge, counts, campaign, time, standalone=standalone)
            if synoptic:
                panel = (
                    figure.add_subplot(grid[1, 0], label="synoptic")
                    if independent
                    else ridge
                )
                draw_station_limb(
                    panel, campaign, clock, inspect=not standalone, counts=counts
                )
            elif campaign.get("active_station"):
                site = next(s for s in sites if s["name"] == campaign["active_station"])
                contacts = contact_times(site)
                mark_contacts(
                    ridge,
                    contacts,
                    np.zeros_like(contacts),
                    station_colours(campaign)[site["name"]],
                )
            if independent:
                panel.set_xlabel(
                    "Axis angle east of lunar north (°, independent scale)"
                )
                # GridSpec apportions the available height in these ratios.
                # Preserve both physical origins and give one kilometre equal ink.
                spans = np.array([np.ptp(axis.get_ylim()) for axis in (ridge, panel)])
                heights[:2] = sum(heights[:2]) * spans / spans.sum()
                grid.set_height_ratios(heights)
            figure.subplots_adjust(
                hspace=0,
                wspace=0,
                left=0.09,
                right=0.98,
                top=1 - 0.45 / figure_height,
                bottom=bottom / figure_height,
            )
            bands = crossing_bands(np.asarray(campaign["relief"]) / 1000)
            if bands:
                counts.stairs(
                    [n for _, _, n in bands],
                    [bands[0][0], *[hi for _, hi, _ in bands]],
                    orientation="horizontal",
                    baseline=None,
                    linewidth=0.9,
                    color="0.3",
                )
            maximum = campaign.get("plot_limits", {}).get("contacts")
            counts.set_xlim(0, 1.05 * maximum if maximum is not None else None)
            counts.xaxis.set_major_locator(MaxNLocator(nbins=3, integer=True))
            counts.set_xlabel("Cut crossings")
            counts.xaxis.tick_top()
            counts.xaxis.set_label_position("top")
            counts.tick_params(axis="y", left=False, labelleft=False)
            ridge.tick_params(axis="x", bottom=False, labelbottom=False)
            counts.spines[["bottom", "right"]].set_visible(False)
        else:
            ax = figure.subplots(subplot_kw={"label": "timeline"})
        draw_timeline(
            ax,
            None if standalone else ridge,
            campaign,
            time,
            reference,
            standalone=standalone,
        )
        if ridge is not None:
            if focus:
                focus_contacts(campaign, {a.get_label(): a for a in figure.axes})
            limb_horizontal_axis(ridge, campaign)
            draw_terrain_profile(ridge, campaign, time, standalone=standalone)
            ax.set_ylabel("")
            # Recorded observer names can extend beyond the height ruler.
            width = max(
                (label.get_window_extent().width for label in ax.get_yticklabels()),
                default=0,
            )
            margin = width / figure.dpi + 0.16
            if margin > figure.subplotpars.left * figure.get_figwidth():
                extra = margin - figure.subplotpars.left * figure.get_figwidth()
                figure.set_figwidth(figure.get_figwidth() + extra)
                figure.subplots_adjust(left=margin / figure.get_figwidth())
        ax.set_xlabel(time_label)
        return figure

    bands = crossing_bands(nominal)
    offset_label = "Cross-track offset (m)"
    if standalone and (frame := campaign.get("offset_reference")):
        offset_label = f"Cross-track offset (m) from {frame['latitude']:.5f}°, {frame['longitude']:.5f}° at {frame['azimuth_deg']:.1f}°"
    elif standalone and (transect := campaign.get("transect")):
        zero, positive = map(location, transect)
        lon, lat = zero.lon.rad, zero.lat.rad
        east = np.array([-np.sin(lon), np.cos(lon), 0])
        north = np.array(
            [-np.sin(lat) * np.cos(lon), -np.sin(lat) * np.sin(lon), np.cos(lat)]
        )
        delta = (positive.itrs.cartesian.xyz - zero.itrs.cartesian.xyz).to_value(u.m)
        azimuth = round(np.degrees(np.arctan2(delta @ east, delta @ north))) % 360
        origin = campaign.get("active_station") or "the smooth grazing limit"
        offset_label = f"Offset from {origin}\nalong cross track {azimuth}° (m)"
    ax, counts = figure.subplots(1, 2, sharey=True, width_ratios=(8, 1.4))
    ax.set_label("limb")
    counts.set_label("counts")
    ax.spines[["top", "right"]].set_visible(False)
    if bands:
        counts.stairs(
            [n for _, _, n in bands],
            [bands[0][0], *[hi for _, hi, _ in bands]],
            orientation="horizontal",
            color="#647f79",
        )
    counts.set_xlabel("Estimated contacts")
    counts.xaxis.set_major_locator(MaxNLocator(nbins=3, integer=True, min_n_ticks=1))
    counts.spines[["top", "right"]].set_visible(False)
    boundary_time = time + campaign.get("transect_delay_s", 0)
    ax.plot(boundary_time, nominal, color="#214a42", linewidth=1.5)
    if "bounds" in campaign:
        lower, upper = np.asarray(campaign["bounds"]).T
        if not np.all((lower <= nominal) & (nominal <= upper)):
            raise ValueError("profile outside supplied bounds")
        ax.fill_between(
            time, lower, upper, facecolor="none", hatch="////", edgecolor="#607c70"
        )
    for site in sites:
        level = site["offset"]
        ax.axhline(level, color="#47584e", linewidth=0.7, linestyle=(0, (4, 3)))
        ax.annotate(
            site["name"],
            (1, level),
            xycoords=("axes fraction", "data"),
            xytext=(6, 0),
            textcoords="offset points",
            va="center",
            annotation_clip=False,
        )
    ax.set_xlabel(time_label)
    ax.set_ylabel(offset_label + "\n(linearized transect)")
    ax.axhline(0, color="#233e36", linewidth=0.9)
    levels = [site["offset"] for site in sites]
    padding = max(100, np.ptp(levels) * 0.4)
    bottom = min(0, min(levels)) - padding
    top = max(max(levels), nominal.max()) + padding
    ax.set(
        xlim=(boundary_time.min(), boundary_time.max()),
        ylim=(bottom, max(top, padding)),
    )
    reading_grid(ax)
    return figure
