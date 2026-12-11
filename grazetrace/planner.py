"""Export a grazing-occultation prediction as a field sheet or scientific figure."""

import argparse
import json
import sys
from pathlib import Path

from .comparison import comparison_figure
from .fetch import default_data_directory
from .identity import generator
from .profile import focus_contacts, profile_figure
from .report import render_report
from .roads import station_roads


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("output", type=Path, help="HTML field plan, SVG or PDF profile")
    plots = parser.add_mutually_exclusive_group()
    plots.add_argument(
        "--transect",
        action="store_true",
        help="draw the nominal placement grid in SVG/PDF",
    )
    plots.add_argument(
        "--comparison",
        action="store_true",
        help="export observed contacts and DEM residuals to SVG/PDF",
    )
    parser.add_argument(
        "--roads",
        type=Path,
        help="local Overture transportation GeoJSON for the field map",
    )
    parser.add_argument("--data", type=Path, help="campaign data directory")
    args = parser.parse_args()
    args.data = args.data or default_data_directory()
    campaign = json.loads(args.campaign.read_text(encoding="utf-8"))
    if args.comparison:
        if args.output.suffix.lower() not in {".svg", ".pdf"} or not campaign.get(
            "observed_profiles"
        ):
            parser.error(
                "--comparison requires SVG/PDF output and a prediction with reduced observations"
            )
        figure = comparison_figure(campaign["observed_profiles"])
    elif args.output.suffix.lower() in {".svg", ".pdf"}:
        figure = profile_figure(campaign, timeline=not args.transect, standalone=True)
        if not args.transect:
            focus_contacts(campaign, {ax.get_label(): ax for ax in figure.axes})
    else:
        roads = args.roads
        error = ""
        if not roads and "transect" in campaign:
            try:
                roads = station_roads(campaign, args.data, download=True)
            except (OSError, ValueError) as exc:
                error = str(exc)
                print(error, file=sys.stderr)
        args.output.write_text(
            render_report(campaign, roads, road_error=error, data_directory=args.data),
            encoding="utf-8",
        )
        return
    credit = generator()
    figure.suptitle(credit, fontsize=8)
    figure.savefig(
        args.output,
        metadata={"Title": campaign.get("title", "Lunar graze"), "Creator": credit},
    )


if __name__ == "__main__":
    main()
