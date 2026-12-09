"""Prepare a nominal terrain transect for an event near a known grazing limit."""

import argparse
import json
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from pathlib import Path

import numpy as np
import spiceypy as spice
from astropy import units as u
from astropy.time import Time
from astropy.utils import iers

from .astrometry import contact_modes, cut_errors, stellar_cut
from .campaign import editable_project, load_campaign, sampling_settings
from .comparison import observed_profiles
from .corridor import (
    closest_approach,
    ground_point,
    mean_limit,
    planning_corridor,
    transect_geometry,
)
from .crests import crest_raster
from .fetch import (
    FILES,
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
from .lunar_map import lunar_map, meridian_bounds
from .preparation import resolve_terrain
from .provenance import prediction_software
from .shadow import (
    axis_angle,
    clearance,
    depth_meridians,
)
from .sightline import sightline
from .station_prediction import (
    ContactScan,
    station_contacts,  # noqa: F401 - existing batch-script import
    station_epoch,
)
from .stations import array_sites, station_grid
from .terrain import load_terrain
from .transect import crossing_bands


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


def nearest_utc_minute(instant):
    """Choose the nearer civil minute boundary, including across a leap second."""
    utc = instant.utc.ymdhms
    minute = datetime(utc.year, utc.month, utc.day, utc.hour, utc.minute)
    start, end = Time([minute, minute + timedelta(minutes=1)])
    length = round((end - start).sec)
    return start if utc.second < length / 2 else end


def campaign_axes(origin, origin_time, star, *, include_axes):
    # Both coordinate systems use closest approach at the campaign's WGS84 origin.
    ref_track = shadow_track(
        origin,
        origin_time + np.arange(-1, 2) * u.s,
        star,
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
    if include_axes:
        across = scan_tangent(ref_radial, ref_ray)
        lunar_basis = np.stack((ref_radial[1], across, ref_ray[1]))
        return cut, lunar_basis
    return cut, None


def placement_profile(scan, seconds, track, cross_track_scale, reference, centre):
    """Project the reference skyline into offsets along the station transect."""
    if reference is None:
        depth = np.empty_like(seconds)
        relief = -clearance(scan.terrain, *track, depth_m=depth)
        return seconds, relief, depth, relief / cross_track_scale

    coords = tuple(reference[key] for key in ("longitude", "latitude", "height"))
    timeline = scan.timeline(coords, centre.utc.isot)
    relief = -timeline.clearance_m
    scale = np.interp(timeline.seconds, seconds, cross_track_scale)
    return timeline.seconds, relief, timeline.depth_m, relief / scale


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
    seed = location(event.get("array_reference", event["reference"]))
    # Standard air fixes the campaign axes across edits to measured pressure.
    origin, origin_time, normal = mean_limit(seed, epoch, star)
    if reference is None:
        site, centre, axis = (
            (origin, origin_time, normal)
            if pressure_scale == 1
            else mean_limit(seed, epoch, star, pressure_scale=pressure_scale)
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
    anchor = Time(timeline_epoch) if timeline_epoch else nearest_utc_minute(origin_time)
    anchor.precision = 6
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
    times, (projected, ray, lunar_epochs), scale, delay = transect_geometry(
        site, axis, centre, seconds, star, pressure_scale
    )
    subdivisions = max(1, int(np.ceil(step / station_step)))
    scan = ContactScan(
        terrain, star, half_window, intervals, subdivisions, pressure_scale
    )
    profile_seconds, relief, depth, profile = placement_profile(
        scan, seconds, (projected, ray, lunar_epochs), scale, reference, centre
    )
    stations = []
    stride = subdivisions if reference is not None else 1
    cut, lunar_basis = campaign_axes(
        origin, origin_time, star, include_axes=draw_crests
    )
    if draw_crests:
        receive = (times.tdb - Time("J2000", scale="tdb")).to_value(u.s)
        distance_km = spice.clight() * (receive - lunar_epochs)
        plane_km = np.sqrt(distance_km**2 - np.sum(projected**2, axis=1))
        angle = np.degrees(axis_angle(*depth_meridians(projected, ray, lunar_epochs)))
        angle += angle[0] % 360 - angle[0]
        cut["axis_angle_track"] = np.column_stack(
            (seconds + (centre - anchor).to_value(u.s), angle)
        ).tolist()
        cut["height_arcsec_per_km"] = 3600 * np.degrees(
            1 / np.interp(0, seconds, plane_km)
        )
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

    def stellar_modes(point, instant):
        return cut_errors(
            event["star"],
            epoch,
            point,
            instant + error_grid * u.s,
            star,
            pressure_scale=pressure_scale,
        )

    if reference is None:
        modes = stellar_modes(site, centre)
        if modes is not None:
            cut["stellar_cut"] = stellar_cut(
                error_grid, (centre - anchor).to_value(u.s), modes
            )
    if sites is None:
        count = event.get("station_count", 5) if count is None else count
        offsets, placement = station_grid(profile, count, grid_centre, spacing, minimum)
        sites = array_sites(site, axis, offsets, event, ground)
    else:
        placement = "Station timelines use the selected instrument coordinates and ellipsoidal heights."
    map_frame = []
    reference_bounds = []
    sphere_bounds = []
    max_count = 0
    map_args = None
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
        timeline = scan.timeline(coords, local_epoch)
        record.update(timeline.visibility(shift))
        if draw_crests and reference and len(sites) > 1:
            # Sample only the smooth stellar track here. Include every contact
            # explicitly so the plotted interval endpoints keep their own geometry.
            samples = np.union1d(
                np.linspace(-half_window, half_window, int(np.ceil(half_window)) + 1),
                np.ravel(timeline.dark),
            )
            sightline_track = shadow_track(
                actual,
                Time(local_epoch) + samples * u.s,
                star,
                pressure_scale=pressure_scale,
            )
            radial, rays = depth_meridians(*sightline_track)
            angles = np.degrees(axis_angle(radial, rays))
            angles += 360 * round((angle.mean() - angles.mean()) / 360)
            heights = np.linalg.norm(sightline_track[0], axis=1) - REFERENCE_KM
            # The campaign mean-limit ray grazes the reference sphere. Express
            # each skyline in that datum before combining their display ranges.
            ray_height = np.interp(0, samples, heights)
            edge = -timeline.clearance_m / 1000
            reference_bounds.extend((edge.min() + ray_height, edge.max() + ray_height))
            if selected["name"] == reference["name"]:
                selected_ray_height = ray_height
            above_sphere = edge + np.interp(timeline.seconds, samples, heights)
            sphere_bounds.extend((above_sphere.min(), above_sphere.max()))
            bands = crossing_bands(edge)
            max_count = max(max_count, max((n for _, _, n in bands), default=0))
            map_frame.extend(
                meridian_bounds(
                    radial,
                    rays,
                    lunar_basis,
                    (heights + REFERENCE_KM) * 1000,
                    timeline,
                    terrain.outer_radius,
                )
            )
            cut.setdefault("station_limb_tracks", {})[selected["name"]] = (
                np.column_stack((samples + shift, angles, heights)).tolist()
            )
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
        diagnostics, gaps = scan.diagnostics(
            actual,
            Time(local_epoch),
            timeline,
            shift,
            fresnel=bool(reference and draw_crests),
            height_errors=error_hash,
            error_warning=error_warning,
        )
        record.update(diagnostics)
        if draw_crests and reference:
            cut["lunar_map_epoch"] = anchor.utc.isot + "Z"
            map_args = (
                timeline.dark,
                shift,
                np.column_stack((timeline.seconds, relief, depth)),
                gaps,
            )
        modes = stellar_modes(actual, Time(local_epoch))
        if modes is not None:
            if reference:
                cut["stellar_cut"] = stellar_cut(error_grid, shift, modes)
            record["stellar_contact_modes_s"] = contact_modes(
                timeline.seconds,
                timeline.clearance_m,
                timeline.dark,
                error_grid,
                *modes,
            )
        stations.append(record)
    if reference_bounds:
        cut["plot_limits"] = {
            "relief_km": [
                min(reference_bounds) - selected_ray_height - 0.1,
                max(reference_bounds) - selected_ray_height + 0.1,
            ],
            "sphere_km": [min(sphere_bounds) - 0.1, max(sphere_bounds) + 0.1],
            "contacts": max(1, max_count),
        }
    if map_args is not None:
        dark, shift, skyline, gaps = map_args
        cut.update(
            lunar_map(
                terrain,
                site,
                centre,
                star,
                dark,
                half_window,
                shift,
                skyline=skyline,
                stride=stride,
                gaps=gaps,
                basis=lunar_basis,
                campaign_frame=map_frame,
                pressure_scale=pressure_scale,
            )
        )
    return {
        "title": event["title"],
        "source": f"{terrain.description}.",
        "ray_model": "solar-midpoint-standard-air-v1",
        "provenance": {
            "computed_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "software": prediction_software(),
            "reference_files": {
                Path(url).name: url
                for url, expected in FILES.items()
                if expected == terrain.checksums.get(Path(url).name)
                or expected == event.get("astronomy_sha256", {}).get(Path(url).name)
            },
            **({"lunar_dem_parent": terrain.parent_url} if terrain.parent_url else {}),
            **(
                {"lunar_error_file": terrain.error_path.name}
                if error_hash and not error_warning
                else {}
            ),
        },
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
        "transect_height_scale": scale.tolist(),
        "transect_delay_s": (
            profile * np.interp(profile_seconds, seconds, delay)
        ).tolist(),
        "offset_reference": {
            "latitude": origin.lat.deg,
            "longitude": origin.lon.deg,
            "height": origin.height.to_value(u.m),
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
    event = editable_project(load_campaign(args.event))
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
    campaign["inputs"] = {"event": event}
    args.output.write_text(
        json.dumps(campaign, indent=2, allow_nan=False), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
