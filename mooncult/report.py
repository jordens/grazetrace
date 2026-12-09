"""Render a prediction as a live station report or self-contained field sheet."""

import base64
import io
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode

import numpy as np
from astropy import units as u
from matplotlib import get_data_path

from .campaign import editable_project
from .comparison import comparison_figure, station_limb_figure
from .contact_table import contact_table
from .corridor import ground_point
from .geometry import fresnel_length, location, unit
from .landmarks import station_landmarks
from .profile import profile_figure
from .projects import project_stem
from .report_notes import (
    elevation_credits,
    model_sources,
    observing_summary,
    profile_caption,
)
from .roads import read_road_features, road_metadata
from .templating import render_page
from .transect import interesting_span, placement_limits


def placement_guide(campaign, axis, band):
    """Map the rendered offset scale to local ellipsoidal ground positions."""
    origin, positive = map(location, campaign["transect"])
    lat, lon = origin.lat.rad, origin.lon.rad
    up = np.array([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])
    delta = (positive.itrs.cartesian.xyz - origin.itrs.cartesian.xyz).to_value(u.m)
    across = unit(delta - up * (up @ delta))
    along = np.cross(up, across)
    frame = campaign.get("offset_reference", {})
    zero = frame.get("local_zero_m", 0)
    lo, hi = axis.get_xlim()
    offsets = np.unique([lo, hi, zero, *band, *np.arange(lo, hi, 1000)])
    if lo <= 0 <= hi:
        offsets = np.union1d(offsets, [0.0])
    extent = np.array([-5000, 0, 5000])
    local_offsets = (offsets - zero) / frame.get("offset_scale", 1)
    points = ground_point(origin, across, local_offsets)
    transect = np.column_stack((points.lat.deg, points.lon.deg)).tolist()
    parallels = []
    for site in campaign["stations"]:
        points = ground_point(location(site), along, extent)
        parallels.append(np.column_stack((points.lat.deg, points.lon.deg)).tolist())
    return {
        "origin": [frame["latitude"], frame["longitude"]]
        if frame
        else [origin.lat.deg, origin.lon.deg],
        "station_parallels": parallels,
        "offsets": offsets.tolist(),
        "points": transect,
        "band": list(band),
        "limits": list(axis.get_xlim()),
        "bounds": axis.get_position().extents.tolist(),
    }


def station_map_data(campaign, road_file, editable, guide, road_error, landmarks):
    layers, missing = landmarks
    sources = {credit for layer in layers.values() for credit in layer["sources"]}
    roads = None
    metadata = {}
    if road_file:
        try:
            roads, credits = read_road_features(road_file)
            sources.update(credits)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            road_error = f"Could not read {road_file.name} as an Overture road extract."
        else:
            metadata = road_metadata(road_file)
    plan = campaign.get("inputs", {}).get("event")
    if plan is not None:
        plan = dict(plan, timeline_epoch=campaign["epoch"])
    return {
        "epoch": campaign["epoch"],
        "stations": campaign["stations"],
        "active": campaign.get("active_station"),
        "transect": campaign.get("transect"),
        "guide": guide,
        "roads": roads,
        "road_extent": metadata.get("bbox"),
        "road_release": metadata.get("release"),
        "road_error": road_error,
        "landmarks": layers,
        "missing_landmarks": missing,
        "sources": sorted(s for s in sources if s.casefold() != "openstreetmap"),
        "editable": editable,
        "event": plan,
        "corridor": campaign.get("corridor"),
    }


def inline_svg(figure):
    """Keep the SVG element from Matplotlib's standalone XML document."""
    svg = io.StringIO()
    figure.savefig(svg, format="svg")
    markup = svg.getvalue()
    return markup[markup.index("<svg") :]


def aladin_chart_url(star):
    """Archival DSS2 field centred on the supplied ICRS catalogue position."""
    query = urlencode(
        {
            "target": f"{star['ra_deg']:.8f} {star['dec_deg']:+.8f}",
            "fov": "0.25",
            "survey": "CDS/P/DSS2/color",
        }
    )
    return "https://aladin.cds.unistra.fr/AladinLite/?" + query


