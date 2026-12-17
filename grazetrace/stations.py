"""Choose an observing array and project its offsets onto geographic station positions."""

import numpy as np
from astropy.time import Time

from .campaign import station_code
from .corridor import ground_point, mean_limit, transect_geometry
from .geometry import geodetic_coordinates, location, pressure_ratio, propagated_star
from .ground import instrument_height, instrument_offset
from .shadow import clearance
from .station_prediction import closest_ray_height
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


def array_sites(site, axis, offsets, event, ground, star, directory=None):
    sites = []
    pressure = pressure_ratio(event)
    for offset in offsets:
        point = ground_point(site, axis, offset)
        station = {
            "latitude": point.lat.deg,
            "longitude": point.lon.deg,
        }
        sites.append(
            instrument_height(
                station,
                ground,
                event["reference"]["height"],
                instrument_offset(event),
                directory,
            )
        )
    sites.sort(
        key=lambda s: closest_ray_height(
            geodetic_coordinates(s),
            tuple(star),
            event["epoch"],
            pressure,
        ),
        reverse=True,
    )
    for i, station in enumerate(sites):
        station["name"] = station_code(i)
    return sites


def propose_array(event, terrain, ground, settings, directory=None):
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
    _, track, scale, _ = transect_geometry(site, axis, centre, seconds, star, pressure)
    offsets, _ = station_grid(
        -clearance(terrain, *track) / scale, event.get("station_count", 5)
    )
    return array_sites(site, axis, offsets, event, ground, star, directory)
