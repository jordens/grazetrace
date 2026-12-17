"""Reception-time stellar shadow geometry. Positions are in kilometres in ICRF."""

from operator import itemgetter

import erfa
import numpy as np
import spiceypy as spice
from astropy import units as u
from astropy.coordinates import AltAz, EarthLocation, SkyCoord, get_sun
from astropy.time import Time
from scipy.optimize import minimize_scalar

REFERENCE_KM = 1737.4
LUNAR_FRAME = "MOON_ME_DE440_ME421"
# Conventional range for comparing projected heights in angular units.
PROFILE_REFERENCE_DISTANCE_KM = 384_400.0
RAY_MODEL = "solar-midpoint-standard-air-v1"
ATMOSPHERE_RADIUS_M = 6_371_000.0
SCALE_HEIGHT_M = 8400.0
SEA_LEVEL_COLUMN_M = 2.3
SEA_LEVEL_HPA = 1013.25
_HEIGHT_NODES, _HEIGHT_WEIGHTS = np.polynomial.laguerre.laggauss(12)
_J2000 = Time("J2000", scale="tdb")


def ephemeris_time(times):
    """SPICE epochs are TDB seconds from J2000 for both scalar and vector times."""
    return (times.tdb - _J2000).to_value(u.s)


def fresnel_length(light_time_s):
    """Monochromatic Fresnel length in metres at the report wavelength of 550 nm."""
    return np.sqrt(550e-9 * 299792458 * light_time_s / 2)


def standard_pressure(height_m):
    return SEA_LEVEL_HPA * np.exp(-height_m / SCALE_HEIGHT_M)


def pressure_ratio(event):
    """Scale the local atmosphere using absolute pressure at the recorded aperture."""
    if "pressure_reading" not in event:
        return 1.0
    reading = event["pressure_reading"]
    if not isinstance(reading, dict):
        raise TypeError(
            "Supply a local pressure reading with its measurement site and UTC time."
        )
    for key in ("hpa", "height", "latitude", "longitude"):
        if type(reading.get(key)) not in (int, float) or not np.isfinite(reading[key]):
            raise ValueError(f"Invalid pressure reading {key}.")
    if not (
        0 < reading["hpa"] <= 1200
        and -90 <= reading["latitude"] <= 90
        and -180 <= reading["longitude"] <= 180
        and -1000 <= reading["height"] <= 20000
    ):
        raise ValueError("Check the absolute pressure (hPa) and measurement site.")
    if not isinstance(reading.get("utc"), str) or not reading["utc"].endswith("Z"):
        raise ValueError("Supply a UTC timestamp ending in Z for the pressure reading.")
    Time(reading["utc"], format="isot", scale="utc")
    return float(reading["hpa"] / standard_pressure(reading["height"]))


def atmospheric_offset(site, times, station, ray, pressure_scale=1.0):
    """Transverse displacement in km of the incoming asymptote at the aperture.

    First-order bending in a spherical exponential atmosphere. Integrate the
    curvature times distance along the vacuum path using height / scale height.
    """
    raised = EarthLocation.from_geodetic(site.lon, site.lat, site.height + 1 * u.km)
    up = unit((raised.get_gcrs_posvel(times)[0] - station).xyz.to_value(u.km).T)
    mu = np.clip(np.sum(up * ray, axis=-1), -1, 1)
    radius, scale = ATMOSPHERE_RADIUS_M, SCALE_HEIGHT_M
    height = scale * _HEIGHT_NODES
    vertical = radius * np.maximum(mu, 0)[..., None]
    cross = height * (2 * radius + height)
    root = np.sqrt(vertical**2 + cross)
    length = cross / (root + vertical)
    column = (
        SEA_LEVEL_COLUMN_M
        * pressure_scale
        * standard_pressure(site.height.to_value(u.m))
        / SEA_LEVEL_HPA
    )
    factor = column / scale * radius * ((length / root) @ _HEIGHT_WEIGHTS)
    return (np.where(mu > 0, factor, 0) / 1000)[..., None] * (up - mu[..., None] * ray)


