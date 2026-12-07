"""Prepare a nominal terrain transect for an event near a known grazing limit."""

import argparse
import json
from importlib.metadata import version
from pathlib import Path

import numpy as np
import rasterio
import spiceypy as spice
from astropy import units as u
from astropy.time import Time
from astropy.utils import iers

from .astrometry import contact_modes, cut_errors
from .campaign import event_definition, load_campaign, sampling_settings
from .comparison import observed_profiles
from .corridor import closest_approach, ground_point, mean_limit, planning_corridor
from .crests import crest_raster
from .fetch import (
    KERNELS,
    astronomy_inputs,
    default_data_directory,
    digest,
    verify_astronomy,
)
from .geometry import (
    REFERENCE_KM,
    ground_transect,
    location,
    observing_circumstances,
    pressure_ratio,
    propagated_star,
    shadow_track,
    target_pointing,
    unit,
)
from .ground import (
    deployment_rasters,
    ground_sample,
    height_rasters,
    instrument_offset,
    resolve_stations,
)
from .lighting import skyline_illumination
from .lunar_map import lunar_map
from .preparation import resolve_terrain
from .shadow import (
    clearance,
    contact_height_response,
    depth_meridians,
    interval_extrema,
)
from .sightline import sightline
from .station_prediction import (
    fresnel_times,
    station_contacts,  # noqa: F401 - existing batch-script import
    station_epoch,
    station_solution,
    terrain_contact_errors,
)
from .stations import array_sites, station_grid, transect_geometry
from .terrain import load_terrain


def earth_orientation(epoch):
    _, status = epoch.get_delta_ut1_utc(return_status=True)
    if status < 0:
        raise ValueError("event is outside Earth-orientation table coverage")
    return "forecast" if status == iers.FROM_IERS_A_PREDICTION else "tabulated"


def station_record(name, site, offset):
    return {
        "name": name,
        "offset": float(offset),
        "latitude": site.lat.deg,
        "longitude": site.lon.deg,
        "height": site.height.to_value(u.m),
    }


def scan_tangent(radial, starward):
    """Orient the central limb tangent along three successive samples in one frame."""
    tangent = unit(np.cross(starward[1], radial[1]))
    if (radial[2] - radial[0]) @ tangent < 0:
        tangent = -tangent
    return tangent


