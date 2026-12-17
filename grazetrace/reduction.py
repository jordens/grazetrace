"""Compare recorded contacts with the apertures and UTCs in an issued project."""

import argparse
import csv
import json
from itertools import groupby
from pathlib import Path
from shutil import copyfile, rmtree

import numpy as np
import spiceypy as spice
from astropy import units as u
from astropy.time import Time
from astropy.utils import iers

from .campaign import contact_indices, editable_project, sampling_settings
from .comparison import comparison_figure
from .fetch import KERNELS, astronomy_inputs, default_data_directory, verify_astronomy
from .geometry import RAY_MODEL, pressure_ratio, propagated_star
from .identity import generator
from .observations import observed_profile
from .provenance import replay_fingerprint
from .terrain import load_terrain


def iota_contacts(lines, target):
    """D/R rows of an IOTA 2008 lunar report, selected by its catalogue designator."""
    for line in lines:
        if not line[:4].isdigit() or "".join(line[18:25].split()) != target:
            continue
        if line[26:27] not in ("D", "R"):
            continue
        year, month, day, hour, minute = (
            int(line[i:j]) for i, j in ((0, 4), (4, 6), (6, 8), (8, 10), (10, 12))
        )
        utc = f"{year:04}-{month:02}-{day:02}T{hour:02}:{minute:02}:{float(line[12:18]):06.3f}Z"
        yield {
            "station": line[59],
            "observer": line[60],
            "observed_utc": utc,
            "reported_kind": line[26],
            "time_accuracy_s": line[37:42].strip(),
        }


def match_contacts(times, kinds, predicted, phases, gate):
    """Most ordered same-kind matches within the gate, then least total absolute O−C."""
    m, n = len(times), len(predicted)
    back = np.zeros((m + 1, n + 1), dtype=np.int8)
    previous = [(0, 0.0)] * (n + 1)
    for i, t in enumerate(times, 1):
        row = [(0, 0.0)]
        for j, p in enumerate(predicted, 1):
            options = [(previous[j], 1), (row[-1], 2)]
            if kinds[i - 1] == phases[j - 1] and abs(t - p) <= gate:
                count, score = previous[j - 1]
                options.append(((count + 1, score - abs(t - p)), 3))
            score, back[i, j] = max(options)
            row.append(score)
        previous = row
    result = {}
    while m and n:
        direction = back[m, n]
        if direction == 3:
            result[m - 1] = n - 1
        m -= int(direction != 2)
        n -= int(direction != 1)
    return result


def matched_groups(rows, stations, issued, epoch, gate):
    def key(row):
        return row["station"], row.get("observer", "")

    for (name, observer), group in groupby(sorted(rows, key=key), key=key):
        records = sorted(group, key=lambda row: Time(row["observed_utc"]))
        obs = (Time([r["observed_utc"] for r in records]) - epoch).to_value(u.s)
        site = issued["stations"][name]
        if any(t < site["window"][0] or t > site["window"][1] for t in obs):
            raise ValueError(
                f"{name}: observation outside the issued station window. Check the target, date and project."
            )
        endpoints = contact_indices(site)
        times = np.ravel(site["dark"])[endpoints]
        phases = ["DR"[i % 2] for i in endpoints]
        kinds = [r.get("adopted_kind") or r["reported_kind"] for r in records]
        if any(k not in ("D", "R") for k in kinds):
            raise ValueError("Specify D or R for each adopted contact.")
        pairs = match_contacts(obs, kinds, times, phases, gate)
        for i, r in enumerate(records):
            r["adopted_kind"] = kinds[i]
            r["pairing_gate"] = gate
            r["calculated_utc"] = (
                (epoch + times[pairs[i]] * u.s).utc.isot + "Z" if i in pairs else ""
            )
            r["observed_minus_calculated_s"] = (
                float(obs[i] - times[pairs[i]]) if i in pairs else None
            )
        record = {
            "observer": f"{name} · {observer}"
            if observer and observer != name
            else name,
            "observed_s": obs.tolist(),
            "kinds": kinds,
            "observed_minus_calculated_s": [
                r["observed_minus_calculated_s"] for r in records
            ],
            "time_accuracy_s": [float(r.get("time_accuracy_s") or 0) for r in records],
        }
        yield dict(stations[name], epoch=epoch.isot, records=[record]), records


