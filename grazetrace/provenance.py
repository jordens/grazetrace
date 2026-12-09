"""Identity of the software that produced an issued prediction."""

import hashlib
import platform
import sys
from functools import cache
from importlib.metadata import version
from pathlib import Path

import rasterio
import spiceypy as spice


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
