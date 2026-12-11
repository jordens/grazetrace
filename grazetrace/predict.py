"""Prepare a nominal terrain transect for an event near a known grazing limit."""

from datetime import UTC, datetime, timedelta

import numpy as np
import spiceypy as spice
from astropy import units as u
from astropy.coordinates import EarthLocation
from astropy.time import Time
from astropy.utils import iers

from .astrometry import cut_errors, stellar_cut
from .corridor import (
    closest_approach,
    ground_point,
    mean_limit,
    planning_corridor,
    transect_geometry,
)
from .crests import projected_crests
from .fetch import digest
from .geometry import (
    PROFILE_REFERENCE_DISTANCE_KM,
    RAY_MODEL,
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
from .ground import station_aperture
from .lighting import skyline_illumination
from .map_scan import ground_scan, scan_clock
from .observations import observed_profiles
from .provenance import prediction_provenance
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
    return {
        iers.FROM_IERS_B: "final",
        iers.FROM_IERS_A: "rapid",
        iers.FROM_IERS_A_PREDICTION: "forecast",
    }[int(status)]


def daily_orientation_error(table, day, field, unit):
    """Error of the adopted daily value, using the matching final or rapid series."""
    i = np.searchsorted(table["MJD"].value, day)
    if i == len(table) or table["MJD"][i].value != day:
        return None
    row = table[i]
    error = "e_" + field
    if error not in table.colnames:
        flag = "UT1Flag" if field == "UT1_UTC" else "PolPMFlag"
        if flag not in table.colnames:
            return None
        if row[flag] == "B":
            final = iers.IERS_B.open()
            j = np.searchsorted(final["MJD"].value, day)
            if (
                j == len(final)
                or final["MJD"][j].value != day
                or final[field][j] != row[field]
            ):
                return None
            row = final[j]
        else:
            error += "_A"
    if error in row.colnames:
        value = row[error].to_value(unit)
        if np.isfinite(value) and value > 0:
            return float(value)
    return None


def orientation_scales(centre, site):
    table = iers.earth_orientation_table.get()
    day = int(np.floor(centre.utc.mjd))
    speed = 7.292115e-5 * np.hypot(site.x, site.y).to_value(u.m)
    dut = centre.delta_ut1_utc
    result = {"ut1_minus_utc_ms": 1000 * dut, "ut1_applied_east_m": speed * dut}
    if (error := daily_orientation_error(table, day, "UT1_UTC", u.s)) is not None:
        result.update(ut1_error_ms=1000 * error, ut1_site_error_m=speed * error)
    xp, yp = table.pm_xy(centre)
    result["pole_offset_mas"] = np.hypot(xp, yp).to_value(u.mas)
    errors = [
        daily_orientation_error(table, day, field, u.mas) for field in ("PM_x", "PM_y")
    ]
    if None not in errors:
        result["pole_errors_mas"] = errors
        # Polar x rotates about terrestrial y, and polar y about terrestrial x.
        levers = [np.hypot(site.x, site.z), np.hypot(site.y, site.z)]
        result["pole_site_errors_m"] = [
            lever.to_value(u.m) * value * u.mas.to(u.rad)
            for lever, value in zip(levers, errors, strict=True)
        ]
    return result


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


def reference_meridians(origin, origin_time, star):
    """Orient the lunar map at closest approach to the campaign's WGS84 origin."""
    return depth_meridians(
        *shadow_track(origin, origin_time + np.arange(-1, 2) * u.s, star)
    )


def campaign_axes(origin, origin_time, star):
    ref_radial, _ = reference_meridians(origin, origin_time, star)
    receive = (origin_time.tdb - Time("J2000", scale="tdb")).to_value(u.s)
    earth, _ = spice.spkpos("EARTH", receive, "J2000", "NONE", "SSB")
    site_offset, _ = origin.get_gcrs_posvel(origin_time)
    _, ra, dec = spice.recrad(stellar_ray(star, earth + site_offset.xyz.to_value(u.km)))
    sky = target_pointing(origin, origin_time, star)
    return {
        "reference_closest_approach": origin_time.utc.isot + "Z",
        "star_radec_deg": np.degrees([ra, dec]).tolist(),
        "star_altaz_deg": [sky.alt.deg, sky.az.deg],
        "lunar_origin_deg": [
            float(np.degrees(np.arcsin(ref_radial[1, 2]))),
            float(np.degrees(np.arctan2(ref_radial[1, 1], ref_radial[1, 0]))),
        ],
    }


def station_terrain_map(event, terrain):
    """Illustrate the issued aperture on its campaign clock, independent of other sites."""
    from .lunar_map import lunar_map, project_limb

    station = next(
        (s for s in event["stations"] if s["name"] == event["active_station"]), None
    )
    if station is None:
        raise ValueError("Select a station in the current array.")
    epoch = Time(event["epoch"])
    star = propagated_star(event["star"], epoch)
    seed = location(event.get("array_reference", event["reference"]))
    origin, instant, _ = mean_limit(seed, epoch, star)
    radial, rays = reference_meridians(origin, instant, star)
    basis = np.stack((radial[1], scan_tangent(radial, rays), rays[1]))
    scan = ContactScan.from_sampling(
        terrain, star, event["sampling"], pressure_ratio(event)
    )
    passage = scan.at_station(station, event["epoch"], Time(event["timeline_epoch"]))
    return lunar_map(terrain, project_limb(scan, passage, basis))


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

    def add(self, name, passage):
        timeline = passage.timeline
        # Include every contact when sampling the otherwise smooth stellar track.
        half = self.scan.half_window
        samples = np.union1d(
            np.linspace(-half, half, int(np.ceil(half)) + 1), np.ravel(timeline.dark)
        )
        track = shadow_track(
            passage.site,
            passage.centre + samples * u.s,
            self.scan.star,
            pressure_scale=self.scan.pressure_scale,
        )
        angles = np.degrees(axis_angle(*depth_meridians(*track)))
        angles += 360 * round((self.mean_angle - angles.mean()) / 360)
        heights = np.linalg.norm(track[0], axis=1) - REFERENCE_KM
        self.tracks[name] = np.column_stack(
            (samples + passage.shift, angles, heights)
        ).tolist()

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


class StationArray:
    """Shared campaign frame, uncertainty inputs and aperture measurements."""

    def __init__(self, event, terrain):
        self.event = event
        self.terrain = terrain
        pressure_scale = pressure_ratio(event)
        epoch = Time(event["epoch"])
        earth_orientation(
            epoch
        )  # Reject an out-of-range search before solving the limit.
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
        anchor = (
            Time(event["timeline_epoch"])
            if event.get("timeline_epoch")
            else nearest_utc_minute(origin_time)
        )
        anchor.precision = 6
        self.star, self.epoch, self.anchor = star, epoch, anchor
        self.origin, self.origin_time, self.normal = origin, origin_time, normal
        self.origin_xyz = origin.itrs.cartesian.xyz.to_value(u.m)
        self.scan = ContactScan.from_sampling(
            terrain, star, event["sampling"], pressure_scale
        )
        self.pressure_scale = pressure_scale
        self.error_hash, self.error_warning = error_hash, error_warning
        self.expected_error_hash = expected_error_hash
        half_window = event["sampling"]["half_window"]
        self.error_grid = np.linspace(
            -half_window, half_window, max(3, int(np.ceil(2 * half_window / 10)) + 1)
        )

    def stellar_modes(self, point, instant):
        return cut_errors(
            self.event["star"],
            self.epoch,
            point,
            instant + self.error_grid * u.s,
            self.star,
            pressure_scale=self.pressure_scale,
        )

    def measure(self, station, reference, ground, surfaces, issued=None):
        default_source = (
            "manual" if reference or self.event.get("stations") else "reference"
        )
        aperture = station_aperture(station, ground, default_source)
        passage = self.scan.at_station(aperture, self.event["epoch"], self.anchor)
        selected = reference is None or reference["name"] == station["name"]
        modes = (
            self.stellar_modes(passage.site, passage.centre)
            if selected or issued is None
            else None
        )
        if issued is None:
            record = aperture | self.scan.measurements(
                passage,
                self.error_grid,
                modes,
                height_errors=self.error_hash,
                error_warning=self.error_warning,
            )
            position = passage.site.itrs.cartesian.xyz.to_value(u.m)
            record["offset"] = float((position - self.origin_xyz) @ self.normal)
        else:
            record = aperture | issued["stations"][station["name"]]
        if selected:
            record["sightline"] = sightline(
                passage.coords,
                passage.centre.utc.isot,
                self.event["sampling"]["half_window"],
                tuple(self.star),
                tuple(surfaces) if record["height_source"] != "reference" else (),
            )
        return record, passage, modes

    def product(self, stations, reference, issued=None):
        return {
            "ray_model": RAY_MODEL,
            "provenance": issued["provenance"]
            if issued is not None
            else prediction_provenance(
                self.terrain,
                self.event.get("astronomy_sha256", {}),
                used_height_errors=self.error_hash and not self.error_warning,
            ),
            "terrain_error_sha256": self.expected_error_hash,
            "epoch": self.anchor.utc.isot + "Z",
            "stations": stations,
            "active_station": reference["name"] if reference else None,
        }


def array_profile(
    array,
    *,
    grid=None,
    reference=None,
    sites=None,
    ground=(),
    surfaces=(),
    draw_crests=True,
    issued=None,
):
    """Predict an array using the prepared event's sampling and campaign clock."""
    event, terrain = array.event, array.terrain
    sampling = event["sampling"]
    step = sampling["step"]
    half_window = sampling["half_window"]
    star, pressure_scale = array.star, array.pressure_scale
    origin, origin_time, normal = array.origin, array.origin_time, array.normal
    seed = location(event.get("array_reference", event["reference"]))
    if reference is None:
        site, centre, axis = (
            (origin, origin_time, normal)
            if pressure_scale == 1
            else mean_limit(seed, array.epoch, star, pressure_scale=pressure_scale)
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
    circumstances.update(orientation_scales(centre, site))
    anchor = array.anchor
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
    origin_xyz = array.origin_xyz
    local_zero = (site.itrs.cartesian.xyz.to_value(u.m) - origin_xyz) @ normal
    offset_scale = axis @ normal
    scan = array.scan
    seconds = np.linspace(-half_window, half_window, scan.intervals + 1)
    times, (projected, ray, lunar_epochs), scale, delay = transect_geometry(
        site, axis, centre, seconds, star, pressure_scale
    )
    profile_seconds, relief, depth, profile = placement_profile(
        scan, seconds, (projected, ray, lunar_epochs), scale, reference, centre
    )
    sphere_height = REFERENCE_KM - np.linalg.norm(projected, axis=1)
    terrain_height = relief - 1000 * np.interp(profile_seconds, seconds, sphere_height)
    circumstances["skyline_above_sphere_m"] = [
        terrain_height.min(),
        terrain_height.max(),
    ]
    stations = []
    stride = scan.subdivisions if reference is not None else 1
    cut = campaign_axes(origin, origin_time, star)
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
        cut["profile_reference_distance_km"] = PROFILE_REFERENCE_DISTANCE_KM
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
        cut["crests"] = projected_crests(
            terrain,
            seconds + (centre - anchor).to_value(u.s),
            projected,
            ray,
            lunar_epochs,
            relief,
            prominence=event.get("crest_prominence_m"),
        )
    if reference is None:
        modes = array.stellar_modes(site, centre)
        if modes is not None:
            cut["stellar_cut"] = stellar_cut(
                array.error_grid, (centre - anchor).to_value(u.s), modes
            )
    if sites is None:
        grid = {"count": event.get("station_count", 5), **(grid or {})}
        offsets, placement = station_grid(profile, **grid)
        sites = array_sites(site, axis, offsets, event, ground, star)
    else:
        placement = "Station timelines use the selected instrument coordinates and ellipsoidal heights."
    synoptic = (
        SynopticTracks(scan, angle.mean())
        if draw_crests and reference and len(sites) > 1
        else None
    )
    clock_station = min(
        sites,
        key=lambda s: np.linalg.norm(
            location(s).itrs.cartesian.xyz.to_value(u.m) - origin_xyz
        ),
    )
    for station in sites:
        record, passage, modes = array.measure(
            station, reference, ground, surfaces, issued
        )
        stations.append(record)
        if station is clock_station:
            clock_reference = passage
        if synoptic:
            synoptic.add(station["name"], passage)
        if reference and reference["name"] != station["name"]:
            continue
        if reference:
            if modes is not None:
                cut["stellar_cut"] = stellar_cut(array.error_grid, passage.shift, modes)
            if draw_crests:
                cut["lunar_map_epoch"] = anchor.utc.isot + "Z"
    if synoptic:
        cut["station_limb_tracks"] = synoptic.tracks
        cut["plot_limits"] = synoptic.plot_limits(reference["name"])
    if draw_crests and stations:
        map_origin = EarthLocation.from_geodetic(origin.lon, origin.lat, site.height)
        midpoint, speed = scan_clock(stations, clock_reference, normal, scan)
        along = (profile_seconds + (centre - anchor).to_value(u.s) - midpoint) * speed
        vertices = ground_scan(
            map_origin,
            normal,
            (centre, seconds),
            (np.radians(angle), (REFERENCE_KM - sphere_height) * 1000),
            (profile_seconds, relief, along),
            star,
            pressure_scale,
        )
        if vertices:
            cut["map_scan"] = {
                "points": vertices,
                "epoch": centre.utc.isot + "Z",
                "height_m": reference["height"]
                if reference
                else round(site.height.to_value(u.m), 3),
                "dark_bearing": (azimuth + 180) % 360,
            }
    return {
        "title": event["title"],
        "source": f"{terrain.description}.",
        **array.product(stations, reference, issued),
        "closest_approach": centre.utc.isot + "Z",
        "relief": relief.tolist(),
        "sphere_height_km": sphere_height.tolist(),
        "limb_depth_km": (depth / 1000).tolist(),
        **cut,
        "circumstances": circumstances,
        "earth_orientation": earth_orientation(centre),
        "star": event["star"]["source"],
        "placement": placement,
        "station_step_seconds": 2 * half_window / (scan.intervals * scan.subdivisions),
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


def forecast(event, terrain, **settings):
    return array_profile(StationArray(event, terrain), **settings)


def predict(event, terrain, **settings):
    """Prepare a complete prediction, including the selected station's terrain figure."""
    campaign = forecast(event, terrain, **settings)
    if "lunar_map_epoch" in campaign:
        project = dict(
            event,
            stations=campaign["stations"],
            active_station=campaign["active_station"],
            timeline_epoch=campaign["epoch"],
        )
        campaign.update(station_terrain_map(project, terrain))
    return campaign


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