def propagated_star(catalogue, epoch):
    """Finite barycentric XYZ (km), or RA/Dec (rad) for angular-only astrometry."""
    if not catalogue.get("parallax_mas"):
        # A direction-only solution has angular motion and no annual parallax.
        ra, dec = np.radians([catalogue["ra_deg"], catalogue["dec_deg"]])
        years = epoch.tcb.jyear - catalogue["epoch_year"]
        direction = erfa.s2c(ra, dec)
        east = np.array([-np.sin(ra), np.cos(ra), 0])
        motion = (
            east * catalogue["pm_ra_cosdec_mas_yr"]
            + np.cross(direction, east) * catalogue["pm_dec_mas_yr"]
        )
        return np.array(erfa.c2s(direction + motion * years * u.mas.to(u.rad)))
    star = SkyCoord(
        ra=catalogue["ra_deg"] * u.deg,
        dec=catalogue["dec_deg"] * u.deg,
        pm_ra_cosdec=catalogue["pm_ra_cosdec_mas_yr"] * u.mas / u.yr,
        pm_dec=catalogue["pm_dec_mas_yr"] * u.mas / u.yr,
        radial_velocity=catalogue["rv_km_s"] * u.km / u.s,
        distance=(catalogue["parallax_mas"] * u.mas).to(
            u.pc, equivalencies=u.parallax()
        ),
        obstime=Time(catalogue["epoch_year"], format="jyear", scale="tcb"),
    )
    return star.apply_space_motion(new_obstime=epoch).cartesian.xyz.to_value(u.km)


# Project station coordinates use Astropy's geodetic order and units (deg, deg, m).
geodetic_coordinates = itemgetter("longitude", "latitude", "height")


def location(reference):
    return EarthLocation.from_geodetic(*geodetic_coordinates(reference))


def unit(vector):
    return vector / np.linalg.norm(vector, axis=-1, keepdims=True)


def stellar_ray(star, observer):
    """Observer-to-star ICRF unit vector for a finite position or sky direction."""
    if len(star) == 2:
        return np.broadcast_to(erfa.s2c(*star), np.shape(observer))
    return unit(star - observer)


def shadow_track(site, times, star_position, pressure_scale=1.0):
    """Return station's projected offset from the Moon, stellar ray, lunar epoch.

    Uses centre-retarded lunar position and a solar-deflected stellar chord.
    GCRS station offsets are added to BCRS Earth positions at planning accuracy.
    """
    seconds = ephemeris_time(times)
    earth, _ = spice.spkpos("EARTH", seconds, "J2000", "NONE", "SSB")
    station, _ = site.get_gcrs_posvel(times)
    observer = earth + station.xyz.to_value(u.km).T
    direction = stellar_ray(star_position, observer)
    emission = seconds.copy()
    for _ in range(3):
        moon, _ = spice.spkpos("MOON", emission, "J2000", "NONE", "SSB")
        distance = np.linalg.norm(observer - moon, axis=1)
        emission = seconds - distance / spice.clight()
    separation = observer - moon
    along = np.sum(separation * direction, axis=1)
    if np.any(along >= 0):
        raise ValueError("Choose a star and epoch on the Moon-facing side of the sky.")
    # Average the first-order solar deflection along the short Earth–Moon
    # segment by evaluating the incoming tangent at its midpoint.
    sun, _ = spice.spkpos("SUN", seconds, "J2000", "NONE", "SSB")
    from_sun = observer - sun - (along / 2)[:, None] * direction
    direction = unit(
        erfa.ldsun(
            direction, unit(from_sun), np.linalg.norm(from_sun, axis=1) / u.au.to(u.km)
        )
    )
    along = np.sum(separation * direction, axis=1)
    projected = separation - along[:, None] * direction
    return (
        projected
        + atmospheric_offset(
            site, times, station, direction, pressure_scale=pressure_scale
        ),
        direction,
        emission,
    )


def target_pointing(site, instant, star):
    """Airless altitude and true-north azimuth of a barycentric stellar position."""
    if len(star) == 2:
        sky = SkyCoord(*star * u.rad, frame="icrs")
    else:
        sky = SkyCoord(*star * u.km, representation_type="cartesian", frame="icrs")
    return sky.transform_to(AltAz(obstime=instant, location=site))


def visible_pointing(site, instant, star):
    pointing = target_pointing(site, instant, star)
    if np.any(pointing.alt.deg <= 0):
        raise ValueError(
            "The star is below the horizon at a requested site at closest approach."
        )
    return pointing


