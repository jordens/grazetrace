"""Software and reference data used to produce an issued prediction."""

import hashlib
import json
import platform
import sys
from datetime import UTC, datetime
from functools import cache
from importlib.metadata import version
from pathlib import Path

import rasterio
import spiceypy as spice

from .fetch import FILES
from .geometry import LUNAR_FRAME, geodetic_coordinates
from .identity import generator, revision


def astrometric_state(star):
    """Canonical catalogue inputs to stellar propagation, in replay digest order."""
    astrometry = (
        "epoch_year",
        "ra_deg",
        "dec_deg",
        "pm_ra_cosdec_mas_yr",
        "pm_dec_mas_yr",
        "parallax_mas",
        "rv_km_s",
    )
    # Browser JSON can spell the same measurement as an integer or signed zero.
    return [float(star.get(k) or 0) + 0.0 for k in astrometry]


def replay_fingerprint(event, stations, epoch, model):
    """Identify the physical inputs and clocks used for a station sequence."""
    inputs = {
        "model": model,
        "event_epoch": event["epoch"],
        "clock": epoch,
        "star": astrometric_state(event["star"]),
        "pressure": [
            float(event["pressure_reading"][k]) + 0.0 for k in ("hpa", "height")
        ]
        if "pressure_reading" in event
        else None,
        "sampling": {k: float(v) for k, v in event["sampling"].items()},
        "astronomy": event["astronomy_sha256"],
        "terrain": event["terrain_sha256"],
        "stations": {
            s["name"]: [float(value) + 0.0 for value in geodetic_coordinates(s)]
            for s in stations
        },
    }
    encoded = json.dumps(inputs, sort_keys=True, allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def prediction_provenance(terrain, astronomy, *, stellar_epoch_utc, used_height_errors):
    hashes = {**astronomy, **terrain.checksums}
    sources = {}
    for url, checksum in FILES.items():
        name = Path(url).name
        if hashes.get(name) == checksum:
            sources[name] = url
    result = {
        "generator": generator(),
        "computed_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "software": prediction_software(),
        "reference_files": sources,
        "stellar_propagation_epoch_utc": stellar_epoch_utc,
        "lunar_frame": LUNAR_FRAME,
    }
    if terrain.parent_url:
        result["lunar_dem_parent"] = terrain.parent_url
    if used_height_errors:
        result["lunar_error_file"] = terrain.error_path.name
    return result


@cache
def prediction_software():
    """Identify the running numerical stack without recording local paths."""
    packages = (
        "grazetrace",
        "astropy",
        "numpy",
        "scipy",
        "spiceypy",
        "pyerfa",
        "rasterio",
    )
    software = {
        "grazetrace_revision": revision(),
        "python": platform.python_version(),
        "cspice": spice.tkvrsn("TOOLKIT"),
        "gdal": rasterio.__gdal_version__,
        **{p: version(p) for p in packages},
    }
    if getattr(sys, "frozen", False):
        with Path(sys.executable).open("rb") as binary:
            software["executable_sha256"] = hashlib.file_digest(
                binary, "sha256"
            ).hexdigest()
    else:
        digest = hashlib.sha256()
        for module in sorted(Path(__file__).parent.glob("*.py")):
            digest.update(
                module.name.encode()
                + b"\0"
                + hashlib.sha256(module.read_bytes()).digest()
            )
        software["python_sources_sha256"] = digest.hexdigest()
    return software
