"""Compact offline landmarks for the station map."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from shapely import box, make_valid, set_precision
from shapely.errors import GEOSException
from shapely.geometry import mapping, shape

from .roads import download_vectors, local_bounds, station_bounds

LAYERS = {
    "land_use": "Fields",
    "land": "Woodland",
    "water": "Water",
    "building": "Buildings",
}


def clipped_geometries(geometry, region):
    drawable = ("Polygon", "MultiPolygon", "LineString", "MultiLineString")
    geometry = shape(geometry)
    if geometry.geom_type not in drawable:
        return
    if not geometry.is_valid:
        geometry = make_valid(geometry)
    clipped = set_precision(geometry.intersection(region), 0.000001)
    parts = clipped.geoms if clipped.geom_type == "GeometryCollection" else [clipped]
    for part in parts:
        if not part.is_empty and part.geom_type in drawable:
            yield mapping(part)


def landmark_layer(path, region, kind):
    features = []
    sources = set()
    for feature in json.loads(path.read_bytes())["features"]:
        props = feature["properties"]
        detail = props.get("class") or props.get("subtype")
        if kind == "land" and props.get("subtype") != "forest":
            continue
        if kind == "land_use" and detail not in ("farmland", "meadow", "orchard"):
            continue
        for geometry in clipped_geometries(feature["geometry"], region):
            features.append(
                {
                    "type": "Feature",
                    "geometry": geometry,
                    "properties": {
                        "name": (props.get("names") or {}).get("primary"),
                        "class": detail,
                    },
                }
            )
            sources.update(s["dataset"] for s in props.get("sources", []))
    state = json.loads(path.with_suffix(".geojson.state").read_bytes())
    return {
        "type": "FeatureCollection",
        "features": features,
        "sources": sorted(sources),
        "release": state["last_release"],
    }


def covering_extracts(target, kind, bounds):
    """Prefer the exact extract, then the smallest covering rectangle for this layer."""
    yield target
    west, south, east, north = bounds
    suffix = f"-{kind}-landmarks.json"
    candidates = []
    for path in target.parent.glob("*" + suffix):
        if path == target:
            continue
        try:
            w, s, e, n = map(int, path.name.removesuffix(suffix).split("_"))
        except ValueError:
            continue
        if w <= west and s <= south and e >= east and n >= north:
            candidates.append(((e - w) * (n - s), path))
    for _, path in sorted(candidates):
        yield path


def station_landmarks(stations, directory, *, download):
    try:
        bounds = local_bounds(station_bounds(stations))
    except ValueError:
        return {}, list(LAYERS.values()) if download else []
    region = box(*(value / 100 for value in bounds))
    prefix = "_".join(map(str, bounds))

    def layer(kind):
        target = directory / f"{prefix}-{kind}-landmarks.json"
        for path in covering_extracts(target, kind, bounds):
            try:
                cached = json.loads(path.read_bytes())
                if (
                    isinstance(cached, dict)
                    and cached.get("type") == "FeatureCollection"
                    and isinstance(cached.get("features"), list)
                    and isinstance(cached.get("sources"), list)
                    and "release" in cached
                ):
                    if path != target:
                        cached["features"] = [
                            dict(feature, geometry=geometry)
                            for feature in cached["features"]
                            for geometry in clipped_geometries(
                                feature["geometry"], region
                            )
                        ]
                    return cached
            except (OSError, ValueError, KeyError, TypeError, GEOSException):
                continue
        if not download:
            return None
        try:
            directory.mkdir(exist_ok=True, parents=True)
            with TemporaryDirectory(dir=directory, prefix=".grazetrace-part-") as tmp:
                raw = Path(tmp) / "source.geojson"
                download_vectors(kind, bounds, raw)
                data = landmark_layer(raw, region, kind)
                compact = Path(tmp) / target.name
                compact.write_text(
                    json.dumps(data, separators=(",", ":")), encoding="utf-8"
                )
                compact.replace(target)
                return data
        except (OSError, ValueError, KeyError, TypeError, GEOSException):
            return None

    with ThreadPoolExecutor(max_workers=len(LAYERS)) as pool:
        layers = dict(zip(LAYERS, pool.map(layer, LAYERS), strict=True))
    missing = [LAYERS[k] for k, v in layers.items() if v is None and download]
    return {k: v for k, v in layers.items() if v and v["features"]}, missing
