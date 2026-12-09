"""First-order catalogue errors in the local time/height coordinates of the cut."""

import numpy as np
import spiceypy as spice
from astropy import units as u
from astropy.time import Time

from .geometry import shadow_track, unit


def stellar_cut(seconds, epoch_offset, modes):
    """Uncertainty band at campaign times from the correlated catalogue modes."""
    return {
        "time": (seconds + epoch_offset).tolist(),
        "sigma_m": np.linalg.norm(modes[1], axis=1).tolist(),
        "max_along_seconds": float(np.linalg.norm(modes[0], axis=1).max()),
    }


def cut_errors(catalogue, epoch, site, times, star, pressure_scale=1.0):
    """Return shared catalogue-error modes (time in seconds, height in metres).

    The same five unit-variance modes drive all epochs and stations. The local
    chart assumes a translating profile over the equivalent small time shift.
    """
    if (
        "astrometry_errors" not in catalogue
        and "astrometry_correlations" not in catalogue
    ):
        return None
    errors = np.asarray(catalogue["astrometry_errors"], dtype=float)
    correlations = np.asarray(catalogue["astrometry_correlations"], dtype=float)
    if (
        errors.shape != (5,)
        or correlations.shape != (10,)
        or not (
            np.isfinite(errors).all()
            and (errors >= 0).all()
            and np.isfinite(correlations).all()
        )
    ):
        raise ValueError("supply five finite catalogue errors and ten correlations")
    corr = np.eye(5)
    iu = np.triu_indices(5, 1)
    corr[iu] = corr[iu[::-1]] = correlations
    values, vectors = np.linalg.eigh(corr)
    if values.min() < -1e-10:
        raise ValueError("catalogue correlation matrix must be positive semidefinite")
    # Symmetric square root keeps the mode basis fixed even for repeated eigenvalues.
    modes = errors[:, None] * ((vectors * np.sqrt(values.clip(0))) @ vectors.T)

    p, ray, et = shadow_track(site, times, star, pressure_scale=pressure_scale)
    radial = unit(p)
    tangent = np.cross(ray, radial)
    dt = (times - times[0]).to_value(u.s)
    velocity = np.gradient(p * 1000, dt, axis=0)
    tangential_speed = np.sum(velocity * tangent, axis=1)
    if np.min(abs(tangential_speed)) < 1 or np.any(
        tangential_speed * tangential_speed[0] <= 0
    ):
        return None

    reception = (times.tdb - Time("J2000", scale="tdb")).to_value(u.s)
    earth, _ = spice.spkpos("EARTH", reception, "J2000", "NONE", "SSB")
    observer = earth + site.get_gcrs_posvel(times)[0].xyz.to_value(u.km).T
    moon, _ = spice.spkpos("MOON", et, "J2000", "NONE", "SSB")
    lever = np.sum((moon - observer) * ray, axis=1) * 1000 * u.mas.to(u.rad)
    ra, dec = np.radians([catalogue["ra_deg"], catalogue["dec_deg"]])
    east = np.array([-np.sin(ra), np.cos(ra), 0])
    north = np.array(
        [-np.cos(ra) * np.sin(dec), -np.sin(ra) * np.sin(dec), np.cos(dec)]
    )
    years = epoch.tcb.jyear - catalogue["epoch_year"]

    def displacement(axis):
        a = axis @ east
        b = axis @ north
        parallax = -np.sum(observer * axis, axis=1) / u.au.to(u.km)
        jacobian = np.column_stack((a, b, parallax, years * a, years * b))
        return lever[:, None] * (jacobian @ modes)

    time_modes = displacement(tangent) / tangential_speed[:, None]
    radial_speed = np.sum(velocity * radial, axis=1)
    height_modes = displacement(radial) - radial_speed[:, None] * time_modes
    return time_modes, height_modes


def contact_modes(time, clearance, intervals, grid, time_modes, height_modes):
    """Linear D/R responses in seconds to the same catalogue modes at every site."""
    result = []
    for pair in intervals:
        roots = []
        for root in pair:
            i = np.searchsorted(time, root)
            if i == 0 or root >= time[-1]:
                roots.append(None)
                continue
            slope = -(clearance[i] - clearance[i - 1]) / (time[i] - time[i - 1])
            if slope == 0:
                roots.append(None)
                continue
            delay, height = (
                np.array([np.interp(root, grid, col) for col in modes.T])
                for modes in (time_modes, height_modes)
            )
            perturbation = height / slope - delay
            # Withhold the linear estimate at a turn or a sharp change of slope.
            span = max(time[i] - time[i - 1], 3 * np.linalg.norm(height / slope))
            edges = root + np.array([-span, span])
            actual = -np.interp(edges, time, clearance)
            expected = slope * (edges - root)
            regular = (
                edges[0] >= time[0]
                and edges[1] <= time[-1]
                and np.all(abs(actual - expected) <= 0.25 * abs(expected))
            )
            roots.append(perturbation if regular else None)
        result.append([v.tolist() if v is not None else None for v in roots])
    return result
