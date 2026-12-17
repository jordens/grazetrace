"""Observer-facing descriptions of the scientific inputs, geometry and units."""

import math
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import numpy as np
from astropy import units as u
from astropy.coordinates import Angle

from .campaign import contact_indices
from .geometry import (
    ATMOSPHERE_RADIUS_M,
    RAY_MODEL,
    REFERENCE_KM,
    SCALE_HEIGHT_M,
    SEA_LEVEL_COLUMN_M,
    SEA_LEVEL_HPA,
    fresnel_length,
)
from .ground import GLO90_NOTICE, elevation_accuracy, surface_record
from .station_tracks import contact_edge_difference_m
from .templating import aperture_height, display_utc


@dataclass(frozen=True)
class ModelNote:
    label: str
    text: str
    links: tuple[tuple[str, str], ...] = ()
    displacements: tuple[tuple[str, str, str], ...] = ()
    comparison: str = "Comparison"


def height_source_label(site):
    source = site.get("height_source")
    sample = site.get("mapped_surface") or {}
    if source and source == sample.get("source"):
        return surface_record(sample).get("dataset") or source
    return surface_record({"source": source or ""}).get("dataset") or source


def elevation_credits(stations):
    """Credit all station heights shown on the map, including inactive stations."""
    credits = set()
    for station in stations:
        sample = station.get("mapped_surface") or {}
        if sample.get("provider") == "Open-Meteo":
            credits.add("Elevation data via Open-Meteo (open-meteo.com).")
        for source in (
            station.get("height_source"),
            sample.get("source"),
            ((station.get("sightline") or {}).get("surface") or {}).get("source"),
        ):
            if not source or source in ("manual", "reference"):
                continue
            if source in (
                "GeoBasis-DE / LGB DGM1 (dl-de/by-2-0); BKG GCG2016 (CC BY 4.0)",
                "© GeoBasis-DE / LGB, dl-de/by-2-0 · BKG GCG2016 (CC BY 4.0)",
            ):
                credits.add(
                    "DGM1 · © GeoBasis-DE / LGB (dl-de/by-2-0) · BKG GCG2016 (CC BY 4.0). "
                    + elevation_accuracy("GeoBasis-DE / LGB DGM1")
                )
                continue
            accuracy = elevation_accuracy(source)
            if (
                source == "Copernicus GLO-90"
                or source.startswith("Copernicus GLO-90 surface estimate (")
                and source.endswith(") with NGA EGM2008. " + GLO90_NOTICE)
            ):
                # The project carries each tile ID; the sheet needs one provider notice.
                credits.add(
                    "GLO-90 · Copernicus global 90 m surface model, including vegetation and buildings. "
                    f"{accuracy} NGA EGM2008 geoid. {GLO90_NOTICE}"
                )
                continue
            if source == sample.get("source"):
                label = sample.get("dataset")
                if label == "DGM1" and source.startswith("GeoBasis-DE / LGB DGM1"):
                    source = (
                        f"DGM1 · Digitales Geländemodell, 1 m bare-earth grid. {source}"
                    )
                elif label and label != source:
                    source = f"{label} · {source}"
            credits.add(f"{source} {accuracy}" if accuracy else source)
    return sorted(credits)


def model_sources(campaign, predicted):
    event = campaign.get("inputs", {}).get("event", {})
    site = next(
        (s for s in predicted if s["name"] == campaign.get("active_station")), None
    )
    circumstances = campaign.get("circumstances", {})
    provenance = campaign.get("provenance", {})
    ray = [
        *astrometry_notes(campaign, event, circumstances),
        *light_path_notes(campaign, event, circumstances),
    ]
    if steps := circumstances.get("aperture_enu_m_per_m"):
        where = f"station {site['name']}" if site else "the mean-limit origin"
        ray.append(
            ModelNote(
                "Aperture positioning",
                f"Ray displacement at closest approach for each independent 1 m move of the aperture at {where}.",
                displacements=tuple(
                    (direction, f"{outward:+.2f}", f"{clockwise:+.2f}")
                    for direction, (outward, clockwise) in zip(
                        ("East", "North", "Up"), steps, strict=True
                    )
                ),
                comparison="Aperture move",
            )
        )
    references = []
    if reference := reference_geometry(campaign):
        references.append(ModelNote("Reference geometry", reference))
    references.extend(event_references(event))
    if time := provenance.get("computed_utc"):
        references.append(ModelNote("Calculated at", time))
    return [
        ("Stellar ray at the Moon", ray),
        (
            "Skyline and contact interpretation",
            [
                *terrain_notes(campaign, site, circumstances),
                *aperture_notes(predicted, circumstances),
            ],
        ),
        ("Prediction record", references),
    ]


