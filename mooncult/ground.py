"""Optional local ellipsoidal ground heights for newly placed instruments."""

from contextlib import ExitStack, contextmanager
from math import ceil, floor, isfinite
from pathlib import Path
from warnings import warn

import numpy as np
import rasterio
from rasterio.windows import Window

GLO90_NOTICE = (
    "Produced using Copernicus WorldDEM™-90 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH "
    "2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved. "
    "The organisations in charge of the Copernicus programme by law or by delegation do not incur any "
    "liability for any use of the Copernicus WorldDEM™-90."
)


def deployment_rasters(rasters, plan, kind):
    """Prefer the deployment's named survey; otherwise use local coverage."""
    name = plan.get("scouting", {}).get(kind)
    if name is None:
        return rasters
    names = [name] if isinstance(name, str) else name
    by_name = {Path(r.name).name: r for r in rasters}
    return [by_name[n] for n in names if n in by_name]


@contextmanager
def height_rasters(directory, kind):
    with ExitStack() as stack:
        maps = []
        for path in sorted(directory.glob(f"*-{kind}.tif")):
            try:
                ground = stack.enter_context(rasterio.open(path))
            except rasterio.errors.RasterioIOError as error:
                warn(f"Skipping {path}: {error}", stacklevel=2)
                continue
            if ground.crs is None or ground.crs.to_epsg() != 4979:
                warn(
                    f"Skipping {path}: supply WGS84 ellipsoidal heights (EPSG:4979).",
                    stacklevel=2,
                )
                continue
            maps.append(ground)
        # All accepted rasters use the same geographic CRS. At any one station
        # angular cell area ranks their ground footprints in the same order.
        yield sorted(maps, key=lambda r: abs(r.transform.determinant))


def ground_sample(site, rasters):
    lon, lat = site["longitude"], site["latitude"]
    for raster in rasters:
        left, bottom, right, top = raster.bounds
        if left <= lon < right and bottom < lat <= top:
            sample = next(raster.sample([(lon, lat)], masked=True))[0]
            if not np.ma.is_masked(sample) and isfinite(sample):
                return round(float(sample), 1), raster.tags().get("SOURCE", Path(raster.name).name)
    return None


def instrument_offset(event):
    offset = event.get("instrument_offset_m", 1.0)
    if (
        not isinstance(offset, (int, float))
        or isinstance(offset, bool)
        or not isfinite(offset)
        or offset < 0
    ):
        raise ValueError(
            "instrument_offset_m must be a nonnegative finite height in metres"
        )
    return offset


def instrument_height(site, rasters, fallback, offset):
    if "height" in site:
        return site
    if sample := ground_sample(site, rasters):
        return dict(site, height=sample[0] + offset, height_source=sample[1])
    return dict(site, height=fallback, height_source="reference")


def validate_instrument(site):
    for key, bound in (("latitude", 90), ("longitude", 180)):
        if not -bound <= site[key] <= bound:
            raise ValueError(f"{key} outside geographic range")
    if not isfinite(site["height"]):
        raise ValueError("enter a finite ellipsoidal instrument height")


def resolve_stations(event, sites, ground):
    """Resolve aperture heights and select the named station or middle array entry."""
    if not 1 <= len(sites) <= 64:
        raise ValueError("select between one and 64 stations")
    named = {}
    for site in sites:
        site = instrument_height(
            site, ground, event["reference"]["height"], event["instrument_offset_m"]
        )
        validate_instrument(site)
        name = site.get("name")
        if not isinstance(name, str) or not name.strip() or name in named:
            raise ValueError("assign each station a distinct name")
        named[name] = site
    resolved = list(named.values())
    name = event.get("active_station", resolved[len(resolved) // 2]["name"])
    if name not in named:
        raise ValueError(f"unknown active station {name!r}")
    return resolved, named[name]


def geoid_undulation(grid, lon, lat):
    """Bilinear geoid height in metres on a global geographic grid of pixel centres."""
    x = (lon - grid.transform.c) / grid.transform.a
    y = (lat - grid.transform.f) / grid.transform.e
    x = (x - 0.5) % grid.width
    y = float(np.clip(y - 0.5, 0, grid.height - 1))
    c, r = floor(x), floor(y)

    def column(index):
        values = grid.read(
            1,
            window=Window(index % grid.width, r, 1, min(2, grid.height - r)),
            masked=True,
        )[:, 0]
        return (1 - (y - r)) * values[0] + (y - r) * values[-1]

    return (1 - (x - c)) * column(c) + (x - c) * column(c + 1)


def global_surface(site, directory):
    """Ellipsoidal surface height (m) and attribution from GLO-90 and EGM2008."""
    lat, lon = site["latitude"], (site["longitude"] + 180) % 360 - 180
    south = max(-90, ceil(round(lat * 1200) / 1200) - 1)
    west = floor(lon)
    tile = (
        f"Copernicus_DSM_COG_30_{'N' if south >= 0 else 'S'}{abs(south):02}_00_"
        f"{'E' if west >= 0 else 'W'}{abs(west):03}_00_DEM"
    )
    geoid = "us_nga_egm08_25.tif"

    def source(name, url):
        path = directory / name
        return path if path.is_file() else url

    with rasterio.Env(
        GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
        GDAL_HTTP_CONNECTTIMEOUT="5",
        GDAL_HTTP_TIMEOUT="15",
    ):
        with rasterio.open(
            source(
                tile + ".tif",
                f"https://copernicus-dem-90m.s3.amazonaws.com/{tile}/{tile}.tif",
            )
        ) as dem:
            row, col = dem.index(lon, lat)
            row = int(np.clip(row, 0, dem.height - 1))
            col = int(np.clip(col, 0, dem.width - 1))
            surface = dem.read(1, window=Window(col, row, 1, 1), masked=True)[0, 0]
        with rasterio.open(source(geoid, "https://cdn.proj.org/" + geoid)) as grid:
            undulation = geoid_undulation(grid, lon, lat)
    value = surface + undulation
    if np.ma.is_masked(value) or not np.isfinite(value):
        raise ValueError("No valid global surface height at this station.")
    source_name = (
        f"Copernicus GLO-90 surface estimate ({tile}) with NGA EGM2008. {GLO90_NOTICE}"
    )
    return round(float(value), 1), source_name


def estimate_station_height(site, rasters, directory, offset):
    """Look up the mapped surface; replace an aperture height only if provisional."""
    height, source = ground_sample(site, rasters) or global_surface(site, directory)
    result = dict(site, mapped_surface={"height": height, "source": source})
    if "height" not in site or site.get("height_source") == "reference":
        result.update(height=height + offset, height_source=source)
    return result