def predict(
    event,
    terrain,
    *,
    step,
    half_window,
    grid_centre=None,
    spacing=None,
    count=None,
    minimum=None,
    reference=None,
    sites=None,
    station_step=0.05,
    timeline_epoch=None,
    ground=(),
    surfaces=(),
    draw_crests=True,
):
    pressure_scale = pressure_ratio(event)
    epoch = Time(event["epoch"])
    orientation = earth_orientation(epoch)
    error_hash = None
    error_warning = None
    try:
        if terrain.error_path is not None and terrain.error_path.is_file():
            error_hash = digest(terrain.error_path)
    except OSError as exc:
        error_warning = str(exc)
    expected_error_hash = event.get("terrain_error_sha256", error_hash)
    if expected_error_hash != error_hash:
        error_warning = "The lunar height-error grid differs from the saved plan."
    star = propagated_star(event["star"], epoch)
    if reference is None:
        seed = event.get("array_reference", event["reference"])
        site, centre, axis = mean_limit(
            location(seed), epoch, star, pressure_scale=pressure_scale
        )
    else:
        site = location(reference)
        coords = tuple(reference[k] for k in ("longitude", "latitude", "height"))
        centre = Time(
            station_epoch(
                coords, tuple(star), event["epoch"], pressure_scale=pressure_scale
            )
        )
        axis = ground_transect(
            site, centre.reshape(1), star, pressure_scale=pressure_scale
        )
    centre.precision = 6
    circumstances = observing_circumstances(
        site, centre, star, event["star"], pressure_scale=pressure_scale
    )
    if orientation == "forecast":
        table = iers.earth_orientation_table.get()
        if "e_UT1_UTC_A" in table.colnames:
            i = (
                np.searchsorted(
                    table["MJD"].to_value(u.day), centre.utc.mjd, side="right"
                )
                - 1
            )
            ut1_error = table["e_UT1_UTC_A"][i].to_value(u.s)
            if np.isfinite(ut1_error):
                circumstances["ut1_error_ms"] = 1000 * ut1_error
                circumstances["ut1_site_error_m"] = (
                    7.292115e-5 * np.hypot(site.x, site.y).to_value(u.m) * ut1_error
                )
    anchor = Time(timeline_epoch) if timeline_epoch else epoch
    anchor.precision = 6
    origin = location(event["reference"])
    origin_time = closest_approach(origin, epoch, star, pressure_scale=pressure_scale)
    normal = ground_transect(
        origin, origin_time.reshape(1), star, pressure_scale=pressure_scale
    )
    lon = origin.lon.rad
    east = np.array([-np.sin(lon), np.cos(lon), 0.0])
    up = np.array(
        [
            np.cos(origin.lat.rad) * np.cos(lon),
            np.cos(origin.lat.rad) * np.sin(lon),
            np.sin(origin.lat.rad),
        ]
    )
    azimuth = np.degrees(np.arctan2(normal @ east, normal @ np.cross(up, east))) % 360
    origin_xyz = origin.itrs.cartesian.xyz.to_value(u.m)
    local_zero = (site.itrs.cartesian.xyz.to_value(u.m) - origin_xyz) @ normal
    offset_scale = axis @ normal
    intervals = int(np.ceil(2 * half_window / step))
    seconds = np.linspace(-half_window, half_window, intervals + 1)
    times, (projected, ray, lunar_epochs), scale = transect_geometry(
        site, axis, centre, seconds, star, pressure_scale
    )
    subdivisions = max(1, int(np.ceil(step / station_step)))
    profile_seconds = seconds
    if reference is None:
        depth = np.empty_like(seconds)
        relief = -clearance(terrain, projected, ray, lunar_epochs, depth_m=depth)
        profile = relief / scale
    else:
        coords = tuple(reference[k] for k in ("longitude", "latitude", "height"))
        timeline = station_solution(
            terrain,
            coords,
            tuple(star),
            centre.utc.isot,
            half_window,
            intervals,
            subdivisions,
            pressure_scale=pressure_scale,
        )
        depth = timeline.depth_m
        profile_seconds = timeline.seconds
        relief = -timeline.clearance_m
        profile = relief / np.interp(profile_seconds, seconds, scale)
    stations = []
    stride = subdivisions if reference is not None else 1
    # Both coordinate systems use closest approach at the campaign's WGS84 origin.
    ref_track = shadow_track(
        origin,
        origin_time + np.arange(-1, 2) * u.s,
        star,
        pressure_scale=pressure_scale,
    )
    ref_radial, ref_ray = depth_meridians(*ref_track)
    receive = (origin_time.tdb - Time("J2000", scale="tdb")).to_value(u.s)
    earth, _ = spice.spkpos("EARTH", receive, "J2000", "NONE", "SSB")
    site_offset, _ = origin.get_gcrs_posvel(origin_time)
    _, ra, dec = spice.recrad(star - earth - site_offset.xyz.to_value(u.km))
    sky = target_pointing(origin, origin_time, star)
    cut = {
        "reference_closest_approach": origin_time.utc.isot + "Z",
        "star_radec_deg": np.degrees([ra, dec]).tolist(),
        "star_altaz_deg": [sky.alt.deg, sky.az.deg],
        "lunar_origin_deg": [
            float(np.degrees(np.arcsin(ref_radial[1, 2]))),
            float(np.degrees(np.arctan2(ref_radial[1, 1], ref_radial[1, 0]))),
        ],
    }
    if draw_crests:
        # Set the sky and lunar axes at the campaign reference's closest approach.
        p, direction, _ = ref_track
        tangent = scan_tangent(p, direction)
        across = scan_tangent(ref_radial, ref_ray)
        lunar_basis = np.stack((ref_radial[1], across, ref_ray[1]))
        receive = (times.tdb - Time("J2000", scale="tdb")).to_value(u.s)
        distance_km = spice.clight() * (receive - lunar_epochs)
        plane_km = np.sqrt(distance_km**2 - np.sum(projected**2, axis=1))
        along = np.degrees(np.arctan2(projected @ tangent, plane_km)) * 3600
        cut["height_arcsec_per_km"] = 3600 * np.degrees(
            1 / np.interp(0, seconds, plane_km)
        )
        if np.all(np.diff(along) > 0):
            ticks = np.linspace(seconds[0], seconds[-1], 31)
            cut["sky_scan"] = np.column_stack(
                (
                    ticks + (centre - anchor).to_value(u.s),
                    np.interp(ticks, seconds, along),
                )
            ).tolist()
        circumstances["skyline_sun_range_deg"], cut["skyline_sunlight"] = (
            skyline_illumination(
                terrain, projected, ray, lunar_epochs, relief[::stride], depth[::stride]
            )
        )
        if event.get("observations"):
            cut["observed_profiles"] = observed_profiles(
                event["observations"],
                star,
                terrain,
                step,
                pressure_scale=pressure_scale,
            )
        cut["crests"] = crest_raster(
            terrain,
            seconds + (centre - anchor).to_value(u.s),
            projected,
            ray,
            lunar_epochs,
            relief,
            prominence=event.get("crest_prominence_m"),
        )
    error_grid = np.linspace(
        -half_window, half_window, max(3, int(np.ceil(2 * half_window / 10)) + 1)
    )

    def astrometry(point, instant, show_cut):
        if (
            "astrometry_errors" not in event["star"]
            and "astrometry_correlations" not in event["star"]
        ):
            return None
        modes = cut_errors(
            event["star"],
            epoch,
            point,
            instant + error_grid * u.s,
            star,
            pressure_scale=pressure_scale,
        )
        if show_cut and modes is not None:
            cut["stellar_cut"] = {
                "time": (error_grid + (instant - anchor).to_value(u.s)).tolist(),
                "sigma_m": np.linalg.norm(modes[1], axis=1).tolist(),
                "max_along_seconds": float(np.linalg.norm(modes[0], axis=1).max()),
            }
        return modes

    if reference is None:
        astrometry(site, centre, True)
    if sites is None:
        count = event.get("station_count", 5) if count is None else count
        offsets, placement = station_grid(profile, count, grid_centre, spacing, minimum)
        sites = array_sites(site, axis, offsets, event, ground)
    else:
        placement = "Station timelines use the selected instrument coordinates and ellipsoidal heights."
    for selected in sites:
        actual = location(selected)
        record = {k: selected[k] for k in ("name", "latitude", "longitude", "height")}
        record["height_source"] = selected.get(
            "height_source",
            "manual" if reference or event.get("stations") else "reference",
        )
        record["offset"] = float(
            (actual.itrs.cartesian.xyz.to_value(u.m) - origin_xyz) @ normal
        )
        if sample := ground_sample(selected, ground):
            record["mapped_surface"] = {"height": sample[0], "source": sample[1]}
            if record["height_source"] != "reference":
                record["height_above_ground_m"] = record["height"] - sample[0]
        elif surface := selected.get("mapped_surface"):
            record["mapped_surface"] = surface
        coords = tuple(selected[k] for k in ("longitude", "latitude", "height"))
        local_epoch = station_epoch(
            coords, tuple(star), event["epoch"], pressure_scale=pressure_scale
        )
        shift = (Time(local_epoch) - anchor).to_value(u.s)
        record["window"] = [shift - half_window, shift + half_window]
        timeline = station_solution(
            terrain,
            coords,
            tuple(star),
            local_epoch,
            half_window,
            intervals,
            subdivisions,
            pressure_scale=pressure_scale,
        )
        distance, dark, local_seconds = (
            timeline.clearance_m,
            timeline.dark,
            timeline.seconds,
        )
        record["sampling_sensitive"] = timeline.sampling_sensitive
        record["sampling_comparison"] = timeline.sampling_comparison
        record["dark"] = [[a + shift, b + shift] for a, b in dark]
        record["clipped"] = [bool(distance[0] < 0), bool(distance[-1] < 0)]
        if reference and reference["name"] != record["name"]:
            stations.append(record)
            continue
        record["sightline"] = sightline(
            coords,
            local_epoch,
            half_window,
            tuple(star),
            tuple(surfaces) if record["height_source"] != "reference" else (),
        )
        record["limb_response_s_per_m"] = contact_height_response(
            local_seconds, distance, dark
        )
        if reference and draw_crests:
            record["fresnel_s"] = fresnel_times(
                terrain,
                actual,
                Time(local_epoch),
                star,
                local_seconds,
                distance,
                dark,
                record["limb_response_s_per_m"],
                pressure_scale=pressure_scale,
            )
        if error_warning:
            record["terrain_error_warning"] = error_warning
        elif error_hash:
            try:
                record["terrain_contact_errors"] = terrain_contact_errors(
                    terrain,
                    actual,
                    Time(local_epoch),
                    star,
                    local_seconds,
                    distance,
                    dark,
                    pressure_scale=pressure_scale,
                )
            except (rasterio.errors.RasterioIOError, ValueError) as exc:
                record["terrain_error_warning"] = str(exc)
        peaks, gaps = interval_extrema(local_seconds, distance, dark)
        record["penetration_m"] = (-distance[peaks]).tolist()
        record["penetration_time"] = (local_seconds[peaks] + shift).tolist()
        record["clearance_m"] = distance[gaps].tolist()
        record["clearance_time"] = (local_seconds[gaps] + shift).tolist()
        if draw_crests and reference and record["name"] == reference["name"]:
            cut.update(
                lunar_map(
                    terrain,
                    site,
                    centre,
                    star,
                    dark,
                    half_window,
                    shift + anchor.utc.ymdhms.second % 1,
                    skyline=np.column_stack((local_seconds, relief, depth)),
                    stride=stride,
                    gaps=gaps,
                    basis=lunar_basis,
                    pressure_scale=pressure_scale,
                )
            )
        modes = astrometry(
            actual,
            Time(local_epoch),
            reference is not None and record["name"] == reference.get("name"),
        )
        if modes is not None:
            record["stellar_contact_modes_s"] = contact_modes(
                local_seconds, distance, dark, error_grid, *modes
            )
        stations.append(record)
    return {
        "title": event["title"],
        "source": f"{terrain.description}.",
        "ray_model": "solar-midpoint-standard-air-v1",
        "terrain_error_sha256": expected_error_hash,
        "epoch": anchor.utc.isot + "Z",
        "closest_approach": centre.utc.isot + "Z",
        "relief": relief.tolist(),
        "sphere_height_km": (REFERENCE_KM - np.linalg.norm(projected, axis=1)).tolist(),
        "limb_depth_km": (depth / 1000).tolist(),
        **cut,
        "active_station": reference.get("name") if reference else None,
        "circumstances": circumstances,
        "earth_orientation": orientation,
        "star": event["star"]["source"],
        "stations": stations,
        "placement": placement,
        "station_step_seconds": 2 * half_window / (intervals * subdivisions),
        "offset_reference": {
            **event["reference"],
            "azimuth_deg": float(azimuth),
            "local_zero_m": float(local_zero),
            "offset_scale": float(offset_scale),
        },
        "transect": [
            station_record("zero", site, 0),
            station_record("+1 km", ground_point(site, axis, 1000), 1000),
        ],
        "profile": np.column_stack(
            (
                profile_seconds + (centre - anchor).to_value(u.s),
                local_zero + profile * offset_scale,
            )
        ).tolist(),
    }