def duration_range(seconds):
    low, high = min(seconds), max(seconds)
    scale, unit = (1000, "ms") if low < 0.01 else (1, "s")
    values = [
        np.format_float_positional(v * scale, precision=2, fractional=False, trim="-")
        for v in (low, high)
    ]
    return f"{values[0]}–{values[1]} {unit}"


def aperture_notes(stations, circumstances):
    warnings = {
        s["terrain_error_warning"] for s in stations if s.get("terrain_error_warning")
    }
    for warning in sorted(warnings):
        yield ModelNote("Lunar height errors", warning)
    lunar = [
        v["shift_s"]
        for s in stations
        for p in s.get("terrain_contact_errors", [])
        for v in p
        if v and isinstance(v["shift_s"], (float, int))
    ]
    if lunar:
        yield ModelNote(
            "Lunar height sensitivity",
            f"Shifting the skyline by the projected crest pixel RMS gives absolute contact-time changes of {duration_range(lunar)} across the array.",
        )
    optical = [
        v for s in stations for p in s.get("fresnel_s", []) for v in p if v is not None
    ]
    if optical or "light_time_s" in circumstances:
        text = "For a point source at a sharp edge"
        if "light_time_s" in circumstances:
            length = fresnel_length(circumstances["light_time_s"])
            text += f", one Fresnel length at 550 nm is {length:.1f} m"
        if optical:
            text += f", with crossing times of {duration_range(optical)} normal to regular edges across the array"
        yield ModelNote(
            "Optical transition",
            text + ".",
        )


