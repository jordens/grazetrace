"""Prepare a nominal terrain transect for an event near a known grazing limit."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import spiceypy as spice
from astropy import units as u
from astropy.time import Time
from astropy.utils import iers

from .astrometry import contact_modes, cut_errors, stellar_cut
from .comparison import observed_profiles
from .corridor import (
    closest_approach,
    ground_point,
    mean_limit,
    planning_corridor,
    transect_geometry,
)
from .crests import crest_raster
from .fetch import FILES, digest
from .geometry import (
    REFERENCE_KM,
    ground_transect,
    location,
    observing_circumstances,
    pressure_ratio,
    propagated_star,
    shadow_track,
    stellar_ray,
    target_pointing,
    unit,
)
from .ground import ground_sample, surface_record
from .lighting import skyline_illumination
from .lunar_map import lunar_map, project_limb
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
    minute = datetime(utc.year, utc.month, utc.day, utc.hour, utc.minute, tzinfo=UTC)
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
    _, ra, dec = spice.recrad(stellar_ray(star, earth + site_offset.xyz.to_value(u.km)))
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


class SynopticTracks:
    """Station ray tracks and shared display ranges in the campaign's lunar frame."""

    def __init__(self, scan, mean_angle):
        self.scan = scan
        self.mean_angle = mean_angle
        self.tracks = {}
        self.ray_heights = {}
        self.reference_bounds = []
        self.sphere_bounds = []
        self.max_contacts = 1

    def add(self, name, site, epoch, shift, timeline):
        # Include every contact when sampling the otherwise smooth stellar track.
        half = self.scan.half_window
        samples = np.union1d(
            np.linspace(-half, half, int(np.ceil(half)) + 1), np.ravel(timeline.dark)
        )
        track = shadow_track(
            site,
            Time(epoch) + samples * u.s,
            self.scan.star,
            pressure_scale=self.scan.pressure_scale,
        )
        angles = np.degrees(axis_angle(*depth_meridians(*track)))
        angles += 360 * round((self.mean_angle - angles.mean()) / 360)
        heights = np.linalg.norm(track[0], axis=1) - REFERENCE_KM
        self.tracks[name] = np.column_stack((samples + shift, angles, heights)).tolist()

        # Express all skylines in the mean-limit datum before combining extents.
        edge = -timeline.clearance_m / 1000
        ray_height = np.interp(0, samples, heights)
        self.ray_heights[name] = ray_height
        self.reference_bounds.extend((edge.min() + ray_height, edge.max() + ray_height))
        above_sphere = edge + np.interp(timeline.seconds, samples, heights)
        self.sphere_bounds.extend((above_sphere.min(), above_sphere.max()))
        for _, _, count in crossing_bands(edge):
            self.max_contacts = max(self.max_contacts, count)

    def plot_limits(self, station):
        zero = self.ray_heights[station]
        return {
            "relief_km": [
                min(self.reference_bounds) - zero - 0.1,
                max(self.reference_bounds) - zero + 0.1,
            ],
            "sphere_km": [min(self.sphere_bounds) - 0.1, max(self.sphere_bounds) + 0.1],
            "contacts": self.max_contacts,
        }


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
    synoptic = (
        SynopticTracks(scan, angle.mean())
        if draw_crests and reference and len(sites) > 1
        else None
    )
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
        if sample := selected.get("mapped_surface") or ground_sample(selected, ground):
            record["mapped_surface"] = surface_record(sample)
            if record["height_source"] == sample.get("source"):
                record["height_source"] = record["mapped_surface"]["source"]
            if (
                record["height_source"] != "reference"
                and record["mapped_surface"].get("kind") == "ground"
            ):
                record["height_above_ground_m"] = record["height"] - sample["height"]
        coords = tuple(selected[k] for k in ("longitude", "latitude", "height"))
        local_epoch = station_epoch(
            coords, tuple(star), event["epoch"], pressure_scale=pressure_scale
        )
        shift = (Time(local_epoch) - anchor).to_value(u.s)
        timeline = scan.timeline(coords, local_epoch)
        record.update(timeline.visibility(shift))
        if synoptic:
            synoptic.add(selected["name"], actual, local_epoch, shift, timeline)
        selected_view = reference is None or reference["name"] == record["name"]
        if selected_view:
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
            height_errors=error_hash,
            error_warning=error_warning,
        )
        record.update(diagnostics)
        if draw_crests and reference and selected_view:
            cut["lunar_map_epoch"] = anchor.utc.isot + "Z"
            projected_limb = project_limb(
                terrain,
                site,
                centre,
                star,
                timeline.dark,
                half_window,
                shift,
                skyline=np.column_stack((timeline.seconds, relief, depth)),
                stride=stride,
                gaps=gaps,
                basis=lunar_basis,
                pressure_scale=pressure_scale,
            )
            cut.update(lunar_map(terrain, projected_limb))
        modes = stellar_modes(actual, Time(local_epoch))
        if modes is not None:
            if reference and selected_view:
                cut["stellar_cut"] = stellar_cut(error_grid, shift, modes)
            record["stellar_contact_modes_s"] = contact_modes(
                timeline.seconds,
                timeline.clearance_m,
                timeline.dark,
                error_grid,
                *modes,
            )
        stations.append(record)
    if synoptic:
        cut["station_limb_tracks"] = synoptic.tracks
        cut["plot_limits"] = synoptic.plot_limits(reference["name"])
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


if __name__ == "__main__":
    from .batch import main

    main()
