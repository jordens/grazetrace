"""Render the web workbench and its self-contained station sheets."""

import base64
from functools import cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

PACKAGE = Path(__file__).parent
templates = Environment(
    loader=FileSystemLoader(PACKAGE / "templates"),
    autoescape=select_autoescape(("html",)),
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)
templates.policies["json.dumps_kwargs"] = {"allow_nan": False, "separators": (",", ":")}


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


def render_page(name, *, standalone=False, desktop=None, **context):
    return templates.get_template(name).render(
        standalone=standalone, desktop=desktop, **context
    )