def astrometry_notes(campaign, event, circumstances):
    if star := campaign.get("star"):
        catalogue = event.get("star", {})
        text = star + "."
        if cut := campaign.get("stellar_cut"):
            text += (
                f" The stellar catalogue contributes up to {max(cut['sigma_m']):.2g} m (1σ) "
                "to ray height at matched limb angle over this scan."
            )
        elif errors := catalogue.get("position_errors_mas") or catalogue.get(
            "astrometry_errors"
        ):
            text += (
                f" At catalogue epoch {catalogue['epoch_year']:g}, position uncertainties "
                f"(RA*, Dec) are {errors[0]:.2g} and {errors[1]:.2g} mas."
            )
        if "space_motion_m" in circumstances and "ray_shifts_m" not in circumstances:
            text += f" At lunar range the adopted space motion shifts the ray {circumstances['space_motion_m']:.2g} m since the catalogue epoch."
            if catalogue.get("parallax_mas") or not catalogue:
                text += (
                    f" Stellar parallax shifts it {circumstances['parallax_m']:.2g} m."
                )
        origin = event.get("star", {}).get("provenance", {})
        links = ()
        if str(origin.get("url", "")).startswith(("https://", "http://")):
            links = ((origin.get("provider", "Catalogue record"), origin["url"]),)
        assumed = origin.get("assumed", [])
        if "pm_ra_cosdec_mas_yr" in assumed or "pm_dec_mas_yr" in assumed:
            text += " Missing proper-motion components were set to zero."
        if "rv_km_s" in assumed and event["star"].get("parallax_mas"):
            text += " Adopted radial velocity 0 km/s (unavailable in catalogue)."
        if origin.get("unreliable_astrometry"):
            text += " Gaia flags this astrometry as unreliable. Check the target solution before placing stations."
        yield ModelNote("Star", text, links)
    if orientation := campaign.get("earth_orientation"):
        text = (
            "IAU precession–nutation with Earth rotation and polar motion from "
            f"IERS ({orientation})."
        )
        if "ut1_error_ms" in circumstances:
            text += f" Daily UT1 uncertainty {circumstances['ut1_error_ms']:.2g} ms ({circumstances['ut1_site_error_m']:.2g} m east–west at this latitude)."
        elif "ut1_minus_utc_ms" in circumstances:
            text += f" UT1−UTC {circumstances['ut1_minus_utc_ms']:+.3g} ms shifts the aperture {circumstances['ut1_applied_east_m']:+.3g} m east relative to using UTC for rotation."
        if errors := circumstances.get("pole_errors_mas"):
            text += f" Daily polar-motion uncertainties (x, y) are {errors[0]:.2g} and {errors[1]:.2g} mas"
            if shifts := circumstances.get("pole_site_errors_m"):
                text += f" ({shifts[0]:.2g} and {shifts[1]:.2g} m at the aperture, separately)"
            text += "."
        elif "pole_offset_mas" in circumstances:
            text += f" Applied polar-motion tilt {circumstances['pole_offset_mas']:.3g} mas."
        yield ModelNote(
            "Earth orientation", text, (("IERS data", "https://datacenter.iers.org/"),)
        )
    if "de440s.bsp" in event.get(
        "astronomy_sha256", campaign.get("inputs", {}).get("kernels", [])
    ):
        text = "DE440s orbit and DE440 orientation at lunar passage, one Moon-centre light time before reception"
        text += (
            f" ({circumstances['light_time_s']:.3f} s)."
            if "light_time_s" in circumstances
            else "."
        )
        if "ray_shifts_m" in circumstances:
            text += f" Lunar rotation during light travel changes the reference-sphere terrain sampling point by {circumstances['light_time_rotation_m']:.2g} m at fixed ray."
        elif "light_time_translation_km" in circumstances:
            text += (
                f" Over that time the barycentric centre moves {circumstances['light_time_translation_km']:.2g} km across "
                f"the ray and rotation moves the limb location {circumstances['light_time_rotation_m']:.2g} m on the surface."
            )
        yield ModelNote(
            "Moon",
            text,
            (
                (
                    "NAIF kernels",
                    "https://naif.jpl.nasa.gov/pub/naif/generic_kernels/",
                ),
            ),
        )


