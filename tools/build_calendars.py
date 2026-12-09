"""Build the regional graze calendars and index for GitHub Pages."""

import argparse
from datetime import UTC, datetime
from pathlib import Path

from astropy.time import Time
from astropy.utils import iers

from grazetrace.survey import main as search


def build(directory):
    year = 2027
    faintest = 7.0
    (directory / str(year)).mkdir(parents=True, exist_ok=True)
    links = []
    for region, bounds in (
        ("Europe", (-12, 35, 45, 72)),
        ("North America", (-170, 15, -50, 75)),
        ("Australia", (112, -44, 154, -10)),
        ("New Zealand", (165, -48, 179, -34)),
        ("Japan", (122, 24, 146, 46)),
        ("Southern Africa", (11, -36, 41, -15)),
    ):
        west, south, east, north = bounds
        path = f"{year}/{region.lower().replace(' ', '-')}.html"
        search(
            [
                "--year",
                str(year),
                "--bbox=" + ",".join(map(str, bounds)),
                "--max-vmag",
                str(faintest),
                "--output",
                str(directory / path),
            ]
        )
        links.append(
            f'<li><a href="{path}">{region}</a> · {south}° to {north}° latitude, '
            f"{west}° to {east}° longitude</li>"
        )
    coverage = Time(iers.IERS_A.open(iers.IERS_A_FILE)["MJD"][-1], format="mjd").isot[
        :10
    ]
    today = datetime.now(UTC).date()
    (directory / "index.html").write_text(
        f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Lunar graze calendars · Grazetrace</title>
<style>html {{color-scheme:light dark}} body {{font:1rem/1.6 system-ui;max-width:48rem;margin:auto;padding:1rem}} li {{margin:.7rem 0}}</style>
<main><h1>Lunar graze calendars</h1>
<h2>{year}</h2><p>Stars through magnitude {faintest}. Choose a map, then click near an observing site to find grazing occultations within 100 km.</p>
<ul>{"".join(links)}</ul>
<p>Dates and times are UTC. Negative latitudes are south and negative longitudes are west.</p>
<small>Generated {today} UTC. Bundled Earth-orientation data through {coverage}.</small></main></html>
""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    build(parser.parse_args().directory)