def reduce_contacts(project, rows, directory, gate):
    event = editable_project(project)
    issued = project["prediction"]
    model = issued.get("ray_model")
    if model != RAY_MODEL:
        raise ValueError(
            f"Cannot replay issued ray model {model!r}. Recalculate and save a new prediction to use the current model."
        )
    if not event.get("astronomy_sha256") or not event.get("terrain_sha256"):
        raise ValueError(
            "The issued project lacks reference file hashes. Recalculate and save a new prediction."
        )
    binding = issued.get("provenance", {}).get("replay_sha256")
    if not binding:
        raise ValueError(
            "This prediction predates replay input verification. Recalculate and save a new prediction."
        )
    if binding != replay_fingerprint(event, event["stations"], issued["epoch"], model):
        raise ValueError(
            "The project inputs differ from the issued prediction. Restore the issued project or calculate a new prediction."
        )
    epoch = Time(issued["epoch"])
    epoch.precision = 6
    stations = {s["name"]: s for s in event["stations"]}

    groups = list(matched_groups(rows, stations, issued, epoch, gate))
    if not groups:
        raise ValueError("No D/R observations for this target.")
    verify_astronomy(event, astronomy_inputs(directory))
    terrain = load_terrain(directory / event["terrain"])
    terrain.verify(event["terrain_sha256"])
    with (
        iers.conf.set_temp("auto_download", False),
        spice.KernelPool([str(directory / k) for k in KERNELS]),
    ):
        star = propagated_star(event["star"], Time(event["epoch"]))
        step = sampling_settings(event)["station_step"]
        pressure = pressure_ratio(event)
        profiles, contacts = [], []
        for site, records in groups:
            angle = profiles[0]["angle_deg"][0] if profiles else None
            profile = observed_profile(site, star, terrain, step, pressure, angle)
            profiles.append(profile)
            (report,) = profile["records"]
            for i, row in enumerate(records):
                row["ray_minus_skyline_m"] = report["ray_minus_skyline_m"][i]
                if float(row.get("time_accuracy_s") or 0):
                    row["clearance_low_m"], row["clearance_high_m"] = report[
                        "clearance_range_m"
                    ][i]
                else:
                    row.pop("clearance_low_m", None)
                    row.pop("clearance_high_m", None)
            contacts.extend(records)
    return profiles, contacts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument(
        "observations", type=Path, help="contact CSV or IOTA 2008 text report"
    )
    parser.add_argument(
        "--iota-target", help="IOTA catalogue code and number, e.g. S138464"
    )
    parser.add_argument(
        "--output", type=Path, required=True, help="base name for the CSV and SVG"
    )
    parser.add_argument(
        "--gate",
        type=float,
        default=1.0,
        help="maximum pairing distance in seconds (default 1)",
    )
    parser.add_argument("--data", type=Path, default=default_data_directory())
    args = parser.parse_args(argv)
    table, plot = (
        args.output.parent / (args.output.name + s) for s in (".csv", ".svg")
    )
    if args.observations.resolve() in (table.resolve(), plot.resolve()):
        parser.error("Choose an output name distinct from the observation input.")
    if not np.isfinite(args.gate) or args.gate <= 0:
        parser.error("Specify a positive finite matching distance in seconds.")
    try:
        with args.observations.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(
                iota_contacts(stream, args.iota_target)
                if args.iota_target
                else csv.DictReader(stream)
            )
        project = json.loads(args.project.read_text(encoding="utf-8"))
        profiles, rows = reduce_contacts(project, rows, args.data, args.gate)
    except (OSError, KeyError, ValueError, IndexError) as error:
        parser.error(str(error))
    figure = comparison_figure(profiles, pairing_gate=args.gate)
    credit = generator()
    figure.suptitle(project.get("title", "Lunar graze"))
    fields = (
        "station",
        "observer",
        "observed_utc",
        "reported_kind",
        "adopted_kind",
        "time_accuracy_s",
        "pairing_gate",
        "calculated_utc",
        "observed_minus_calculated_s",
        "ray_minus_skyline_m",
        "clearance_low_m",
        "clearance_high_m",
    )
    stage = args.output.parent / ("." + args.output.name + ".reduction-pending")
    try:
        stage.mkdir()
    except FileExistsError:
        parser.error(f"An active or interrupted reduction owns {stage}.")
    try:
        staged_table, staged_plot = stage / "contacts.csv", stage / "limb.svg"
        figure.savefig(staged_plot, metadata={"Creator": credit})
        with staged_table.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        backup = stage / "previous.csv"
        if table.exists():
            copyfile(table, backup)
        staged_table.replace(table)
        try:
            staged_plot.replace(plot)
        except OSError:
            if backup.exists():
                backup.replace(table)
            else:
                table.unlink()
            raise
    finally:
        rmtree(stage)
    print(
        f"{sum(bool(r['calculated_utc']) for r in rows)}/{len(rows)} recorded contacts matched within {args.gate:g} s."
    )
