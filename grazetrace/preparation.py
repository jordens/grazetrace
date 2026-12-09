"""Regional scouting geometry and on-demand native LOLA crop acquisition."""

import numpy as np
import rasterio
from astropy import units as u
from astropy.time import Time
from rasterio.coords import BoundingBox
from rasterio.windows import from_bounds

from .campaign import editable_project, load_campaign, sampling_settings
from .corridor import closest_approach, mean_limit, smooth_track
from .fetch import KERNELS, astronomy_inputs, digest, fetch, verify_astronomy
from .geometry import (
    location,
    pressure_ratio,
    propagated_star,
    shadow_track,
    target_pointing,
)
from .polar_cache import (
    cached_crops,
    contains,
    native_grid,
    polar_crop,
    restore_crop,
    write_window,
)
from .shadow import depth_meridians
from .terrain import (
    POLAR_SOURCES,
    PolarLola,
    adjusted_product,
    polar_coordinates,
    terrain_checksums,
)

STRETCH_SECONDS = 5


def track_preview(event):
    pressure_scale = pressure_ratio(event)
    epoch = Time(event["epoch"])
    star = propagated_star(event["star"], epoch)
    site, centre, _ = mean_limit(
        location(event["reference"]), epoch, star, pressure_scale=pressure_scale
    )
    # Near the horizon a visible branch can end inside the regional window.
    for span in (150, 75, 30, 10):
        times = centre + np.linspace(-span, span, 101) * u.s
        try:
            track = smooth_track(site, times, star, pressure_scale=pressure_scale)
        except (ValueError, np.linalg.LinAlgError):
            continue
        pointing = target_pointing(track, times, star)
        return [
            [p.lat.deg, p.lon.deg, t.utc.unix, sky.alt.deg, sky.az.deg]
            for p, t, sky in zip(track, times, pointing, strict=True)
            if sky.alt.deg > 0
        ]
    raise ValueError("Could not trace the regional mean limb near this reference.")


def scan_meridians(event):
    """Sample the body-fixed scan through the station or scout windows."""
    pressure_scale = pressure_ratio(event)
    epoch = Time(event["epoch"])
    star = propagated_star(event["star"], epoch)
    half = sampling_settings(event)["half_window"] + 15
    # R_max cos(beta) must reach the tangent radius. 1720 km is below
    # the lunar terrain radii; extra map margin covers stations and interpolation.
    sites = []
    if "array_reference" in event or not event.get("stations"):
        site, centre, _ = mean_limit(
            location(event.get("array_reference", event["reference"])),
            epoch,
            star,
            pressure_scale=pressure_scale,
        )
        times = centre + np.linspace(-STRETCH_SECONDS, STRETCH_SECONDS, 7) * u.s
        sites.extend(
            zip(
                smooth_track(site, times, star, pressure_scale=pressure_scale),
                times,
                strict=True,
            )
        )
    for station in event.get("stations", []):
        point = location(
            dict(station, height=station.get("height", event["reference"]["height"]))
        )
        sites.append(
            (point, closest_approach(point, epoch, star, pressure_scale=pressure_scale))
        )
    windows = [
        (point, instant - half * u.s, instant + half * u.s) for point, instant in sites
    ]
    return window_meridians(windows, star, pressure_scale)


def window_meridians(windows, star, pressure_scale=1.0):
    """Lunar meridians covering each (aperture, start UTC, end UTC) window."""
    scans = []
    for point, start, end in windows:
        duration = (end - start).to_value(u.s)
        times = start + np.linspace(0, duration, int(np.ceil(duration / 4)) + 1) * u.s
        scans.append(depth_meridians(*shadow_track(point, times, star, pressure_scale)))
    return np.concatenate(scans, axis=1)


def map_bounds(points, pole):
    if np.min(pole * points[:, 2]) < np.sin(np.deg2rad(60)):
        return None
    xy = 2 * PolarLola.reference * polar_coordinates(points, pole)
    # Snap to native-cell multiples so overlapping crops share samples.
    left, bottom = 6000 * np.floor((xy.min(axis=0) - 6000) / 6000)
    right, top = 6000 * np.ceil((xy.max(axis=0) + 6000) / 6000)
    return BoundingBox(left, bottom, right, top)


def depth_window(radial, ray, pole, lower_radius):
    beta = np.linspace(-1, 1, 43) * np.arccos(lower_radius / PolarLola.outer_radius)
    points = (
        radial[:, None] * np.cos(beta)[:, None] + ray[:, None] * np.sin(beta)[:, None]
    )
    return map_bounds(points.reshape(-1, 3), pole)


def terrain_depth_window(src, tangent, radial, ray, pole):
    """Bound contributing depths by the lowest DEM node around the tangent."""
    window = from_bounds(*tangent, src.transform).round_offsets().round_lengths()
    heights = src.read(1, window=window, masked=True)
    if heights.mask.any() or not np.isfinite(heights).all():
        return None
    return depth_window(radial, ray, pole, PolarLola.reference + float(heights.min()))


