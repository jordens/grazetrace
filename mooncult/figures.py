"""Drawing scale for figures displayed at the same report width."""

from itertools import count
from string import ascii_uppercase

from matplotlib import colormaps
from matplotlib.figure import Figure
from matplotlib.ticker import AutoMinorLocator

SKYLINE_WIDTH = 0.55
CUT_WIDTH = 0.9


def station_labels(stations):
    """Keep existing array letters and assign unused labels to named instruments."""
    names = [s["name"] for s in stations]
    reserved = {
        name
        for name in names
        if (len(name) == 1 and name in ascii_uppercase) or name.isdecimal()
    }
    codes = (ascii_uppercase[i] if i < 26 else str(i + 1) for i in count())
    available = (code for code in codes if code not in reserved)
    return {name: name if name in reserved else next(available) for name in names}


def station_colours(campaign):
    """Keep instrument colours in array order across plots and station selections."""
    palette = colormaps["Dark2"].colors
    if len(campaign["stations"]) > len(palette):
        shades = colormaps["tab20"].colors
        palette = shades[::2] + shades[1::2]
    return {
        site["name"]: palette[i % len(palette)]
        for i, site in enumerate(campaign["stations"])
    }


def report_figure(height):
    return Figure(figsize=(10.5, height), layout="constrained")


def height_axis(axis, arcsec_per_km, *, above):
    """Pair the two height rulers at the selected station's reference range."""
    axis.set_ylabel(f"Above {above} (km)")
    if not arcsec_per_km:
        return
    angle = axis.secondary_yaxis(
        "left",
        functions=(lambda km: km * arcsec_per_km, lambda arc: arc / arcsec_per_km),
    )
    angle.spines["left"].set_position(("outward", 60))
    angle.set_ylabel("≈ arcsec")


def reading_grid(axis):
    """Horizontal scale shared by time and placement plots."""
    axis.set_axisbelow(True)
    axis.xaxis.set_minor_locator(AutoMinorLocator(2))
    axis.grid(axis="x", which="major", linewidth=0.5, color="0.80")
    axis.grid(axis="x", which="minor", linewidth=0.35, color="0.89")
    left, right = axis.get_xlim()
    if left <= 0 <= right:
        axis.axvline(0, color="0.35", linewidth=0.8, zorder=1.8)


def mark_extremum(axis, x, y, kind):
    return axis.scatter(
        x,
        y,
        s=10,
        facecolors="#222" if kind == "penetration" else "none",
        edgecolors="#222",
        linewidths=0.7,
        zorder=5,
        label="Max " + kind,
        gid="max-" + kind,
    )
