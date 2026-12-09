"""Lunar skyline, station timelines and cross-track placement plots."""

import base64
import zlib
from datetime import UTC, datetime

import numpy as np
from astropy import units as u
from matplotlib import colormaps
from matplotlib.collections import LineCollection
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch, Polygon
from matplotlib.ticker import MaxNLocator
from scipy.ndimage import minimum_filter

from .comparison import draw_station_limb, matched_angle_clock
from .crests import crest_pixels
from .figures import (
    angular_height_axis,
    mark_extremum,
    reading_grid,
    report_figure,
    station_colours,
)
from .geometry import location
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


def draw_sunlight(ridge, campaign, time, trace_time, relief):
    if "skyline_sunlight" not in campaign:
        return []
    light = np.asarray(campaign["skyline_sunlight"])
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
    height = np.interp(time, trace_time, relief)
    for state, colour in [(1, "#f5b52e"), (-1, "#a6a6af")]:
        mask = light == state
        if mask.any():
            ridge.scatter(
                time[mask],
                height[mask],
                s=34,
                color=colour,
                linewidths=0,
                zorder=1.8,
                rasterized=True,
            )
    keys = []
    if lit.any() or np.any(light == 1):
        keys.append(
            Patch(color="#f5b52e", label="Sunlit face or crest (solar centre visible)")
        )
    if missing.any() or np.any(light == -1):
        keys.append(Patch(color="#a6a6af", label="Solar visibility unresolved"))
    return keys


def draw_station_cuts(ridge, counts, campaign, scan):
    """Compare station impact radii at common limb angles on the selected clock."""
    heights = -np.asarray(campaign["sphere_height_km"])
    colours = station_colours(campaign)
    low, high = ridge.get_ylim()
    for site in campaign["stations"]:
        name = site["name"]
        if name == campaign["active_station"]:
            cut = np.zeros(len(scan))
        else:
            track = np.asarray(campaign["station_limb_tracks"][name])
            if track[-1, 1] < track[0, 1]:
                track = track[::-1]
            angles, ray_height = track[:, 1:].T
            if not np.all(np.diff(angles) > 0):
                continue
            cut = (
                np.interp(scan[:, 1], angles, ray_height, left=np.nan, right=np.nan)
                - heights
            )
            ridge.plot(scan[:, 0], cut, "--", linewidth=0.65, color=colours[name])
            shared = np.flatnonzero(np.isfinite(cut))
            if shared.size:
                counts.axhline(
                    cut[shared[0]],
                    linestyle="--",
                    linewidth=0.65,
                    color=colours[name],
                    zorder=1,
                )
        visible = np.flatnonzero((cut >= low) & (cut <= high))
        if visible.size:
            i = visible[-1]
            count = 2 * len(site["dark"]) - sum(site["clipped"])
            ridge.annotate(
                f"{name} · {count}",
                (scan[i, 0], cut[i]),
                xytext=(-2, 1),
                textcoords="offset points",
                ha="right",
                fontsize=8,
            )


