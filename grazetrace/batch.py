"""Compute a station prediction from an event or saved project on disk."""

import argparse
import json
from pathlib import Path

from .campaign import editable_project, load_campaign, sampling_settings
from .fetch import default_data_directory
from .identity import generator
from .session import PlanningSession


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--data", type=Path)
    parser.add_argument(
        "--project-only",
        action="store_true",
        help="write a portable project with station measurements and skip report graphics and the map corridor",
    )
    parser.add_argument(
        "--terrain", help="select auto or override the event's terrain filename"
    )
    parser.add_argument(
        "--step", type=float, help="nominal time spacing in seconds (default 0.25)"
    )
    parser.add_argument(
        "--station-step",
        type=float,
        help="maximum timeline spacing in seconds (default 0.05)",
    )
    parser.add_argument(
        "--half-window",
        type=float,
        help="seconds around closest approach (default 150)",
    )
    parser.add_argument(
        "--grid-centre",
        type=float,
        help="override array centre relative to mean limit (m)",
    )
    parser.add_argument("--spacing", type=float, help="override station spacing (m)")
    parser.add_argument("--count", type=int)
    parser.add_argument(
        "--mean-limb",
        action="store_true",
        help="centre the profile on the mean-limb limit",
    )
    parser.add_argument(
        "--min-contacts",
        type=int,
        help="minimum nominal contacts in the preferred offset band",
    )
    args = parser.parse_args()
    event = editable_project(load_campaign(args.event))
    event["sampling"] = sampling_settings(
        event,
        step=args.step,
        station_step=args.station_step,
        half_window=args.half_window,
    )
    if args.terrain is not None:
        event["terrain"] = args.terrain
        event.pop("terrain_sha256", None)
        event.pop("terrain_error_sha256", None)
    if (args.count is not None and args.count < 1) or (
        args.spacing is not None and args.spacing <= 0
    ):
        parser.error("station count and spacing must be positive")
    grid = {
        "count": args.count,
        "centre": args.grid_centre,
        "spacing": args.spacing,
        "minimum": args.min_contacts,
    }
    with PlanningSession(args.data or default_data_directory()) as session:
        campaign = session.predict(
            None,
            event,
            mean_limb=args.mean_limb or "stations" not in event,
            grid={key: value for key, value in grid.items() if value is not None},
            project_only=args.project_only,
        )
    campaign["generator"] = generator()
    args.output.write_text(
        json.dumps(campaign, indent=2, allow_nan=False), encoding="utf-8"
    )
