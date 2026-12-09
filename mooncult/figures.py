"""Drawing scale for figures displayed at the same report width."""

from matplotlib.figure import Figure
from matplotlib.ticker import AutoMinorLocator

SELECTED_STATION = "#983d26"
OTHER_STATION = "#214a42"


def report_figure(height):
    return Figure(figsize=(10.5, height), layout="constrained")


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
