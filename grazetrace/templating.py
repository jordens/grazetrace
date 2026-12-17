"""Render the web workbench and its self-contained station sheets."""

import base64
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from .identity import COPYRIGHT, SOURCE, build_label, generator, software_license

PACKAGE = Path(__file__).parent
templates = Environment(
    loader=FileSystemLoader(PACKAGE / "templates"),
    autoescape=select_autoescape(("html",)),
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)
templates.policies["json.dumps_kwargs"] = {"allow_nan": False, "separators": (",", ":")}


def aperture_height(value):
    """Match JavaScript Number.toFixed(2), including exact half-centimetres."""
    return str(
        Decimal.from_float(float(value) or 0.0).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    )


def target_heading(event):
    title = event["title"]
    star = event.get("star") or {}
    if not isinstance(star, dict):
        return title
    mag = star.get("magnitude")
    if mag is None:
        mag = (event.get("published_path") or {}).get("magnitude")
        band = "published mag"
    else:
        band = {
            "G": "G",
            "H": "Hp",
            "U": "UCAC red",
            "X": "visual",
            "T": "V",
            "V": "V",
        }.get(star.get("magnitude_source"), "mag")
    if mag is None:
        return title
    # Older projects sometimes embedded rounded photometry in a title segment.
    # Keep other bands and free-text observer labels.
    existing = {f"{band} {mag:.{places}f}" for places in (1, 2)}
    existing.update(f"{mag:.{places}f} mag" for places in (1, 2))
    parts = [part for part in title.split(" · ") if part not in existing]
    return " · ".join([*parts, f"{band} {mag:.2f}"])


def display_utc(value, *, clock_only=False):
    """UTC for a human-readable time ruler or report, rounded to milliseconds."""
    stamp = datetime.fromisoformat(value) if isinstance(value, str) else value
    stamp = stamp.astimezone(UTC) + timedelta(microseconds=500)
    pattern = "%H:%M:%S" if clock_only else "%Y-%m-%d %H:%M:%S"
    text = stamp.strftime(pattern)
    if ms := stamp.microsecond // 1000:
        text += f".{ms:03d}"
    return text + " UTC"


@cache
def asset_text(path):
    """Inline only publisher-owned resources referenced by a station-sheet template."""
    source = PACKAGE / path
    text = source.read_text(encoding="utf-8")
    if path == "vendor/leaflet/leaflet.css":
        for image in (source.parent / "images").glob("*.png"):
            encoded = base64.b64encode(image.read_bytes()).decode("ascii")
            text = text.replace(
                "images/" + image.name, "data:image/png;base64," + encoded
            )
    if path == "vendor/leaflet/leaflet.js":
        text = text.split("//# sourceMappingURL=")[0]
    return text


templates.globals["asset_text"] = asset_text
templates.globals.update(
    target_heading=target_heading,
    aperture_height=aperture_height,
    build_label=build_label,
    generator=generator,
    software_copyright=COPYRIGHT,
    source_url=SOURCE,
)
templates.globals["software_license"] = software_license


def render_page(name, *, standalone=False, desktop=None, **context):
    return templates.get_template(name).render(
        standalone=standalone, desktop=desktop, **context
    )