def event_corridor(event, terrain, sampling):
    pressure_scale = pressure_ratio(event)
    epoch = Time(event["epoch"])
    star = propagated_star(event["star"], epoch)
    site = location(event.get("array_reference", event["reference"]))
    centre = closest_approach(site, epoch, star, pressure_scale=pressure_scale)
    try:
        return planning_corridor(
            site,
            centre,
            star,
            terrain,
            sampling["half_window"],
            sampling["step"],
            event.get("track_half_seconds"),
            pressure_scale=pressure_scale,
        )
    except (ValueError, np.linalg.LinAlgError) as error:
        return {"nodes": [], "reason": str(error)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--data", type=Path)
    parser.add_argument(
        "--terrain", help="select auto or override the event's terrain filename"
    )
    parser.add_argument(
        "--step", type=float, help="nominal time spacing in seconds (default 0.25)"
    )
    parser.add_argument(
        "--station-step",
        type=float,
        help="maximum timeline spacing in seconds (default 0.05)",
    )
    parser.add_argument(
        "--half-window",
        type=float,
        help="seconds around closest approach (default 150)",
    )
    parser.add_argument(
        "--grid-centre",
        type=float,
        help="override array centre relative to mean limit (m)",
    )
    parser.add_argument("--spacing", type=float, help="override station spacing (m)")
    parser.add_argument("--count", type=int)
    parser.add_argument(
        "--mean-limb",
        action="store_true",
        help="centre the profile on the mean-limb limit",
    )
    parser.add_argument(
        "--min-contacts",
        type=int,
        help="minimum nominal contacts in the preferred offset band",
    )
    args = parser.parse_args()
    args.data = args.data or default_data_directory()
    event = event_definition(load_campaign(args.event))
    event["instrument_offset_m"] = instrument_offset(event)
    checksums = astronomy_inputs(args.data)
    verify_astronomy(event, checksums)
    event["astronomy_sha256"] = checksums
    event["iers_data_version"] = version("astropy-iers-data")
    sampling = sampling_settings(
        event,
        step=args.step,
        station_step=args.station_step,
        half_window=args.half_window,
    )
    if (args.count is not None and args.count < 1) or (
        args.spacing is not None and args.spacing <= 0
    ):
        parser.error("station count and spacing must be positive")
    event["sampling"] = sampling
    sites = event.get("stations")
    with (
        height_rasters(args.data, "ground") as ground_maps,
        height_rasters(args.data, "surface") as surface_maps,
        iers.conf.set_temp("auto_download", False),
        spice.KernelPool([str(args.data / name) for name in KERNELS]),
    ):
        dem = resolve_terrain(args.data, event, args.terrain)
        event["terrain"] = dem
        terrain = load_terrain(args.data / dem)
        ground = deployment_rasters(ground_maps, event, "ground")
        surfaces = deployment_rasters(surface_maps, event, "surface")
        if args.terrain is None:
            terrain.verify(event.get("terrain_sha256"))
        else:
            event.pop("terrain_error_sha256", None)
        event["terrain_sha256"] = terrain.checksums
        reference = None
        if sites is not None:
            sites, reference = resolve_stations(event, sites, ground)
        campaign = predict(
            event,
            terrain,
            ground=ground,
            surfaces=surfaces,
            **sampling,
            grid_centre=args.grid_centre,
            spacing=args.spacing,
            count=args.count,
            minimum=args.min_contacts,
            sites=sites,
            reference=None if args.mean_limb else reference,
            timeline_epoch=event.get("timeline_epoch"),
        )
        campaign["corridor"] = event_corridor(event, terrain, sampling)
    event["terrain_error_sha256"] = campaign["terrain_error_sha256"]
    campaign["inputs"] = {
        "event": event,
        "kernels": KERNELS,
        "dem": dem,
        "grid_seconds": sampling["step"],
    }
    args.output.write_text(
        json.dumps(campaign, indent=2, allow_nan=False), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
