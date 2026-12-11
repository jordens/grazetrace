"""Sample projected lunar crests and the illuminated face."""

import base64
import zlib

import numpy as np
import spiceypy as spice
from scipy.signal import find_peaks

from .geometry import unit
from .lighting import front_surface_angles, sunlight
from .shadow import depth_meridians


def interior_crests(cut, impact, tan_beta, floor, prominence):
    """Yield (height above ray in m, signed depth in km) for interior maxima."""
    finite = np.isfinite(cut)
    if not finite.any():
        return
    skyline = cut[finite].max()
    runs = np.flatnonzero(np.diff(np.r_[False, finite, False]))
    for start, end in runs.reshape(-1, 2):
        _, peaks = find_peaks(
            cut[start:end], prominence=prominence, plateau_size=(None, None)
        )
        for index in start + peaks["left_edges"]:
            h = cut[index]
            if floor <= h < skyline:
                yield h, (h + impact) * tan_beta[index] / 1000


def projected_crests(terrain, time, projected, ray, epochs, relief, prominence=None):
    """Collect individual crest samples and the separate face-illumination grid."""
    # One column per display sample. A station's contact grid is independent.
    stride = max(1, int(np.ceil(len(time) / 1280)))
    time, projected, ray, epochs = (x[::stride] for x in (time, projected, ray, epochs))
    radial, starward = depth_meridians(projected, ray, epochs)
    impact = np.linalg.norm(projected, axis=1) * 1000
    floor = min(-200, relief.min() - 100)
    ceiling = max(200, relief.max() + 100)
    # Outside this angle even the outer sphere falls below the plot floor.
    band = np.arccos(np.clip((impact.min() + floor) / terrain.outer_radius, -1, 1))
    half = max(2, min(4096, int(np.ceil(band * terrain.outer_radius / 60))))
    angle = np.linspace(-band, band, 2 * half + 1)
    cosine, sine, tangent = np.cos(angle), np.sin(angle), np.tan(angle)
    markers = []
    # Sample the near-side face at report resolution; multiple ridges may overlap
    # at a single time and height. The contact calculation uses its own grid.
    face_columns = np.unique(
        np.linspace(0, len(time) - 1, min(193, len(time))).round().astype(int)
    )
    levels = floor + (np.arange(64) + 0.5) * (ceiling - floor) / 64
    face = np.full((len(face_columns), len(levels)), -2, dtype=np.int8)  # sky
    surface_angles = np.full(face.shape, np.nan)
    if prominence is None:
        prominence = 60.0
    if not np.isfinite(prominence) or prominence < 0:
        raise ValueError("crest_prominence_m must be finite and nonnegative")
    partial = False
    for start in range(0, len(time), 12):
        batch = slice(start, start + 12)
        points = (
            radial[batch, None] * cosine[:, None]
            + starward[batch, None] * sine[:, None]
        )
        radius = terrain.display_radii(points)
        height = radius * cosine - impact[batch, None]
        for j in np.flatnonzero(
            (face_columns >= start) & (face_columns < start + len(height))
        ):
            i = face_columns[j]
            surface_angles[j], missing = front_surface_angles(
                height[i - start],
                angle,
                terrain.outer_radius * cosine - impact[i],
                levels,
            )
            face[j, missing] = -1
        partial |= bool(
            np.any(
                ~np.isfinite(height)
                & (terrain.outer_radius * cosine >= impact[batch, None] + floor)
            )
        )
        for t, cut, base in zip(time[batch], height, impact[batch], strict=True):
            markers.extend(
                (t, h, z)
                for h, z in interior_crests(cut, base, tangent, floor, prominence)
            )
    dt = time[1] - time[0]
    sun, _ = spice.spkpos(
        "SUN", epochs[face_columns], "MOON_ME_DE440_ME421", "LT", "MOON"
    )
    cols, rows = np.nonzero(np.isfinite(surface_angles))
    for start in range(0, len(rows), 256):
        j, k = cols[start : start + 256], rows[start : start + 256]
        i = face_columns[j]
        beta = surface_angles[j, k, None]
        normal = radial[i] * np.cos(beta) + starward[i] * np.sin(beta)
        surface = normal * terrain.display_radii(normal)[:, None]
        face[j, k] = sunlight(terrain, surface, unit(sun[j] * 1000 - surface))
    return {
        "face_sunlight": {
            "time": time[face_columns].tolist(),
            "levels_m": levels.tolist(),
            "pixels": base64.b64encode(zlib.compress(face.T.tobytes())).decode("ascii"),
        },
        "markers": markers,  # (campaign seconds, height in m, depth in km)
        "depth_unit": "km",
        "prominence_m": prominence,
        "depth_step_m": band * terrain.outer_radius / half,
        "time_step_s": dt,
        "partial": partial,
    }


def marker_coordinates(field):
    """Return time (s), height (km) and colour value, including old raster reports."""
    if "markers" in field:
        t, h, depth = np.asarray(field["markers"]).reshape(-1, 3).T
        return t, h / 1000, depth
    data = zlib.decompress(base64.b64decode(field["pixels"]))
    physical = "depth_unit" in field
    pixels = np.frombuffer(data, dtype="<f4" if physical else np.uint8).reshape(
        field["shape"]
    )
    row, col = np.nonzero(np.isfinite(pixels) if physical else pixels)
    left, right, low, high = field["extent"]
    return (
        left + (col + 0.5) * (right - left) / pixels.shape[1],
        (low + (row + 0.5) * (high - low) / pixels.shape[0]) / 1000,
        pixels[row, col],
    )
