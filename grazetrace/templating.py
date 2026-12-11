"""Render the web workbench and its self-contained station sheets."""

import base64
from datetime import UTC, datetime, timedelta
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