def bright_limb_gap(observer, sun, radial):
    """Sky separation in arcseconds from the selected limb point to the nearest
    visible sunlit surface of the spherical Moon.

    Vectors originate at the lunar centre, in km. None means the visible
    sphere is wholly on the night side. Treat the Sun as a point source.
    """
    radius = REFERENCE_KM
    toward_eye = unit(observer)
    toward_sun = unit(sun)
    eye_offset = radius / np.linalg.norm(observer)
    sun_offset = radius / np.linalg.norm(sun)
    # The apparent limb and terminator are small circles on the unit sphere.
    across = unit(radial - (radial @ toward_eye) * toward_eye)
    limb = eye_offset * toward_eye + np.sqrt(1 - eye_offset**2) * across
    if limb @ toward_sun >= sun_offset:
        return 0.0
    along = toward_eye - (toward_eye @ toward_sun) * toward_sun
    span = np.sqrt(1 - sun_offset**2)
    reach = span * np.linalg.norm(along)
    threshold = eye_offset - sun_offset * (toward_eye @ toward_sun)
    if reach < threshold:
        return None
    along = unit(along)
    transverse = np.cross(toward_sun, along)
    # Reflection about the observer–Sun plane selects the nearer half arc.
    if limb @ transverse < 0:
        transverse = -transverse
    end = np.arccos(np.clip(threshold / reach, -1, 1))
    sight = unit(radius * limb - observer)

    def separation(angle):
        point = sun_offset * toward_sun + span * (
            np.cos(angle) * along + np.sin(angle) * transverse
        )
        ray = unit(radius * point - observer)
        return np.arctan2(np.linalg.norm(np.cross(sight, ray)), sight @ ray)

    interior = minimize_scalar(separation, bounds=(0, end), method="bounded")
    return 3600 * np.degrees(min(separation(0), interior.fun, separation(end)))


def cusp_angle(observer, sun, radial):
    """Field locator in degrees from the nearer end of the projected cusp line."""
    eye = unit(observer)
    projected = np.cross(eye, unit(sun))
    # The small circles of visibility and sunlight must intersect on the sphere.
    a = REFERENCE_KM / np.linalg.norm(observer)
    b = REFERENCE_KM / np.linalg.norm(sun)
    if np.sqrt(1 - a * a) * np.linalg.norm(projected) <= abs(b - a * (eye @ unit(sun))):
        return None
    cusp = unit(projected)
    scan = unit(radial - (radial @ eye) * eye)
    if scan @ cusp < 0:
        cusp = -cusp
    angle = np.degrees(np.arctan2(np.linalg.norm(np.cross(scan, cusp)), scan @ cusp))
    east = unit(np.cross([0, 0, 1], -eye))
    north = np.cross(-eye, east)
    directions = (cusp @ north, cusp @ east, -cusp @ north, -cusp @ east)
    return {
        "degrees": float(-angle if scan @ sun > 0 else angle),
        "cusp": "NESW"[np.argmax(directions)],
    }