def draw_limb(ridge, counts, timeline_axis, campaign, time, *, aligned_panel=None):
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
    depth = np.asarray(campaign.get("limb_depth_km", []))
    if field := campaign.get("crests"):
        extent = np.asarray(field["extent"]) * [1, 1, 0.001, 0.001]
        pixels = crest_pixels(field)
        cmap = None
        if "depth_unit" in field:
            cmap = depth_colormap()
            # Extend each sample's ink into adjacent empty pixels. Preserve
            # occupied pixels and use the earthward depth where marks overlap.
            ink = minimum_filter(
                np.where(np.isfinite(pixels), pixels, np.inf),
                footprint=[[0, 1, 0], [1, 1, 1], [0, 1, 0]],
            )
            pixels = np.where(np.isnan(pixels) & np.isfinite(ink), ink, pixels)
            # Symmetric hundreds of km keep the same scale for nearby stations.
            limit = max(
                100,
                100
                * np.ceil(
                    max(
                        np.max(np.abs(pixels[np.isfinite(pixels)]), initial=0),
                        np.max(np.abs(depth), initial=0),
                    )
                    / 100
                ),
            )
        else:
            # Saved predictions with the original categorical side raster.
            palette = np.array(
                [
                    [0, 0, 0, 0],
                    [144, 71, 34, 255],
                    [42, 94, 135, 255],
                    [78, 71, 99, 255],
                ],
                dtype=np.uint8,
            )
            pixels = palette[pixels]
            limit = 1
        image = ridge.imshow(
            pixels,
            cmap=cmap,
            vmin=-limit,
            vmax=limit,
            extent=extent,
            origin="lower",
            aspect="auto",
            interpolation="none",
            zorder=1.5,
            gid="terrain-crests",
        )
        if "depth_unit" in field:
            key = ridge.figure.colorbar(
                image,
                ax=[ridge, counts, timeline_axis],
                location="bottom",
                shrink=0.33,
                aspect=55,
                pad=0.022,
                ticks=[-limit, 0, limit],
            )
            key.set_ticklabels(
                [
                    f"{limit:g} km earthward",
                    "Lunar centre plane",
                    f"{limit:g} km starward",
                ]
            )
            key.ax.tick_params(length=2, labelsize=8, pad=2)
    if depth.size and field and "depth_unit" in field:
        # One colour per attained sample. Switch colours halfway between
        # times; interpolating depth would invent terrain between ridges.
        points = np.column_stack((trace_time, relief))
        colours = image.cmap(image.norm(depth), bytes=True)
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
                linewidths=0.75,
                gid="occulting-limb",
            )
        )
    else:
        ridge.plot(trace_time, relief, color="#202b30", linewidth=0.75)
    cut = campaign.get("stellar_cut")
    if cut:
        sigma = np.asarray(cut["sigma_m"]) / 1000
        ridge.fill_between(
            cut["time"],
            -sigma,
            sigma,
            color="#845e95",
            alpha=0.35,
            label="Stellar position ±1σ",
            zorder=3,
        )
    ray_colour = station_colours(campaign).get(campaign.get("active_station"), "0.25")
    ridge.axhline(0, color=ray_colour, linewidth=0.65, zorder=4)
    counts.axhline(0, color=ray_colour, linewidth=0.65)
    ridge.set_ylim(bottom=low, top=high)
    ridge.set_ylabel("Projected height above stellar ray (km)")
    if scale := campaign.get("height_arcsec_per_km"):
        angular_height_axis(ridge, scale, above="stellar ray")
    scan = np.asarray(campaign.get("axis_angle_track", [])).reshape(-1, 2)
    if len(scan) > 1 and (
        np.all(np.diff(scan[:, 1]) > 0) or np.all(np.diff(scan[:, 1]) < 0)
    ):
        sample_time, arc = (scan if scan[0, 1] < scan[-1, 1] else scan[::-1]).T
        ticks = MaxNLocator(nbins=6).tick_values(arc[0], arc[-1])
        ticks = ticks[(ticks >= arc[0]) & (ticks <= arc[-1])]
        ruler_panel = aligned_panel if aligned_panel is not None else ridge
        upper = ruler_panel.secondary_xaxis("top")
        tick_times = np.interp(ticks, arc, sample_time)
        upper.set_xticks(
            tick_times,
            labels=[f"{tick:g}" for tick in ticks],
        )
        upper.set_xlabel("Axis angle east of lunar north (°)")
        if aligned_panel is not None:
            for panel in (ridge, aligned_panel):
                panel.set_xticks(tick_times)
                panel.set_axisbelow(True)
                panel.grid(axis="x", linewidth=0.5, color="0.80")
        if campaign.get("station_limb_tracks"):
            draw_station_cuts(ridge, counts, campaign, scan)
        for value, tick in zip(ticks, upper.xaxis.get_major_ticks()):
            if value == 0:
                tick.label2.set_weight("bold")
                tick.tick2line.set_markersize(6)
    station = campaign.get("active_station")
    for site in campaign["stations"]:
        if site["name"] != station:
            continue
        for kind, sign in (("penetration", 1), ("clearance", -1)):
            if not site.get(kind + "_time"):
                continue
            mark_extremum(
                ridge,
                site[kind + "_time"],
                sign * np.asarray(site[kind + "_m"]) / 1000,
                kind,
            )
    sunlight = draw_sunlight(ridge, campaign, time, trace_time, relief)
    handles, _ = ridge.get_legend_handles_labels()
    if handles or sunlight:
        ridge.figure.legend(
            handles=[*handles, *sunlight],
            loc="outside lower center",
            ncols=4,
            frameon=False,
            fontsize="small",
        )
    ridge.spines[["top", "right"]].set_visible(False)
    if aligned_panel is None:
        reading_grid(ridge)


