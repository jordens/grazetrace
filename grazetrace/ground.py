"""Optional local ellipsoidal ground heights for newly placed instruments."""

import json
import os
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
from http.client import HTTPException
from math import floor, isfinite
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from warnings import warn

import numpy as np
import rasterio
from rasterio.windows import Window

from .fetch import DownloadError, fetch

GERMAN_POINT = "https://api.hoehendaten.de:14444/v1/point"
OPEN_METEO = "https://api.open-meteo.com/v1/elevation"
GCG = "de_bkg_gcg2016.tif"
GCG_SOURCE = {
    "https://cdn.proj.org/"
    + GCG: "598f18324dea7f8e72421d18add7ac6228259adf91eeb335cc9c27d98484f7ac"
}

GLO90_NOTICE = (
    "Produced using Copernicus WorldDEM™-90 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH "
    "2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved. "
    "The organisations in charge of the Copernicus programme by law or by delegation do not incur any "
    "liability for any use of the Copernicus WorldDEM™-90."
)


class HeightUnavailable(ValueError):
    """The placed instrument needs an explicit ellipsoidal height."""


def elevation_accuracy(source):
    """Published vertical accuracy of the elevation product."""
    if source == "Copernicus GLO-90" or (source or "").startswith(
        "Copernicus GLO-90 surface estimate ("
    ):
        return "Absolute surface-height accuracy <4 m (90% linear error)."
    if (source or "").startswith("GeoBasis-DE / LGB DGM1"):
        return "LGB specifies ground-height accuracy of ±0.3 m."
    return None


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


def station_aperture(site, rasters, default_source):
    """Instrument position and its height above mapped ground, where available."""
    record = {key: site[key] for key in ("name", "latitude", "longitude", "height")}
    source = site.get("height_source", default_source)
    sample = site.get("mapped_surface") or ground_sample(site, rasters)
    if sample:
        surface = surface_record(sample)
        record["mapped_surface"] = surface
        if source == sample.get("source"):
            source = surface["source"]
        if source != "reference" and surface.get("kind") == "ground":
            record["height_above_ground_m"] = record["height"] - surface["height"]
    record["height_source"] = source
    return record


def ground_sample(site, rasters):
    lon, lat = site["longitude"], site["latitude"]
    for raster in rasters:
        left, bottom, right, top = raster.bounds
        if left <= lon < right and bottom < lat <= top:
            sample = next(raster.sample([(lon, lat)], masked=True))[0]
            if not np.ma.is_masked(sample) and isfinite(sample):
                tags = raster.tags()
                path = Path(raster.name)
                record = surface_record(
                    {
                        "height": round(float(sample), 1),
                        "source": tags.get("SOURCE", path.name),
                        "file": path.name,
                        "kind": "ground",
                    }
                )
                record["dataset"] = tags.get("DATASET", record["dataset"])
                for tag, key in (
                    ("SOURCE_URL", "url"),
                    ("GEOID", "geoid"),
                    ("EDITION", "edition"),
                ):
                    if tag in tags:
                        record[key] = tags[tag]
                return record
    return None


def surface_record(surface):
    """Read current sample metadata and the two early free-text dataset credits."""
    if "dataset" in surface:
        return surface
    source = surface.get("source", "")
    if source.startswith("Copernicus GLO-90 surface estimate ("):
        tile = source.split("(", 1)[1].split(")", 1)[0]
        return dict(
            surface,
            source="Copernicus GLO-90",
            dataset="GLO-90",
            kind="surface",
            file=tile + ".tif",
            geoid="us_nga_egm08_25.tif",
        )
    if source.startswith("GeoBasis-DE / LGB DGM1"):
        return dict(surface, dataset="DGM1", kind="ground")
    if filename := surface.get("file"):
        return dict(surface, dataset=Path(filename).stem.removesuffix("-ground"))
    return surface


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


def instrument_height(site, rasters, fallback, offset, directory=None):
    if "height" in site:
        return site
    sample = site.get("mapped_surface") or ground_sample(site, rasters)
    if sample is None and directory is not None:
        try:
            sample = lookup_surface(site, directory)
        except (rasterio.errors.RasterioIOError, ValueError) as error:
            if not fallback:
                raise HeightUnavailable(
                    "Terrain height unavailable at the placed station."
                ) from error
    if sample:
        return dict(
            site,
            height=sample["height"] + offset,
            height_source=sample["source"],
            mapped_surface=sample,
        )
    return dict(site, height=fallback, height_source="reference")


def validate_instrument(site):
    for key, bound in (("latitude", 90), ("longitude", 180)):
        if not -bound <= site[key] <= bound:
            raise ValueError(f"{key} outside geographic range")
    if not isfinite(site["height"]):
        raise ValueError("enter a finite ellipsoidal instrument height")