def observing_circumstances(site, instant, star, catalogue, pressure_scale=1.0):
    """Pointing and smooth-limb illumination at closest approach."""
    pointing = visible_pointing(site, instant, star)
    projected, ray, et = shadow_track(
        site, instant.reshape(1), star, pressure_scale=pressure_scale
    )
    normal = unit(projected[0])
    rotation = spice.pxform("J2000", LUNAR_FRAME, et[0])
    radial = rotation @ normal
    sun, _ = spice.spkpos("SUN", et[0], "J2000", "LT", "MOON")
    # Solar altitude on the reference sphere, including solar parallax at the limb.
    illumination = normal @ unit(sun - REFERENCE_KM * normal)
    reception = ephemeris_time(instant)
    distance = spice.clight() * (reception - et[0])
    station, _ = site.get_gcrs_posvel(instant.reshape(1))
    air = atmospheric_offset(
        site, instant.reshape(1), station, ray, pressure_scale=pressure_scale
    )[0]
    vacuum = projected[0] - air
    observer = vacuum - ray[0] * np.sqrt(distance**2 - vacuum @ vacuum)
    moon, _ = spice.spkpos("MOON", et[0], "J2000", "NONE", "SSB")
    moon_now, _ = spice.spkpos("MOON", reception, "J2000", "NONE", "SSB")
    rotation_now = spice.pxform("J2000", LUNAR_FRAME, reception)
    geometric = stellar_ray(star, moon + observer)
    barycentric = stellar_ray(star, np.zeros(3))
    ra, dec = np.radians([catalogue["ra_deg"], catalogue["dec_deg"]])
    catalogue_ray = np.array(
        [np.cos(dec) * np.cos(ra), np.cos(dec) * np.sin(ra), np.sin(dec)]
    )
    range_m = distance * 1000
    # Intersect every comparison chord with the same plane through the Moon.
    # Rows are the adopted outward and clockwise axes, viewed from the station.
    s = ray[0]
    axes = np.array([normal, np.cross(s, normal)])
    enu = local_enu(site)
    shifts = aperture_steps(
        site, instant.reshape(1), star, pressure_scale, projected[0], enu
    )
    directions = np.array([catalogue_ray, barycentric, geometric, s])
    intercepts = (-1000 * (observer @ s)) * (directions @ axes.T)
    intercepts /= (directions @ s)[:, None]
    motion, parallax, solar = np.diff(intercepts, axis=0)
    return {
        "aperture_enu_m_per_m": (shifts @ axes.T).tolist(),
        "ray_shifts_m": {
            "space_motion": motion.tolist(),
            "parallax": parallax.tolist(),
            "solar_bending": solar.tolist(),
            "atmosphere": (1000 * (axes @ air)).tolist(),
            "lunar_centre": (1000 * (axes @ (moon_now - moon))).tolist(),
        },
        "light_time_s": reception - et[0],
        "air_offset_radial_m": 1000 * (air @ normal),
        "air_offset_tangential_m": 1000 * (air @ np.cross(ray[0], normal)),
        "model_pressure_hpa": pressure_scale
        * standard_pressure(site.height.to_value(u.m)),
        "light_time_translation_km": np.linalg.norm(np.cross(moon_now - moon, ray[0])),
        "light_time_rotation_m": 1000
        * REFERENCE_KM
        * np.linalg.norm(rotation_now @ normal - radial),
        "space_motion_m": range_m * np.linalg.norm(barycentric - catalogue_ray),
        "parallax_m": range_m * np.linalg.norm(geometric - barycentric),
        "solar_bending_m": range_m * np.linalg.norm(ray[0] - geometric),
        "altitude_deg": pointing.alt.deg,
        "azimuth_deg": pointing.az.deg,
        "sun_altitude_deg": get_sun(instant).transform_to(pointing.frame).alt.deg,
        "bright_limb_gap_arcsec": bright_limb_gap(observer, sun, normal),
        "solar_cusp_angle": cusp_angle(observer, sun, normal),
        "disc_illuminated_fraction": (1 + unit(observer) @ unit(sun)) / 2,
        "limb_latitude_deg": np.degrees(np.arcsin(np.clip(radial[2], -1, 1))),
        "limb_solar_altitude_deg": np.degrees(np.arcsin(np.clip(illumination, -1, 1))),
    }


def local_enu(site):
    """Local east, north, geodetic up unit vectors in terrestrial coordinates."""
    longitude, latitude, _ = site.to_geodetic()
    east = np.array([-np.sin(longitude), np.cos(longitude), 0])
    up = np.array(
        [
            np.cos(latitude) * np.cos(longitude),
            np.cos(latitude) * np.sin(longitude),
            np.sin(latitude),
        ]
    )
    return np.array([east, np.cross(up, east), up])


def aperture_steps(site, time, star_position, pressure_scale, projected, directions):
    """Moon-centred ray shifts in metres for one-metre terrestrial steps at fixed UTC."""
    base = np.array([value.to_value(u.m) for value in site.to_geocentric()])
    derivatives = []
    for step in directions:
        displaced = EarthLocation.from_geocentric(*(base + step), unit=u.m)
        delta, _, _ = shadow_track(
            displaced, time, star_position, pressure_scale=pressure_scale
        )
        derivatives.append((delta[0] - projected) * 1000)
    return np.array(derivatives)


def ground_transect(site, time, star_position, pressure_scale=1.0):
    """Local ground normal pointing out of the smooth grazing limit."""
    projected, _, _ = shadow_track(
        site, time, star_position, pressure_scale=pressure_scale
    )
    horizontal = local_enu(site)[:2]
    derivatives = aperture_steps(
        site, time, star_position, pressure_scale, projected[0], horizontal
    )
    # At closest approach the time derivative of radius vanishes. Its spatial
    # gradient is therefore also the normal to the smooth ground limit.
    bearing = unit(derivatives @ unit(projected[0]))
    return bearing @ horizontal
