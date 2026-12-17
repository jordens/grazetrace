"""Replay the archived Japanese graze arrays with the planner's terrain selection."""

import argparse
import csv
from collections import defaultdict
from itertools import pairwise
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import rasterio
import spiceypy as spice
from astropy import units as u
from astropy.coordinates import Angle
from astropy.time import Time
from astropy.utils import iers
from scipy.ndimage import map_coordinates

from grazetrace.fetch import (
    KERNELS,
    astronomy_inputs,
    default_data_directory,
    digest,
    verify_astronomy,
)
from grazetrace.geometry import location, propagated_star, shadow_track
from grazetrace.ground import geoid_undulation
from grazetrace.preparation import scan_terrain, terrain_file, window_meridians
from grazetrace.shadow import clearance, depth_meridians
from grazetrace.station_prediction import station_contacts
from grazetrace.terrain import PolarLola, load_terrain

STARS = {
    "1072": (105.60648278807, 17.75563899352, 4.1788, 19.639, 26.865, 24.31),
    "2223": (233.88187249166, -14.78950078186, 20.2593, 64.631, 7.819, 0.0),
    # Gaia DR3 3443011677589259136 at J2016.0, in VizieR I/355 conventions.
    "77604": (87.40877556374, 27.55073123547, 5.4253, -5.781, -36.128, 55.82),
}


def pilot_rows(archive):
    """Read graze 2023/13 from the pinned Occult fixed-width archive (VI/132C layout)."""
    if (
        digest(archive)
        != "e5a56c91fae2cc3fb0583c7cf632fca516aa19dd026c137653c122bf8dd474eb"
    ):
        raise ValueError("Unexpected Latest_Observations.zip revision for the pilot")
    with ZipFile(archive) as source:
        lines = (
            source.read("Archive Observations recent.dat").decode("latin1").splitlines()
        )
    for recno, line in enumerate(lines, 1):
        if line[74:81] != "2023 13":
            continue
        if line[:8] != "2023 811" or line[18:26] != "S 77604 ":
            raise ValueError("Unexpected date or stellar component in the pilot")
        # The archive stores UTC and signed, sexagesimal WGS84 coordinates.
        yield {
            "recno": recno,
            "CatNum": "77604",
            "Name": line[188:211].strip(),
            "Obs": f"2023-08-11T{int(line[8:10]):02}:{int(line[10:12]):02}:{float(line[12:17]):06.3f}",
            "Phen": line[26].strip(),
            "Meth1": line[34],
            "Time": line[36],
            "Accur": line[37:42],
            "Cert": line[42],
            "Double": line[46].strip(),
            "DupErr": line[72].strip(),
            "Valid": line[73].strip(),
            "Long": " ".join(
                line[a:b].strip() for a, b in [(81, 85), (85, 87), (87, 91)]
            ),
            "Lat": " ".join(
                line[a:b].strip() for a, b in [(92, 95), (95, 97), (97, 101)]
            ),
            "HDatum": line[102:104],
            "VDatum": line[110],
            "Alt": line[104:110].strip(),
        }


def instruments(target, geoid, archive):
    sites = defaultdict(list)
    with Path(__file__).with_name("japan-grazes.csv").open() as stream:
        for row in pilot_rows(archive) if target == "77604" else csv.DictReader(stream):
            if row["CatNum"] == target:
                sites[row["Long"], row["Lat"]].append(row)
    with rasterio.open(geoid) as grid:
        for (lon, lat), rows in sites.items():
            rows.sort(key=lambda row: row["Obs"])
            lon, lat = Angle(lon, unit="deg").degree, Angle(lat, unit="deg").degree
            correction = geoid_undulation(grid, lon, lat)
            row = rows[0]
            if not all(
                (r["HDatum"], r["VDatum"], r["Alt"]) == ("84", "M", row["Alt"])
                for r in rows
            ):
                raise ValueError(
                    f"{row['Name']}: expected WGS84 and one MSL height per site"
                )
            if np.ma.is_masked(correction) or not np.isfinite(correction):
                raise ValueError(f"{row['Name']}: no geoid height at this site")
            yield (
                {
                    "name": row["Name"],
                    "longitude": lon,
                    "latitude": lat,
                    "height": float(row["Alt"]) + float(correction),
                },
                rows,
            )


def recorded_window(rows):
    contacts = [r for r in rows if r["Phen"] in ("D", "R")]
    times = Time([r["Obs"] for r in contacts])
    # Compare the contact sequence inside the reported span, allowing
    # one matching tolerance at either end within known recording limits.
    start = times[0] - 1 * u.s
    end = times[-1] + 1 * u.s
    if rows[0]["Phen"] == "S":
        start = max(start, Time(rows[0]["Obs"]))
    if rows[-1]["Phen"] == "E":
        end = min(end, Time(rows[-1]["Obs"]))
    return contacts, times, start, end