def margin_crop(directory, tangent, radial, ray, pole):
    # Near the survey edge, the generic depth bound crosses 60°. Read only
    # the tangent window first; its elevations can establish a tighter bound.
    probe = polar_crop(directory, tangent, pole)
    with rasterio.open(directory / probe) as src:
        needed = terrain_depth_window(src, tangent, radial, ray, pole)
    if needed is None:
        return None
    name = polar_crop(directory, needed, pole)
    # The source may have changed between acquisition of the two windows.
    with rasterio.open(directory / name) as src:
        verified = terrain_depth_window(src, tangent, radial, ray, pole)
        if verified is not None and contains(src.bounds, verified):
            return name
    raise ValueError(
        "The acquired terrain does not cover the depth band implied by its own elevations."
    )


def scan_terrain(directory, radial, ray, *, offline=False):
    pole = 1 if radial[0, 2] > 0 else -1
    tangent = map_bounds(radial, pole)
    if tangent is not None:
        outer = depth_window(radial, ray, pole, 1720000)
        for name in cached_crops(directory, tangent, pole):
            with rasterio.open(directory / name) as src:
                if outer is not None and contains(src.bounds, outer):
                    return name
                needed = terrain_depth_window(src, tangent, radial, ray, pole)
                if needed is not None and contains(src.bounds, needed):
                    return name
        if not offline:
            if outer is not None:
                return polar_crop(directory, outer, pole)
            if name := margin_crop(directory, tangent, radial, ray, pole):
                return name
    return None if offline else "ldem_16.lbl"


def extend_terrain(directory, event):
    """Cover the full geometric search band after a moved pin exceeds a crop."""
    radial, ray = scan_meridians(event)
    pole = 1 if radial[0, 2] > 0 else -1
    bounds = depth_window(radial, ray, pole, 1720000)
    if bounds is not None:
        return polar_crop(directory, bounds, pole)
    tangent = map_bounds(radial, pole)
    if tangent is not None and (
        name := margin_crop(directory, tangent, radial, ray, pole)
    ):
        return name
    raise ValueError(
        "The moved array exceeds polar coverage. Scout a new stretch with the global terrain."
    )


def resolve_terrain(directory, event):
    """Select and prepare the event raster. Automatic selection needs loaded kernels."""
    name = event.get("terrain")
    if name in (None, "auto"):
        name = scan_terrain(directory, *scan_meridians(event))
    return terrain_file(directory, name, event.get("terrain_sha256")).name


def terrain_file(directory, name, expected=None):
    """Resolve a local model or reacquire its saved public inputs."""
    if name == "ldem_16.lbl" and (
        missing := [f for f in (name, "ldem_16.img") if not (directory / f).is_file()]
    ):
        fetch(directory, missing)
    path = directory / name
    if (
        path.name == name
        and path.suffix.lower() in {".lbl", ".tif", ".tiff"}
        and path.resolve().parent == directory.resolve()
    ):
        if not path.is_file() and expected and name in expected:
            restore_crop(path, expected[name])
        if path.is_file():
            return path
    raise ValueError(f"Restore the named lunar terrain {name!r} in {directory}.")


def prepare_event(directory, path, *, height_errors=False):
    """Warm the prediction cache without running a station prediction."""
    import spiceypy as spice
    from astropy.utils import iers

    event = editable_project(load_campaign(path))
    verify_astronomy(event, astronomy_inputs(directory))
    with (
        iers.conf.set_temp("auto_download", False),
        spice.KernelPool([str(directory / k) for k in KERNELS]),
    ):
        name = resolve_terrain(directory, event)
    terrain = directory / name
    expected = event.get("terrain_sha256")
    if expected is not None and terrain_checksums(terrain) != expected:
        raise ValueError("The lunar terrain differs from the saved plan.")
    if height_errors or event.get("terrain_error_sha256"):
        with rasterio.open(terrain) as src:
            pole = next((p for p in PolarLola.projections if native_grid(src, p)), None)
            if pole is None or not adjusted_product(src, pole):
                raise ValueError("Height errors require a native adjusted polar grid.")
            url = POLAR_SOURCES[pole]
            bounds = src.bounds
        companion = terrain.with_suffix(".errors.tif")
        error_url = url.replace("_ADJ.TIF", "_ADJ_ERR.TIF")
        parent = directory / error_url.rsplit("/", 1)[1]
        if expected := event.get("terrain_error_sha256"):
            existing = companion if companion.is_file() else parent
            if not existing.is_file() or digest(existing) != expected:
                raise ValueError(
                    f"Restore the height-error grid with SHA-256 {expected} for this saved plan."
                )
        elif not companion.is_file():
            if parent.is_file():
                with rasterio.open(parent) as src:
                    if native_grid(src, pole) and contains(src.bounds, bounds):
                        return terrain
            write_window(companion, bounds, pole, error_url)
    return terrain