def resolve_stations(event, sites, ground, directory=None):
    """Resolve aperture heights and select the named station or middle array entry."""
    if not 1 <= len(sites) <= 64:
        raise ValueError("select between one and 64 stations")
    named = {}
    for site in sites:
        site = instrument_height(
            site,
            ground,
            event["reference"]["height"],
            event["instrument_offset_m"],
            directory,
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


def glo90_tile(lat, lon):
    """Tile containing the nearest native sample and its unwrapped query longitude."""
    # GLO-90 COG tiles own their north and west sample centres. Longitude
    # spacing widens in six latitude bands on the published native grid.
    south = max(-90, (floor(lat * 1200 + 0.5) - 1) // 1200)
    band = np.searchsorted([50, 60, 70, 80, 85], abs(south + 0.5))
    columns = (1200, 800, 600, 400, 240, 120)[band]
    west = (floor(lon + 0.5 / columns) + 180) % 360 - 180
    tile_lon = west + (lon - west + 180) % 360 - 180
    tile = (
        f"Copernicus_DSM_COG_30_{'N' if south >= 0 else 'S'}{abs(south):02}_00_"
        f"{'E' if west >= 0 else 'W'}{abs(west):03}_00_DEM"
    )
    return tile, tile_lon


def global_surface(site, directory, *, mode="point"):
    """Ellipsoidal surface height (m) and attribution from GLO-90 and EGM2008."""
    lat, lon = site["latitude"], site["longitude"]
    tile, tile_lon = glo90_tile(lat, lon)
    geoid = "us_nga_egm08_25.tif"
    tile_url = f"https://copernicus-dem-90m.s3.amazonaws.com/{tile}/{tile}.tif"

    tile_path = directory / (tile + ".tif")
    grid_path = directory / geoid
    # Local rasters are prepared coverage. Remote range reads never populate
    # this directory. The project saves the adopted station sample.
    missing = [p for p in (tile_path, grid_path) if not p.is_file()]
    if mode == "offline" and missing:
        raise HeightUnavailable(
            "Offline station height needs " + ", ".join(p.name for p in missing)
        )
    dem_source = tile_url if tile_path in missing else tile_path
    grid_source = "https://cdn.proj.org/" + geoid if grid_path in missing else grid_path
    metadata = {"file": tile_path.name, "url": tile_url}
    surface = None
    if mode == "point" and tile_path in missing:
        query = OPEN_METEO + "?" + urlencode({"latitude": lat, "longitude": lon})
        try:
            with urlopen(query, timeout=5) as response:
                (value,) = json.load(response)["elevation"]
            if type(value) in (float, int) and isfinite(value):
                surface = value
                metadata = {"provider": "Open-Meteo", "edition": "2021", "url": query}
        except (OSError, HTTPException, ValueError, TypeError, KeyError):
            pass
    with rasterio.Env(
        GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
        GDAL_HTTP_CONNECTTIMEOUT="5",
        GDAL_HTTP_TIMEOUT="15",
    ):
        if surface is None:
            with rasterio.open(dem_source) as dem:
                row, col = dem.index(tile_lon, lat)
                row = int(np.clip(row, 0, dem.height - 1))
                col = int(np.clip(col, 0, dem.width - 1))
                surface = dem.read(1, window=Window(col, row, 1, 1), masked=True)[0, 0]
        with rasterio.open(grid_source) as grid:
            undulation = geoid_undulation(grid, lon, lat)
    value = surface + undulation
    if np.ma.is_masked(value) or not np.isfinite(value):
        raise ValueError("No valid global surface height at this station.")
    return {
        "height": round(float(value), 1),
        "source": "Copernicus GLO-90",
        "dataset": "GLO-90",
        "kind": "surface",
        **metadata,
        "geoid": geoid,
        "sampled_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "orthometric_height_m": float(surface),
        "geoid_undulation_m": float(undulation),
    }


def lookup_surface(site, directory):
    lon, lat = site["longitude"], site["latitude"]
    mode = os.environ.get("GRAZETRACE_ELEVATION", "point")
    if mode not in ("point", "direct", "offline"):
        raise RuntimeError("GRAZETRACE_ELEVATION must be point, direct or offline")
    # Coarse geographic extent; the provider decides actual survey coverage.
    if mode != "offline" and 5.8 <= lon <= 15.1 and 47.2 <= lat <= 55.1:
        try:
            sample = german_ground(lon, lat, directory)
        except (OSError, HTTPException, ValueError, KeyError, TypeError, DownloadError):
            sample = None
        if sample:
            return sample
    return global_surface(site, directory, mode=mode)


def german_ground(lon, lat, directory):
    # PointRequest specifies geographic degrees and DHHN2016 normal heights.
    payload = {
        "Type": "PointRequest",
        "ID": "Grazetrace",
        "Attributes": {"Longitude": lon, "Latitude": lat},
    }
    request = Request(
        GERMAN_POINT,
        json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    with urlopen(request, timeout=5) as response:
        attributes = json.load(response)["Attributes"]
    if attributes["IsError"] or (attributes["Longitude"], attributes["Latitude"]) != (
        lon,
        lat,
    ):
        return None
    normal = attributes["Elevation"]
    if not isfinite(normal):
        return None
    fetch(directory, files=GCG_SOURCE)
    with rasterio.open(directory / GCG) as grid:
        anomaly = geoid_undulation(grid, lon, lat)
    if np.ma.is_masked(anomaly) or not np.isfinite(anomaly):
        return None
    return {
        "height": normal + float(anomaly),
        "dataset": "DGM1",
        "kind": "ground",
        "url": GERMAN_POINT,
        "source": f"{attributes['Attribution']} · BKG GCG2016 (CC BY 4.0)",
        "edition": attributes["Actuality"],
        "origin": attributes["Origin"],
        "tile": attributes["TileIndex"],
        "normal_height": normal,
        "height_anomaly": float(anomaly),
        "geoid": GCG,
    }


def estimate_station_height(site, rasters, directory, offset):
    """Set the aperture to the mapped ellipsoidal surface plus the instrument offset."""
    sample = (
        ground_sample(site, rasters)
        or site.get("mapped_surface")
        or lookup_surface(site, directory)
    )
    return dict(
        site,
        mapped_surface=sample,
        height=sample["height"] + offset,
        height_source=sample["source"],
    )
