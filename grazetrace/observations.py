"""Sample the predicted skyline at observed contact epochs."""

import numpy as np
from astropy import units as u
from astropy.time import Time

from .geometry import REFERENCE_KM, location, shadow_track
from .shadow import axis_angle, depth_meridians, skyline_radii


def observed_profiles(observations, star, terrain, step, pressure_scale=1.0):
    profiles = []
    for site in observations:
        records = [r for r in site["records"] if r.get("dark") or r.get("observed_s")]
        if not records:
            continue
        instants = []
        for record in records:
            contacts = np.ravel(record.get("observed_s", record.get("dark")))
            tolerance = np.broadcast_to(
                record.get("time_accuracy_s", 0), contacts.shape
            )
            if not np.all(np.isfinite(tolerance)) or np.any(tolerance < 0):
                raise ValueError(
                    "Observation time accuracy must be nonnegative finite seconds."
                )
            instants.append(contacts)
            if tolerance.any():
                instants.extend(
                    contacts + fraction * tolerance
                    for fraction in np.linspace(-1, 1, 9)
                )
        knots = np.concatenate(instants)
        seconds = np.union1d(knots, np.arange(knots.min(), knots.max(), step))
        times = Time(site["epoch"]) + seconds * u.s
        projected, ray, epochs = shadow_track(
            location(site), times, star, pressure_scale=pressure_scale
        )
        radial, direction = depth_meridians(projected, ray, epochs)
        angle = np.degrees(axis_angle(radial, direction))
        angle -= 360 * np.floor(angle[0] / 360)
        if profiles:
            angle += 360 * round((profiles[0]["angle_deg"][0] - angle[0]) / 360)
        ray_height = (np.linalg.norm(projected, axis=1) - REFERENCE_KM) * 1000
        edge = skyline_radii(terrain, radial, direction) - 1000 * REFERENCE_KM
        reports = []
        for record in records:
            contacts = np.ravel(record.get("observed_s", record.get("dark")))
            indices = np.searchsorted(seconds, contacts)
            reports.append(
                {
                    "observer": record["observer"],
                    **({"method": record["method"]} if record.get("method") else {}),
                    "indices": indices.tolist(),
                    **{
                        key: record[key]
                        for key in ("kinds", "observed_minus_calculated_s")
                        if key in record
                    },
                }
            )
            tolerance = np.broadcast_to(
                record.get("time_accuracy_s", 0), contacts.shape
            )
            if tolerance.any():
                clearance = ray_height - edge
                ranges = []
                for t, dt in zip(contacts, tolerance, strict=True):
                    left, right = np.searchsorted(seconds, [t - dt, t + dt])
                    window = clearance[left : right + 1]
                    ranges.append([float(window.min()), float(window.max())])
                reports[-1].update(
                    time_accuracy_s=record["time_accuracy_s"], clearance_range_m=ranges
                )
        profiles.append(
            {
                "site": f"{site['latitude']:.5f}°, {site['longitude']:.5f}°, {site['height']:g} m",
                "angle_deg": angle.tolist(),
                "epoch": site["epoch"],
                "seconds": seconds.tolist(),
                "edge_m": edge.tolist(),
                "ray_m": ray_height.tolist(),
                "records": reports,
            }
        )
    return profiles