def light_path_notes(campaign, event, circumstances):
    if campaign.get("ray_model") in (
        "solar-monopole-midpoint",
        RAY_MODEL,
    ):
        text = "Solar gravitational deflection is evaluated to first order at the midpoint of the Earth–Moon chord."
        shifts = circumstances.get("ray_shifts_m")
        if not shifts and "solar_bending_m" in circumstances:
            text += f" This shifts the ray intercept at the Moon {circumstances['solar_bending_m']:.2g} m away from the projected Sun relative to the undeflected ray through the aperture."
        altitude = circumstances.get("altitude_deg")
        if "air_offset_radial_m" in circumstances:
            radial, tangent = (
                circumstances["air_offset_radial_m"],
                circumstances["air_offset_tangential_m"],
            )
            amplitude = math.hypot(radial, tangent)
            reading = event.get("pressure_reading")
            model = "pressure-scaled atmosphere" if reading else "standard atmosphere"
            if "model_pressure_hpa" in circumstances:
                model += f" ({circumstances['model_pressure_hpa']:.0f} hPa at aperture height)"
            if shifts:
                text += f" Adopted {model}."
            else:
                text += (
                    f" At closest approach the {model} displaces the ray at the Moon "
                    f"by {amplitude:.1f} m relative to vacuum for this aperture "
                    f"({abs(radial):.1f} m {'outward' if radial >= 0 else 'inward'}, "
                    f"{abs(tangent):.1f} m {'clockwise' if tangent >= 0 else 'counterclockwise'} "
                    "about the lunar centre, celestial north up and east left)."
                )
            if campaign["ray_model"] == RAY_MODEL:
                text += (
                    " Lateral displacement uses the first moment of curvature along the vacuum ray. "
                    f"Refractivity falls exponentially above a sphere of radius {ATMOSPHERE_RADIUS_M / 1000:,.0f} km "
                    f"with scale height {SCALE_HEIGHT_M / 1000:g} km and vertical integral "
                    f"{SEA_LEVEL_COLUMN_M:g} m at {SEA_LEVEL_HPA:g} hPa, proportional to aperture pressure."
                )
            if reading:
                text += (
                    f" Measured {reading['hpa']:g} hPa at {reading['latitude']:.5f}°, "
                    f"{reading['longitude']:.5f}°, {reading['height']:g} m ({reading['utc']})."
                )
            elif circumstances.get("model_pressure_hpa"):
                text += f" Raising aperture pressure by 10 hPa adds {amplitude * 10 / circumstances['model_pressure_hpa']:.2g} m toward projected zenith."
            if altitude is not None and altitude < 10:
                text += " Near the horizon the first-order atmosphere is poorly constrained."
        elif campaign["ray_model"] == "solar-monopole-midpoint":
            text += " This prediction used a vacuum ray."
        yield ModelNote("Light path", text)
        if shifts:
            station = campaign.get("active_station")
            where = f"station {station}" if station else "the mean-limit origin"
            if instant := campaign.get("closest_approach"):
                where += f" ({display_utc(instant)})"
            terms = (
                ("space_motion", "Star direction at event epoch − at catalogue epoch"),
                ("parallax", "Topocentric − barycentric star direction"),
                ("solar_bending", "Sun-deflected ray − undeflected ray"),
                ("atmosphere", "Ray through atmosphere − vacuum ray"),
                (
                    "lunar_centre",
                    "Ray relative to passage centre − ray relative to reception centre",
                ),
            )
            yield ModelNote(
                "Ray displacement",
                f"Signed changes in the Moon-centred plane at closest approach for {where}, "
                "holding the aperture and reception UTC fixed. Outward is away from the lunar centre. Clockwise is viewed with "
                "celestial north up and east left. The last row changes the reference centre.",
                displacements=tuple(
                    (label, *(format_displacement(v) for v in shifts[key]))
                    for key, label in terms
                ),
            )


def format_displacement(value):
    """Signed metres, with ordinary notation for kilometre-scale shifts."""
    digits = 0 if value == 0 else max(0, 1 - math.floor(math.log10(abs(value))))
    return f"{value:+,.{digits}f}".replace("-", "−")


def terrain_notes(campaign, site, circumstances):
    terrain = campaign["source"]
    terrain_links = ()
    if terrain.startswith(
        ("Adjusted south-polar LOLA", "Adjusted north-polar LOLA", "Global LOLA")
    ):
        terrain += f" Reference radius {REFERENCE_KM:,.1f} km. At each lunar angle the skyline is the outermost terrain projected parallel to the stellar ray. Search tolerance 0.25 m on the interpolated surface."
        heights = [
            entry["height_m"]
            for pair in (site or {}).get("terrain_contact_errors", [])
            for entry in pair
            if entry
        ]
        if heights:
            terrain += f" Available native pixel-height RMS at contact crests spans {min(heights):.2g}–{max(heights):.2g} m."
        elif site and contact_indices(site):
            terrain += " Crest-height RMS at the contacts is unavailable."
        if terrain.startswith("Global"):
            terrain_links = (
                ("PDS grid", "https://pds-geosciences.wustl.edu/missions/lro/lola.htm"),
            )
        elif terrain.startswith("Adjusted north"):
            terrain_links = (
                ("NASA north-polar grid", "https://pgda.gsfc.nasa.gov/products/98"),
            )
        else:
            terrain_links = (
                ("NASA grids", "https://pgda.gsfc.nasa.gov/products/90"),
                ("Height errors", "https://doi.org/10.3847/PSJ/acf3e1"),
            )
    if field := campaign.get("crests"):
        terrain += f" Interior crest sampling is approximately {field['depth_step_m']:.2g} m in depth and {field['time_step_s']:.2g} s in time"
        if "prominence_m" in field:
            terrain += f" with minimum prominence {field['prominence_m']:.0f} m"
        terrain += "."
        if field.get("partial"):
            terrain += " The DEM crop covers only part of the crest search."
    yield ModelNote("Terrain", terrain, terrain_links)
    if site and campaign.get("station_limb_tracks"):
        difference = contact_edge_difference_m(campaign)
        if difference is not None:
            yield ModelNote(
                "Shared skyline",
                f"At the other stations’ predicted contacts, the largest absolute height "
                f"difference between the stellar ray and station {site['name']}’s skyline "
                f"at the same lunar axis angle is {difference:.2g} m.",
            )
    timing = []
    if dt := campaign.get("station_step_seconds"):
        timing.append(
            f"Contact times are interpolated between clearance samples spaced {dt:g} s apart."
        )
        if comparison := (site or {}).get("sampling_comparison"):
            coarse, fine = int(comparison["coarse_intervals"]), len(site["dark"])
            count = f"{fine} → {coarse}" if coarse != fine else f"{fine} at both steps"
            timing.append(
                f"Dark interval count with a {comparison['coarse_step_s']:g} s check grid: {count}."
            )
            if "max_contact_shift_s" in comparison:
                timing.append(
                    f"Maximum absolute time difference of contacts paired in time order {1000 * comparison['max_contact_shift_s']:.2g} ms."
                )
    if timing:
        yield ModelNote("Contact timing", " ".join(timing))
    if not site and campaign.get("transect") and not campaign.get("active_station"):
        yield ModelNote(
            "Graze limit reference height",
            f"{aperture_height(campaign['transect'][0]['height'])} m above the reference ellipsoid.",
        )