def prediction_view(campaign, *, editable=False):
    active_station_name = campaign.get("active_station")
    navigation = []
    placement_view = None
    guide = None
    if "transect" in campaign:
        navigation.append(("sites", "Station map"))
    if (
        "transect" in campaign
        and "relief" in campaign
        and abs(campaign.get("offset_reference", {}).get("offset_scale", 1)) > 1e-12
    ):
        plot = profile_figure(campaign, placement_only=True)
        plot.set_dpi(125)
        offsets = np.asarray(campaign["profile"])[:, 1]
        width = ""
        band = ()
        if np.ptp(offsets) > 0:
            a, b, count = interesting_span(offsets)
            band = (a, b)
            plot.axes[0].axvspan(
                a, b, color="#476760", alpha=0.11, linewidth=0, zorder=0
            )
            width = f"The bold map segment spans {a:+.0f} to {b:+.0f} m, the widest band with at least {count} predicted contacts."
        if editable or not active_station_name:
            limits_note = ""
            if (active := campaign.get("active_station")) and len(offsets) == len(
                campaign["relief"]
            ):
                limits = placement_limits(
                    offsets,
                    origin=campaign.get("offset_reference", {}).get("local_zero_m", 0),
                )
                for offset, _ in limits:
                    plot.axes[0].axvline(
                        offset, linestyle=":", linewidth=1.1, color="#644858"
                    )
                if limits:
                    labels = ", ".join(
                        f"{offset:+.2g} m ({kind})"
                        if abs(offset) < 10
                        else f"{offset:+.0f} m ({kind})"
                        for offset, kind in limits
                    )
                    limits_note = f" Dotted lines mark the nearest changes for {active}: {labels}."
            placement = io.BytesIO()
            plot.savefig(placement, format="png", dpi=125)
            image = base64.b64encode(placement.getvalue()).decode("ascii")
            navigation.append(("placement", "Array placement"))
            placement_view = {
                "image": image,
                "axis": plot.axes[0].get_xlabel(),
                "note": limits_note,
                "width": width,
            }
        guide = placement_guide(campaign, plot.axes[0], band)
    prediction_title = (
        "Limb and station timeline" if "relief" in campaign else "Station timeline"
    )
    inputs = campaign.get("inputs", {})
    if inputs.get("event", {}).get("terrain", inputs.get("dem")) == "ldem_16.lbl":
        prediction_title += " · coarse terrain preview"
    navigation.append(("prediction", prediction_title))
    timeline = inline_svg(profile_figure(campaign, timeline=True))
    epoch = datetime.fromisoformat(campaign["epoch"]).astimezone(UTC)
    predicted = [site for site in campaign["stations"] if "dark" in site]
    table_sites = (
        [s for s in predicted if s["name"] == active_station_name]
        if active_station_name
        else predicted
    )
    light_time = campaign.get("circumstances", {}).get("light_time_s")
    contacts = contact_table(
        table_sites,
        active_station=active_station_name if "relief" in campaign else None,
        fresnel_length_m=fresnel_length(light_time) if light_time else None,
    )
    rings = []
    synoptic = None
    if campaign.get("station_limb_tracks"):
        navigation.append(("station-limb", "Stations on the lunar limb"))
        synoptic = inline_svg(station_limb_figure(campaign))
    if table_sites:
        navigation.append(("contacts", "Contact times"))
    terrain_clock = None
    if locator := campaign.get("lunar_map_png"):
        # Older embedded maps count seconds from the whole UTC second.
        if epoch.microsecond and "lunar_map_epoch" not in campaign:
            terrain_clock = epoch.strftime("%H:%M:%S")
        navigation.append(("lunar-terrain", "Lunar terrain"))
        coordinates = campaign.get("lunar_contact_latlon_deg", {})
        for key, (x, y) in campaign.get("lunar_contact_positions", {}).items():
            index = int(key)
            label = ""
            if key in coordinates:
                lat, lon = coordinates[key]
                kind = "R" if index % 2 else "D"
                label = (
                    f"{kind}{index // 2 + 1} crest · {abs(lat):.3f}°{'N' if lat >= 0 else 'S'}, "
                    f"{abs(lon):.3f}°{'E' if lon >= 0 else 'W'}"
                )
            rings.append(
                {
                    "index": index,
                    "label": label,
                    "left": f"{100 * x:.5f}%",
                    "bottom": f"{100 * y:.5f}%",
                }
            )
    comparison = None
    if profiles := campaign.get("observed_profiles"):
        navigation.append(("comparison", "Observed limb"))
        comparison = inline_svg(comparison_figure(profiles))
    navigation.append(("inputs", "Model and accuracy"))
    report_html = render_page(
        "report.html",
        placement=placement_view,
        editable=editable,
        station=active_station_name,
        title=prediction_title,
        timeline=timeline,
        synoptic=synoptic,
        caption=profile_caption(campaign),
        contacts=contacts,
        terrain_image=locator,
        terrain_clock=terrain_clock,
        rings=rings,
        comparison=comparison,
        sources=model_sources(campaign, table_sites),
        receipt={
            "inputs": {"event": editable_project(campaign)},
            "ray_model": campaign["ray_model"],
            "provenance": campaign["provenance"],
        }
        if campaign.get("provenance") and inputs.get("event")
        else None,
        receipt_name=project_stem(campaign) + "_prediction-inputs.json",
        elevation_credits=elevation_credits(campaign["stations"]),
    )
    return {
        "figure": report_html,
        "guide": guide,
        "navigation": render_page("navigation.html", sections=navigation),
        "note": observing_summary(campaign, table_sites, epoch),
        "title": campaign["title"],
        "stations": campaign["stations"],
        "event": campaign.get("inputs", {}).get("event"),
        "active": campaign.get("active_station"),
        "transect": campaign.get("transect"),
        "corridor": campaign.get("corridor"),
    }


def render_report(
    campaign,
    road_file=None,
    *,
    editable=False,
    road_error="",
    data_directory=None,
    desktop=None,
):
    directory = Path(__file__).parent
    notices = (
        "Copyright (c) 2026 Mooncult contributors\n\nLeaflet map software\n"
        + (directory / "vendor/leaflet/LICENSE").read_text(encoding="utf-8")
        + "\n\nFigure lettering · DejaVu Sans\n"
        + (Path(get_data_path()) / "fonts/ttf/LICENSE_DEJAVU").read_text(
            encoding="utf-8"
        )
    )
    view = prediction_view(campaign, editable=editable)
    catalogue = (view["event"] or {}).get("star", {})
    chart = (
        aladin_chart_url(catalogue)
        if "ra_deg" in catalogue and "dec_deg" in catalogue
        else None
    )
    title = view["title"]
    if not editable and view["active"] is not None:
        title = f"Station {view['active']} field sheet · {title}"
    landmarks = (
        station_landmarks(campaign["stations"], data_directory, download=not editable)
        if data_directory is not None and "transect" in campaign
        else ({}, [])
    )
    map_data = (
        station_map_data(
            campaign, road_file, editable, view["guide"], road_error, landmarks
        )
        if "transect" in campaign
        else None
    )
    return render_page(
        "sheet.html",
        title=title,
        view=view,
        notices=notices,
        map_data=map_data,
        chart=chart,
        editable=editable,
        standalone=not editable,
        desktop=desktop,
    )
