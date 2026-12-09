"""Load a campaign and its optional deployment-specific scouting inputs."""

import json
import math


def event_definition(document):
    """The editable input of an event, station plan or prepared prediction."""
    if isinstance(document, dict) and "inputs" in document:
        inputs = document["inputs"]
        document = inputs.get("event") if isinstance(inputs, dict) else None
    if isinstance(document, dict):
        return document
    raise ValueError("Choose a Mooncult event, project or prediction JSON.")


def editable_project(document):
    """Recover the issued array and its time origin from a prepared prediction."""
    event = event_definition(document)
    if "prediction" in event:
        event = {k: v for k, v in event.items() if k != "prediction"}
    if "elevation_sources" in event:
        event = dict(event)
        sources = event.pop("elevation_sources")
        sites = []
        for station in event.get("stations", []):
            station = dict(station)
            sample = station.get("mapped_surface") or {}
            label = sample.get("dataset")
            if label in sources and "source" not in sample:
                station["mapped_surface"] = dict(sample, source=sources[label])
                if station.get("height_source") == label:
                    station["height_source"] = sources[label]
            sites.append(station)
        if sites:
            event["stations"] = sites
    if "inputs" not in document or "stations" not in document:
        return event
    fields = (
        "name",
        "latitude",
        "longitude",
        "height",
        "height_source",
        "mapped_surface",
    )
    project = dict(event, timeline_epoch=document["epoch"])
    project["stations"] = [
        {k: s[k] for k in fields if k in s} for s in document["stations"]
    ]
    if document.get("active_station") is None:
        project.pop("active_station", None)
    else:
        project["active_station"] = document["active_station"]
    return project


def issued_project(campaign):
    """Portable inputs and the last computed station sequences, without figure data."""
    project = editable_project(campaign)
    if "inputs" not in campaign or "provenance" not in campaign:
        return project
    credits = {}
    for site in project["stations"]:
        sample = site.get("mapped_surface") or {}
        label, source = sample.get("dataset"), sample.get("source")
        if label and source and credits.setdefault(label, source) == source:
            site["mapped_surface"] = {k: v for k, v in sample.items() if k != "source"}
            if site.get("height_source") == source:
                site["height_source"] = label
    if credits:
        project["elevation_sources"] = credits
    station_results = {}
    for site, station in zip(project["stations"], campaign["stations"], strict=True):
        result = {key: value for key, value in station.items() if key not in site}
        responses = result.pop("limb_response_s_per_m", None)
        if responses is not None:
            result["radial_rate_m_s"] = [
                [-1 / response if response else None for response in pair]
                for pair in responses
            ]
        station_results[site["name"]] = result
    project["prediction"] = {
        "epoch": campaign["epoch"],
        "ray_model": campaign["ray_model"],
        "provenance": campaign["provenance"],
        "stations": station_results,
    }
    return project


def sampling_settings(event, **overrides):
    settings = {"step": 0.25, "station_step": 0.05, "half_window": 150}
    for key, default in settings.items():
        settings[key] = event.get("sampling", {}).get(key, default)
        if overrides.get(key) is not None:
            settings[key] = overrides[key]
    if not all(math.isfinite(v) and v > 0 for v in settings.values()) or (
        settings["step"] > settings["half_window"]
    ):
        raise ValueError(
            "use positive finite sample spacings within the observing window"
        )
    return settings


def load_campaign(path):
    document = json.loads(path.read_bytes())
    plan = event_definition(document)
    sidecar = path.with_suffix(".scouting.json")
    if "scouting" not in plan and sidecar.is_file():
        plan["scouting"] = json.loads(sidecar.read_text(encoding="utf-8"))
    return document
