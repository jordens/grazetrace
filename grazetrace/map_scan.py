"""Transfer the sampled skyline to a local, variable-time ground scan."""

import numpy as np
from astropy import units as u
from shapely import LineString

from .campaign import contact_indices
from .corridor import ground_point
from .geometry import shadow_track
from .shadow import axis_angle, depth_meridians


def scan_clock(stations, reference, normal, scan):
    """Campaign seconds at map centre and ground metres per scan second."""
    roots = np.concatenate([np.ravel(s["dark"])[contact_indices(s)] for s in stations])
    if roots.size > 1 and np.ptp(roots) > 0:
        t = reference.timeline.seconds + reference.shift
        inside = (t >= roots.min()) & (t <= roots.max())
        heights = reference.timeline.clearance_m[inside]
        if heights.size and np.ptp(heights) > 0:
            # At closest approach the time derivative of impact radius is zero.
            instant = reference.centre.reshape(1)
            radii = [
                np.linalg.norm(
                    shadow_track(s, instant, scan.star, scan.pressure_scale)[0]
                )
                for s in (reference.site, ground_point(reference.site, normal, 1000))
            ]
            scale = radii[1] - radii[0]  # km of ray displacement per ground km
            if scale >= 0.1:
                return (roots.min() + roots.max()) / 2, np.ptp(heights) / (
                    scale * np.ptp(roots)
                )
    return reference.shift, 1000 / scan.half_window


def ground_scan(origin, normal, clock, geometry, silhouette, star, pressure):
    """Match skyline angle and projected radius at the map aperture height.

    For each along-track coordinate solve for cross-track position and reception UTC.
    """
    centre, seconds = clock
    time, relief, along = silhouette
    angle, radius = geometry
    if not (np.all(np.diff(angle) > 0) or np.all(np.diff(angle) < 0)):
        return None

    # Simplify in metres before projecting. Keep narrow peaks and both ends.
    vertices = np.asarray(
        LineString(np.column_stack((along, relief)))
        .simplify(0.25, preserve_topology=False)
        .coords
    )
    span, height = vertices.T
    t = np.interp(span, along, time)
    target_angle = np.interp(t, seconds, angle)
    target_radius = np.interp(t, seconds, radius) + height
    up = np.array(
        [
            np.cos(origin.lat.rad) * np.cos(origin.lon.rad),
            np.cos(origin.lat.rad) * np.sin(origin.lon.rad),
            np.sin(origin.lat.rad),
        ]
    )
    base = ground_point(origin, np.cross(up, normal), span)

    def mismatch(offset, clock_s):
        point = ground_point(base, normal, offset)
        sight = shadow_track(point, centre + clock_s * u.s, star, pressure)
        difference = axis_angle(*depth_meridians(*sight)) - target_angle
        arc = ((difference + np.pi) % (2 * np.pi) - np.pi) * target_radius
        return np.column_stack(
            (arc, np.linalg.norm(sight[0], axis=1) * 1000 - target_radius)
        )

    # Local Jacobian in ground metres and seconds. No additional DEM sampling.
    offset = np.zeros_like(t)
    error = mismatch(offset, t)
    jac = np.stack(
        (mismatch(offset + 1, t) - error, mismatch(offset, t + 1) - error), axis=-1
    )
    if np.any(np.abs(np.linalg.det(jac)) < 1e-6):
        return None
    for _ in range(4):
        step = np.linalg.solve(jac, error[..., None])[..., 0]
        offset -= step[:, 0]
        t -= step[:, 1]
        error = mismatch(offset, t)
        if np.max(np.abs(error)) < 0.25:
            points = ground_point(base, normal, offset)
            return np.column_stack(
                (points.lat.deg.round(7), points.lon.deg.round(7), t.round(3))
            ).tolist()
    return None
