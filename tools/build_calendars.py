"""Build the regional graze calendars and index for GitHub Pages."""

import argparse
from datetime import UTC, datetime
from pathlib import Path

from astropy.time import Time

from grazetrace.survey import write_calendar
from grazetrace.templating import render_page


def build(directory):
    year = 2027
    faintest = 7.0
    interval = Time(f"{year}-01-01"), Time(f"{year + 1}-01-01")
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
        path = f"{year}/{region.lower().replace(' ', '-')}.html"
        metadata = write_calendar(
            directory / path,
            interval,
            bounds,
            faintest,
            title=f"{region} · {year} lunar grazes",
        )
        links.append((region, path, bounds))
    index = render_page(
        "calendars.html",
        year=year,
        faintest=faintest,
        regions=links,
        generated=datetime.now(UTC).date(),
        eop_end=metadata["eop_end"],
    )
    (directory / "index.html").write_text(index, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    build(parser.parse_args().directory)