def draw_timeline(ax, ridge, campaign, time, reference):
    bounds = [time[0], time[-1]]
    labels = []
    colours = station_colours(campaign)
    recordings = campaign.get("inputs", {}).get("event", {}).get("observations", [])
    for site in campaign["stations"]:
        colour = colours[site["name"]]
        i = len(labels)
        labels.append(site["name"])
        if "window" in site:
            start, end = site["window"]
            bounds.extend((start, end))
            ax.hlines(i, start, end, color="#a6b0a7", linewidth=1)
            for clipped, x, marker in zip(site["clipped"], (start, end), ("<", ">")):
                if clipped:
                    ax.plot(x, i, marker, color=colour)
        intervals = [(a, b - a) for a, b in site["dark"]]
        ax.broken_barh(intervals, (i - 0.26, 0.52), facecolors=colour)
        if ridge is not None and site["name"] == campaign.get("active_station"):
            left, right = site.get("clipped", (False, False))
            contacts = np.ravel(site["dark"])
            for j in range(int(left), len(contacts) - int(right)):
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
        ylim=(-0.6, len(labels) - 0.4),
        xlim=(min(bounds), max(bounds)),
        ylabel="Station",
    )
    reading_grid(ax)
    ax.spines[["top", "right"]].set_visible(False)


def profile_figure(campaign, *, timeline=False, standalone=False):
    time, nominal = np.asarray(campaign["profile"], dtype=float).T
    if len(time) < 2 or not np.all(np.diff(time) > 0) or not np.isfinite(nominal).all():
        raise ValueError("expected finite profile offsets at increasing times")
    reference = datetime.fromisoformat(campaign["epoch"])
    if reference.utcoffset() is None:
        raise ValueError("the profile epoch needs a time zone")
    reference = reference.astimezone(UTC)
    clock = reference.replace(tzinfo=None).isoformat(sep=" ")
    time_label = f"Seconds from {clock} UTC" if standalone else "Time (s)"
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
            heights = [4.8, timeline_height]
            if synoptic:
                heights.insert(0, 3.2)
            figure.set_figheight(sum(heights) + 1.3)
            figure.get_layout_engine().set(h_pad=0.015, w_pad=0.015, hspace=0, wspace=0)
            grid = figure.add_gridspec(
                len(heights), 2, width_ratios=(1.15, 8), height_ratios=heights
            )
            ridge = figure.add_subplot(grid[-2, 1])
            ax = figure.add_subplot(
                grid[-1, :] if synoptic else grid[-1, 1],
                sharex=None if synoptic else ridge,
            )
            counts = figure.add_subplot(grid[-2, 0], sharey=ridge)
            aligned_panel = None
            if synoptic:
                panel = figure.add_subplot(grid[0, 1])
                clock = matched_angle_clock(campaign)
                draw_station_limb(panel, campaign, clock, inspect=not standalone)
                ridge.set_xlim(time[0], time[-1])
                if clock is not None:
                    aligned_panel = panel
                else:
                    panel.xaxis.tick_top()
                    panel.xaxis.set_label_position("top")
                    panel.set_xlabel(
                        "Axis angle east of lunar north (°, independent scale)"
                    )
            draw_limb(ridge, counts, ax, campaign, time, aligned_panel=aligned_panel)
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
            counts.set_xlim(left=0)
            counts.xaxis.set_major_locator(MaxNLocator(nbins=3, integer=True))
            counts.set(xlabel="Contacts", ylabel=ridge.get_ylabel())
            counts.xaxis.tick_top()
            counts.xaxis.set_label_position("top")
            ridge.set_ylabel("")
            ridge.tick_params(
                labelleft=False, labelbottom=synoptic and aligned_panel is None
            )
            if synoptic and aligned_panel is None:
                ridge.set_xlabel(f"Reception time at {campaign['active_station']} (s)")
            counts.spines[["bottom", "right"]].set_visible(False)
        else:
            ax = figure.subplots()
        draw_timeline(
            ax,
            None if standalone else ridge,
            campaign,
            time,
            reference,
        )
        if ridge is not None:
            ax.set_ylabel("")
        ax.set_xlabel("Reception time (s)" if not standalone else time_label)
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
    ax.spines[["top", "right"]].set_visible(False)
    if bands:
        counts.stairs(
            [n for _, _, n in bands],
            [bands[0][0], *[hi for _, hi, _ in bands]],
            orientation="horizontal",
            color="#647f79",
        )
    counts.set_xlabel("Contact count")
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
    ax.set_ylabel(offset_label)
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
