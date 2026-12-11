"""Compare a generated calendar with published Occult/RASC annual path rows.

Run with the installed Grazetrace environment:
python benchmarks/survey.py calendar.html nam26grz.txt
"""

import argparse
import json
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import erfa
import numpy as np

from grazetrace.fetch import default_data_directory, fetch
from grazetrace.occult import annual_paths
from grazetrace.survey import MAP_ROW_SCALE

REFERENCE = {
    "https://occultations.org/publications/rasc/2026/nam26grz.txt": "6da3952c36f50e5cb7af5cb9e2db2d68d91d8982d4708c2c4467b423e64c9c7b"
}


def compare(calendar, publication):
    html = calendar.read_text(encoding="utf-8")

    def payload(name):
        return json.loads(re.search(f'id="{name}">(.*?)</script>', html, re.DOTALL)[1])

    survey = payload("survey")
    paths = defaultdict(list)
    for path in payload("paths"):
        rows = (
            np.cumsum(path["deltas"], axis=0)
            / survey.get("row_scale", MAP_ROW_SCALE[: len(path["deltas"][0])])
            if "deltas" in path
            else np.array(path["rows"])
        )
        # Compare with the geographic interpolation used by the Scout link.
        # Long chords through the ellipsoid would count depth as map error.
        star = survey["stars"][path["star"]] if "stars" in survey else path["star"]
        for name in star["identifiers"]:
            paths[name, path["limit"]].append(rows)
    west, south, east, north = survey["bbox"]
    first, last = (
        datetime.fromisoformat(survey[k] + "Z").timestamp() for k in ("start", "end")
    )
    errors, missed, eligible = [], [], 0
    events, omitted = annual_paths(publication.read_text())
    for event in events:
        if event["magnitude"] > survey["faintest"]:
            continue
        matches = []
        for name in event["identifiers"]:
            matches.extend(paths[name.replace("X ", "XZ "), event["limit"][0].upper()])
        checked = recovered = 0
        for lat, lon, utc, *_ in event["rows"]:
            t = datetime.fromisoformat(utc).timestamp()
            if not (
                first <= t < last
                and south <= lat <= north
                and (lon - west) % 360 <= east - west
            ):
                continue
            checked += 1
            point = erfa.gd2gc(1, np.radians(lon), np.radians(lat), 0) / 1000
            nearby = []
            for rows in matches:
                times = rows[:, 2]
                # Permit catalogue and published-clock differences. This also
                # distinguishes repeated passages of the same star.
                use = (np.minimum(times[1:], times[:-1]) < t + 300) & (
                    np.maximum(times[1:], times[:-1]) > t - 300
                )
                if not use.any():
                    continue
                start = rows[:-1, :2][use]
                segment = np.diff(rows[:, :2], axis=0)[use]
                delta = [lat, lon] - start
                delta[:, 1] = (delta[:, 1] + 180) % 360 - 180
                scale = [1, np.cos(np.radians(lat))]
                axis = segment * scale
                f = np.clip(
                    np.sum(delta * scale * axis, axis=1)
                    / np.maximum(np.sum(axis**2, axis=1), 1e-20),
                    0,
                    1,
                )
                # Restrict the projection itself to the published time window,
                # including on long segments or branches that turn back in time.
                t0 = times[:-1][use]
                dt = np.diff(times)[use]
                moving = dt != 0
                lo = (t - 300 - t0[moving]) / dt[moving]
                hi = (t + 300 - t0[moving]) / dt[moving]
                f[moving] = np.clip(
                    f[moving],
                    np.maximum(0, np.minimum(lo, hi)),
                    np.minimum(1, np.maximum(lo, hi)),
                )
                phi, lam = np.radians(start + f[:, None] * segment).T
                distance = np.linalg.norm(
                    point - erfa.gd2gc(1, lam, phi, 0) / 1000, axis=1
                )
                i = distance.argmin()
                nearby.append(
                    (
                        distance[i],
                        abs((t0 + f * dt)[i] - t),
                    )
                )
            if nearby:
                error = min(nearby)
                errors.append(error)
                recovered += int(error[0] <= 20)
        if checked:
            eligible += 1
            if recovered != checked:
                missed.append((event["number"], event["target"], recovered, checked))
    print(
        f"{eligible} eligible published limits; {len(omitted)} omitted by the stellar table reader"
    )
    if errors:
        print("Matched rows:", len(errors))
        print("Median / p95 / max (ground distance km, |UTC difference| seconds):")
        print(np.percentile(errors, [50, 95, 100], axis=0))
    print(
        "Limits with missing or >20 km rows (number, target, recovered, eligible):",
        missed,
    )
    if not eligible or missed:
        raise SystemExit(
            "Published graze limits missing or outside the 20 km tolerance"
        )
    return eligible, len(errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("calendar", type=Path)
    parser.add_argument(
        "publication",
        type=Path,
        nargs="?",
        help="use a custom reference instead of the full 2026 North American benchmark",
    )
    args = parser.parse_args()
    if args.publication:
        compare(args.calendar, args.publication)
    else:
        data = default_data_directory()
        fetch(data, files=REFERENCE)
        coverage = compare(args.calendar, data / "nam26grz.txt")
        if coverage != (146, 3487):
            raise SystemExit(f"Expected 146 limits and 3487 positions, got {coverage}")
