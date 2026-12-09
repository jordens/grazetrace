"""Overture transportation extracts covering the final instrument positions."""

import json
import math
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def configured_road_extract(event, directory):
    """Resolve the optional deployment road extract within the shared data store."""
    name = event.get("scouting", {}).get("roads")
    if isinstance(name, str) and Path(name).name == name and name.endswith(".geojson"):
        path = directory / name
        if path.is_file() and path.resolve().parent == directory.resolve():
            return path
    return None


def read_road_features(road_file):
    """Read the fields drawn by Leaflet and the dataset credits for attribution."""
    roads = json.loads(road_file.read_bytes())
    sources = set()
    for feature in roads["features"]:
        props = feature["properties"]
        sources.update(source["dataset"] for source in props.get("sources", []))
        feature["properties"] = {
            "subtype": props.get("subtype"),
            "class": props.get("class"),
            "name": (props.get("names") or {}).get("primary"),
        }
    return roads, sources


def road_metadata(path):
    """Public extract metadata. Whole road segments can cross the query bounds."""
    try:
        state = json.loads(path.with_suffix(path.suffix + ".state").read_bytes())
        box = state["bbox"]
        if (
            -180 <= box["xmin"] < box["xmax"] <= 180
            and -90 <= box["ymin"] < box["ymax"] <= 90
        ):
            return {"bbox": box, "release": state.get("last_release")}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {}


def station_bounds(stations):
    lat = [site["latitude"] for site in stations]
    lon = [site["longitude"] for site in stations]
    # A kilometre around the instruments provides context for local access.
    dy = 1 / 111
    dx = dy / max(1e-6, math.cos(math.radians(max(map(abs, lat)))))
    west, east = min(lon) - dx, max(lon) + dx
    south, north = max(-90, min(lat) - dy), min(90, max(lat) + dy)
    return west, south, east, north


def local_bounds(bounds):
    """Round the local download rectangle outwards to hundredths of a degree."""
    west, south, east, north = bounds
    width = (east - west) * math.cos(math.radians(max(abs(south), abs(north)))) * 111
    if west < -180 or east > 180 or width > 50 or (north - south) * 111 > 50:
        raise ValueError("This array exceeds one local map extract.")
    return (
        math.floor(west * 100),
        math.floor(south * 100),
        math.ceil(east * 100),
        math.ceil(north * 100),
    )


def download_vectors(kind, bounds, path):
    worker = ["--overture"] if getattr(sys, "frozen", False) else ["-m", "overturemaps"]
    try:
        subprocess.run(
            [
                sys.executable,
                *worker,
                "download",
                "--bbox=" + ",".join(f"{v / 100:.2f}" for v in bounds),
                f"--type={kind}",
                "-f",
                "geojson",
                "-o",
                str(path),
            ],
            check=True,
            timeout=120,
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"Could not download Overture {kind} features.") from exc


def station_roads(campaign, directory, *, download):
    """Use a covering extract, optionally acquiring a local map on field export."""
    west, south, east, north = station_bounds(campaign["stations"])
    preferred = configured_road_extract(
        campaign.get("inputs", {}).get("event", {}), directory
    )
    for path in dict.fromkeys([preferred, *sorted(directory.glob("*-roads.geojson"))]):
        if (
            path is None
            or not path.is_file()
            or path.resolve().parent != directory.resolve()
        ):
            continue
        box = road_metadata(path).get("bbox")
        if (
            box
            and box["xmin"] <= west
            and box["xmax"] >= east
            and box["ymin"] <= south
            and box["ymax"] >= north
        ):
            return path
    if not download:
        return None
    bounds = local_bounds((west, south, east, north))
    name = "_".join(str(v) for v in bounds) + "-roads.geojson"
    directory.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=directory, prefix=".grazetrace-part-") as tmp:
        path = Path(tmp) / name
        download_vectors("segment", bounds, path)
        if not path.is_file() or not road_metadata(path):
            raise ValueError("Overture returned no road extract for these stations.")
        target = directory / name
        state_file = path.with_suffix(".geojson.state")
        state = json.loads(state_file.read_bytes())
        state["output"] = str(target.resolve())
        state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")
        state_file.replace(target.with_suffix(".geojson.state"))
        path.replace(target)
    return target
