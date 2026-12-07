"""Direct solar-centre visibility on the lunar surface in the observer's limb section."""

import numpy as np
import spiceypy as spice

from .geometry import unit
from .shadow import depth_meridians


def front_surface_angles(height, angle, upper, levels):
    """First Earthward crossing of each displayed height, interpolated in depth angle."""
    known = np.isfinite(height)
    envelope = np.maximum.accumulate(np.where(known, height, -np.inf))
    right = np.searchsorted(envelope, levels)
    hit = (right > 0) & (right < len(angle))
    right = np.clip(right, 1, len(angle) - 1)
    left = right - 1
    missing_bound = np.maximum.accumulate(np.where(known, -np.inf, upper))
    unknown = (missing_bound[right] >= levels) | (hit & ~known[left])
    valid = hit & ~unknown
    beta = np.full(len(levels), np.nan)
    a, b = left[valid], right[valid]
    fraction = (levels[valid] - height[a]) / (height[b] - height[a])
    beta[valid] = angle[a] + fraction * (angle[b] - angle[a])
    return beta, unknown


def sunlight(terrain, origin, toward_sun):
    """Sample direct solar-centre rays in the DEM frame: 1 clear, 0 blocked, -1 missing."""
    step_m = terrain.sun_step_m
    state = np.full(len(origin), -1, dtype=np.int8)
    active = np.flatnonzero(np.isfinite(origin).all(axis=1))
    # Resolve the launch slope before marching at the terrain sampling scale.
    distances = step_m * np.array([1 / 128, 1 / 32, 1 / 8, 1 / 2, 1])
    while active.size:
        positions = origin[active, None] + toward_sun[active, None] * distances[:, None]
        radii = np.linalg.norm(positions, axis=2)
        inside = radii <= terrain.outer_radius
        surface = np.full(radii.shape, np.nan)
        surface[inside] = terrain.display_radii(positions[inside] / radii[inside, None])
        blocked = np.any(surface > radii + 1e-6, axis=1)
        missing = np.any(inside & ~np.isfinite(surface), axis=1)
        escaped = ~inside[:, -1]
        state[active[blocked]] = 0
        state[active[escaped & ~blocked & ~missing]] = 1
        active = active[~(escaped | blocked | missing)]
        distances = distances[-1] + step_m * np.arange(1, 33)
    return state


def skyline_illumination(terrain, projected, ray, epochs, relief, depth):
    """Trace sunlight from the actual terrain point attaining each sampled limb maximum."""
    radius = np.linalg.norm(projected, axis=1) + relief / 1000
    crest = radius[:, None] * unit(projected) + depth[:, None] * ray / 1000
    sun, _ = spice.spkpos("SUN", epochs, "J2000", "LT", "MOON")
    radial, direction = depth_meridians(crest, unit(sun - crest), epochs)
    sine = np.sum(radial * direction, axis=1)
    altitude_range = np.degrees(np.arcsin(np.clip([sine.min(), sine.max()], -1, 1)))
    origin = radial * terrain.display_radii(radial)[:, None]
    return altitude_range.tolist(), sunlight(terrain, origin, direction).tolist()