def nearest_radii(terrain, points):
    if isinstance(terrain, PolarLola):
        pixels = terrain.pixel_coordinates(points)
        height = map_coordinates(
            terrain.height, pixels, order=0, output=float, cval=np.nan
        )
        return terrain.reference + height
    lon = np.arctan2(points[..., 1], points[..., 0])
    colat = np.arctan2(np.hypot(points[..., 0], points[..., 1]), points[..., 2])
    rows, cols = terrain.samples.shape
    col = np.floor(lon / terrain.pitch).astype(int) % cols
    row = np.minimum((colat / terrain.pitch).astype(int), rows - 1)
    return terrain.offset + terrain.scale * terrain.samples[row, col].astype(float)


def interpolation_differences(terrain, geometry):
    """Compare sampled projected maxima at the same recorded UTC and depth angles."""
    for radial, ray in zip(*depth_meridians(*geometry), strict=True):
        tangent = np.minimum(
            terrain.display_radii(radial[None]), nearest_radii(terrain, radial[None])
        ).item()
        if not np.isfinite(tangent):
            continue
        # Beyond the band even the outer sphere is below both tangent samples.
        band = np.arccos(np.clip(tangent / terrain.outer_radius, -1, 1))
        half = max(1, int(np.ceil(band * terrain.outer_radius / 60)))
        angle = np.linspace(-band, band, 2 * half + 1)
        cosine = np.cos(angle)
        points = cosine[:, None] * radial + np.sin(angle)[:, None] * ray
        linear = terrain.display_radii(points) * cosine
        nearest = nearest_radii(terrain, points) * cosine
        known = np.isfinite(linear) & np.isfinite(nearest)
        if known.any():
            a, b = linear[known].max(), nearest[known].max()
            if np.all(terrain.outer_radius * cosine[~known] < min(a, b)):
                yield abs(a - b)