def event_references(event):
    links = []
    references = event.get("references", [])
    for label, url in (
        references.items()
        if isinstance(references, dict)
        else (("", url) for url in references)
    ):
        parts = urlsplit(url)
        if parts.scheme in ("https", "http") and parts.hostname:
            catalogue = parse_qs(parts.query).get("-source")
            label = label or (
                f"VizieR · {catalogue[0]}"
                if catalogue
                else f"{parts.hostname} · {Path(parts.path).name}"
            )
            links.append((label, url))
    if links:
        yield ModelNote("Event references", "", tuple(links))
    if path := event.get("published_path"):
        label = str(path["filename"])
        if "number" in path:
            label += f" · entry {path['number']}"
        if path.get("companion_note"):
            label += f". Published component information: {path['companion_note']}"
        yield ModelNote("Published path", label)


def profile_caption(campaign, *, separate_tracks=False):
    field_station = campaign.get("active_station")
    notes = []
    if "relief" in campaign:
        ray = (
            f"station {field_station}’s stellar ray"
            if field_station
            else "the reference stellar ray"
        )
        notes.append(
            f"Zero follows {ray}. Terrain above a station’s ray hides the star."
        )
        if track := campaign.get("axis_angle_track"):
            time, angle = np.asarray(track).T
            if time[-1] > time[0]:
                sweep = np.unwrap(np.radians(angle))
                speed = (
                    1000
                    * REFERENCE_KM
                    * abs(sweep[-1] - sweep[0])
                    / (time[-1] - time[0])
                )
                notes.append(
                    f"Mean along-limb scan speed on the reference circle is {speed:,.0f} m/s over the plotted interval."
                )
        if campaign.get("station_limb_tracks"):
            if separate_tracks:
                notes.append(
                    "The separate station-track panel uses height above the reference sphere."
                )
            elif len(campaign["stations"]) > 1:
                notes.append(
                    "Dashed tracks show the other stations’ rays at matching lunar axis angles."
                )
            notes.append(
                "Ticks mark each station’s predicted contacts. The number beside its timeline row counts those contacts."
            )
    if any("dark" in site for site in campaign["stations"]):
        notes.append(
            "Timeline bars show when each station’s own skyline hides the star."
        )
    elif placement := campaign.get("placement"):
        notes.append(placement)
    if any(any(site.get("clipped", [])) for site in campaign["stations"]):
        notes.append("Arrowheads mark intervals continuing beyond the time window.")
    if campaign.get("inputs", {}).get("event", {}).get("observations"):
        notes.append(
            "Observed rows show reported intervals. Recording coverage between them is unknown."
        )
    return " ".join(notes)


