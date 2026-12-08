"""Sample the local surface along the star's bearing at a station."""

import hashlib
from functools import lru_cache
from pathlib import Path
from warnings import warn

import numpy as np
from astropy import units as u
from astropy.coordinates import EarthLocation
from astropy.time import Time
from rasterio.errors import RasterioIOError

from .geometry import target_pointing


@lru_cache(maxsize=128)
def sightline(coords, centre, half_window, star, surfaces):
    site = EarthLocation.from_geodetic(*coords[:2], coords[2] * u.m)
    epochs = Time(centre) + np.array([-half_window, 0, half_window]) * u.s
    sky = target_pointing(site, epochs, np.asarray(star))
    az = sky.az.rad
    lon, lat = site.lon.rad, site.lat.rad
    east = np.array([-np.sin(lon), np.cos(lon), 0])
    north = np.array(
        [-np.cos(lon) * np.sin(lat), -np.sin(lon) * np.sin(lat), np.cos(lat)]
    )
    direction = np.cos(az)[:, None] * north + np.sin(az)[:, None] * east
    distance = np.arange(5, 201)
    origin = site.get_itrs().cartesian.xyz.to_value(u.m)
    tangent = origin + distance[:, None] * direction[:, None, :]
    footprint = EarthLocation.from_geocentric(*np.moveaxis(tangent, -1, 0), unit=u.m)
    result = {
        "azimuth": sky.az.deg.tolist(),
        "altitude": sky.alt.deg.tolist(),
        "end": [footprint.lat.deg[1, -1], footprint.lon.deg[1, -1]],
    }
    xy = np.column_stack((footprint.lon.deg.ravel(), footprint.lat.deg.ravel()))
    for surface in surfaces:
        left, bottom, right, top = surface.bounds
        if not (
            left <= xy[:, 0].min()
            and xy[:, 0].max() < right
            and bottom < xy[:, 1].min()
            and xy[:, 1].max() <= top
        ):
            continue
        try:
            heights = np.ma.concatenate(
                list(surface.sample(xy, indexes=1, masked=True))
            )
        except RasterioIOError as error:
            warn(f"Skipping {surface.name}: {error}", stacklevel=2)
            continue
        if heights.mask.any() or not np.isfinite(heights).all():
            continue
        rise = heights.data.reshape(footprint.shape) - footprint.height.to_value(u.m)
        angle = np.degrees(np.arctan2(rise, distance))
        margin = sky.alt.deg[:, None] - angle
        i, j = np.unravel_index(np.argmin(margin), margin.shape)
        result["surface"] = {
            "angle": float(angle[i, j]),
            "distance": int(distance[j]),
            "margin": float(margin[i, j]),
            "point": [footprint.lat.deg[i, j], footprint.lon.deg[i, j]],
            "source": surface.tags().get("SOURCE", Path(surface.name).name),
            "file": Path(surface.name).name,
            "sample_sha256": hashlib.sha256(
                heights.data.astype("<f8").tobytes()
            ).hexdigest(),
        }
        break
    return result