def replay(target, args):
    catalogue = dict(
        zip(
            (
                "ra_deg",
                "dec_deg",
                "parallax_mas",
                "pm_ra_cosdec_mas_yr",
                "pm_dec_mas_yr",
                "rv_km_s",
            ),
            STARS[target],
            strict=True,
        ),
        epoch_year=2016,
    )
    stations = list(
        instruments(target, args.geoid, args.data / "Latest_Observations.zip")
    )
    epoch = Time(stations[0][1][0]["Obs"])
    star = tuple(propagated_star(catalogue, epoch))
    records = [(site, rows, *recorded_window(rows)) for site, rows in stations]
    name = args.terrain
    if not name:
        windows = [
            (location(site), start, end) for site, _, _, _, start, end in records
        ]
        name = scan_terrain(args.data, *window_meridians(windows, star))
    print(target, name, flush=True)
    terrain = load_terrain(terrain_file(args.data, name))
    for filename, checksum in terrain.checksums.items():
        print("Lunar DEM SHA-256", filename, checksum)
    print("Station geoid SHA-256", args.geoid.name, digest(args.geoid), flush=True)
    errors = []
    gaps = []
    differences = []
    unlabeled = []
    unlabeled_count = 0
    counts = np.zeros(5, dtype=int)
    if args.audit:
        from sequence import audit

        duration = np.zeros((2, 3))
        interior_counts = np.zeros(2, dtype=int)
        association = defaultdict(lambda: np.zeros(2, dtype=int))
    for site, rows, contacts, times, start, end in records:
        centre = start + (end - start) / 2
        half = (end - start).sec / 2
        coords = tuple(site[k] for k in ("longitude", "latitude", "height"))
        _, dark, _ = station_contacts(
            terrain,
            coords,
            star,
            centre.isot,
            half,
            int(np.ceil(2 * half / 0.25)),
            args.subdivisions,
        )
        predicted = np.ravel(dark)
        kinds = np.tile(["D", "R"], len(dark))
        interior = abs(predicted) < half
        predicted, kinds = predicted[interior], kinds[interior]
        obs = (times - centre).sec
        offsets = obs[:, None] - predicted[None, :]
        distance = np.where(
            kinds == np.array([r["Phen"] for r in contacts])[:, None],
            abs(offsets),
            np.inf,
        )
        good = np.array(
            [
                r["Meth1"] == r["Time"] == "G"
                and r["Cert"] == "1"
                and not r["DupErr"]
                and not r["Valid"]
                and 0 < float(r["Accur"] or 0) <= 0.050
                for r in contacts
            ]
        )
        if good.any():
            geometry = shadow_track(location(site), times[good], np.asarray(star))
            gaps.extend(clearance(terrain, *geometry))
            if args.compare_interpolation:
                differences.extend(interpolation_differences(terrain, geometry))
        nearest = np.full(len(obs), -1)
        if predicted.size:
            j = distance.argmin(axis=1)
            i = np.arange(len(obs))
            paired = (distance[i, j] <= 1) & (distance.argmin(axis=0)[j] == i)
            nearest[paired] = j[paired]
        matched = good & (nearest >= 0)
        if args.audit:
            span, scores, ties, links, topology = audit(
                rows, contacts, obs, good, dark, predicted, kinds, nearest
            )
            duration += span
            interior_counts += topology
            for name, score in scores.items():
                association[name] += score
            print(
                site["name"],
                "scored, missed dark, extra dark (s):",
                *np.round(span[0], 3),
                "ordered contacts and flashes:",
                *scores["ordered"],
            )
            if ties:
                print("Pairs in equal-cost alternatives at one second:", ties)
            for i in sorted(links["legacy"].keys() | links["edit1"].keys()):
                old, new = links["legacy"].get(i), links["edit1"].get(i)
                if old != new:
                    print(
                        "Record",
                        contacts[i]["recno"],
                        "prediction index (legacy, edit):",
                        old,
                        new,
                    )
        residual = obs[matched] - predicted[nearest[matched]]
        errors.extend(residual)
        single = np.array([not r["Double"] for r in contacts])
        unlabeled_count += np.count_nonzero(good & single)
        unlabeled.extend(residual[single[matched]])
        # A recorded flash is an adjacent R,D in the original record. An
        # intervening blink, uncertain contact or recording break splits it.
        index = {r["recno"]: i for i, r in enumerate(contacts)}
        flashes = [
            (index[a["recno"]], index[b["recno"]])
            for a, b in pairwise(rows)
            if (a["Phen"], b["Phen"]) == ("R", "D")
            and good[index[a["recno"]]]
            and good[index[b["recno"]]]
        ]
        recovered = sum(
            matched[a] and matched[b] and nearest[b] == nearest[a] + 1
            for a, b in flashes
        )
        result = [good.sum(), matched.sum(), len(predicted), len(flashes), recovered]
        counts += result
        print(site["name"], f"{site['latitude']:.5f}", *result, flush=True)
    print("total (eligible, matched, predicted, flashes, recovered)", *counts)
    if args.audit:
        for label, totals in zip(("nominal", "interior"), duration, strict=True):
            print(label, "scored, missed dark, extra dark (s)", totals.round(3))
        print(
            "Missed dark interiors, extra interior geometric flashes:", *interior_counts
        )
        for label, (edges, flashes) in association.items():
            print(label, "paired contacts, complete flashes", edges, flashes)
    if args.compare_interpolation:
        print(
            "nearest-cell vs bilinear sampled skyline, cuts and maximum difference (m)",
            len(differences),
            max(differences, default=None),
        )
    if gaps:
        print(
            "all eligible clearances, signed median and median absolute (m)",
            np.median(gaps),
            np.median(np.abs(gaps)),
        )
    if errors:
        print("matched mean absolute error (s)", np.mean(np.abs(errors)))
        print("matched within 0.25 s", np.count_nonzero(np.abs(errors) <= 0.25))
        print(
            "without a component label (eligible, matched, matched MAE in s)",
            unlabeled_count,
            len(unlabeled),
            np.mean(np.abs(unlabeled)) if unlabeled else None,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=STARS)
    parser.add_argument("--data", type=Path)
    parser.add_argument(
        "--geoid", type=Path, default=Path("/usr/share/proj/egm96_15.gtx")
    )
    parser.add_argument("--terrain", help="override automatic lunar terrain")
    parser.add_argument("--subdivisions", type=int, default=5)
    parser.add_argument(
        "--audit", action="store_true", help="compare sequence scoring rules"
    )
    parser.add_argument(
        "--compare-interpolation",
        action="store_true",
        help="compare nearest-cell and bilinear skylines at eligible recorded contacts",
    )
    args = parser.parse_args()
    args.data = args.data or default_data_directory()
    verify_astronomy({}, astronomy_inputs(args.data))
    with (
        iers.conf.set_temp("auto_download", False),
        spice.KernelPool([str(args.data / k) for k in KERNELS]),
    ):
        replay(args.target, args)