def observing_summary(campaign, table_sites, epoch):
    fraction = epoch.microsecond / 1e6
    site = next(
        (s for s in table_sites if s["name"] == campaign.get("active_station")), None
    )
    if site:
        note = f"Station {site['name']}"
        if all(key in site for key in ("latitude", "longitude", "height")):
            note += f" · WGS84 aperture {site['latitude']:.5f}°, {site['longitude']:.5f}°, ellipsoidal height {aperture_height(site['height'])} m"
        if instant := campaign.get("closest_approach"):
            note += f"\nClosest approach {display_utc(instant)}"
    else:
        note = "Station array"
    windows = [s["window"] for s in ([site] if site else table_sites) if "window" in s]
    if windows:
        first = math.floor(min(a for a, _ in windows) + fraction)
        last = math.ceil(max(b for _, b in windows) + fraction)
        origin = epoch.replace(microsecond=0)
        start, end = (origin + timedelta(seconds=t) for t in (first, last))
        end_format = "%H:%M:%S" if start.date() == end.date() else "%Y-%m-%d %H:%M:%S"
        note += f" · {'Station' if site else 'Array'} prediction window {start:%Y-%m-%d %H:%M:%S}–{end.strftime(end_format)} UTC"
    if "circumstances" in campaign:
        c = campaign["circumstances"]
        if "altitude_deg" in c and "azimuth_deg" in c:
            note += f"\nStar at closest approach · airless altitude {c['altitude_deg']:.2f}°, azimuth {c['azimuth_deg']:.2f}°"
        if "sun_altitude_deg" in c:
            note += f" · Sun altitude {c['sun_altitude_deg']:+.0f}°"
        if cusp := c.get("solar_cusp_angle"):
            note += f" · Cusp angle {cusp['degrees']:.1f}° from the {cusp['cusp']} cusp"
        if (gap := c.get("bright_limb_gap_arcsec")) is not None:
            separation = f"{gap:.0f} arcsec" if gap < 60 else f"{gap / 60:.1f} arcmin"
            note += f" · Smooth limb to sunlit surface {separation}"
        if "disc_illuminated_fraction" in c:
            note += f" · Lunar disc {c['disc_illuminated_fraction']:.0%} illuminated"
        if (
            not campaign.get("lunar_origin_deg")
            and (lat := c.get("limb_latitude_deg")) is not None
        ):
            note += f" · Smooth-limb latitude {abs(lat):.2f}°{'N' if lat >= 0 else 'S'}"
    return note


def reference_geometry(campaign):
    parts = []
    if frame := campaign.get("offset_reference"):
        parts.append(
            f"WGS84 origin {frame['latitude']:.5f}°, {frame['longitude']:.5f}°, ellipsoidal height {aperture_height(frame['height'])} m · cross-track azimuth {frame['azimuth_deg']:.1f}°"
        )
    elif transect := campaign.get("transect"):
        zero = transect[0]
        parts.append(
            f"Cross-track zero {zero['latitude']:.5f}°, {zero['longitude']:.5f}° (WGS84)"
        )
    if sky := campaign.get("star_radec_deg"):
        ra = Angle(sky[0], u.deg).to_string(unit=u.hourangle, precision=1, pad=True)
        dec = Angle(sky[1], u.deg).to_string(
            sep=("°", "′", "″"), precision=0, alwayssign=True
        )
        parts.append(
            f"Closest approach at the WGS84 origin {display_utc(campaign['reference_closest_approach'])}"
            f" · Star (topocentric astrometric, ICRF) RA {ra}, Dec {dec}"
        )
        alt, az = campaign["star_altaz_deg"]
        parts.append(f"Airless altitude {alt:.2f}°, azimuth {az:.2f}°")
    if origin := campaign.get("lunar_origin_deg"):
        lat, lon = origin
        parts.append(
            f"Mean-limb map origin (selenographic) {abs(lat):.3f}°{'N' if lat >= 0 else 'S'}, "
            f"{abs(lon):.3f}°{'E' if lon >= 0 else 'W'}"
        )
    return " · ".join(parts)
