"""Choose an observing array and project its offsets onto geographic station positions."""

import numpy as np
from astropy import units as u
from astropy.time import Time

from .corridor import ground_point, mean_limit
from .geometry import location, pressure_ratio, propagated_star, shadow_track, unit
from .ground import instrument_height, instrument_offset
from .shadow import clearance
from .transect import interesting_span


def station_grid(profile, count, centre=None, spacing=None, minimum=None):
    if count < 1 or (spacing is not None and spacing <= 0):
        raise ValueError("station count and spacing must be positive")
    if centre is None or spacing is None:
        low, high, crossings = interesting_span(profile, minimum)
        if centre is None:
            centre = (low + high) / 2
        if spacing is None:
            spacing = (high - low) / count
        rule = f"Widest band with at least {crossings} nominal crossings: {low:.0f} to {high:.0f} m."
    else:
        rule = "Observer-selected centre and spacing."
    offsets = centre + spacing * (np.arange(count) - (count - 1) / 2)
    return offsets, rule


def transect_geometry(site, axis, centre, seconds, star, pressure_scale):
    times = centre + seconds * u.s
    track = shadow_track(site, times, star, pressure_scale=pressure_scale)
    across, _, _ = shadow_track(
        ground_point(site, axis, 1000), times, star, pressure_scale=pressure_scale
    )
    projected = track[0]
    scale = np.sum((across - projected) * unit(projected), axis=1)
    if np.min(scale) < 0.1:
        raise ValueError("transect projection is ill-conditioned")
    return times, track, scale


def array_sites(site, axis, offsets, event, ground):
    sites = []
    for i, offset in enumerate(offsets):
        point = ground_point(site, axis, offset)
        station = {
            "name": chr(65 + i) if i < 26 else str(i + 1),
            "latitude": point.lat.deg,
            "longitude": point.lon.deg,
        }
        sites.append(
            instrument_height(
                station, ground, event["reference"]["height"], instrument_offset(event)
            )
        )
    return sites


def propose_array(event, terrain, ground, settings):
    """Space the initial pins across the reference transect's multi-contact band."""
    epoch = Time(event["epoch"])
    star = propagated_star(event["star"], epoch)
    pressure = pressure_ratio(event)
    site, centre, axis = mean_limit(
        location(event.get("array_reference", event["reference"])),
        epoch,
        star,
        pressure_scale=pressure,
    )
    half = settings["half_window"]
    seconds = np.linspace(-half, half, int(np.ceil(2 * half / settings["step"])) + 1)
    _, track, scale = transect_geometry(site, axis, centre, seconds, star, pressure)
    offsets, _ = station_grid(
        -clearance(terrain, *track) / scale, event.get("station_count", 5)
    )
    return array_sites(site, axis, offsets, event, ground)
