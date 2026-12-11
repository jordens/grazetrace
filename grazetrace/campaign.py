"""Load a campaign and its optional deployment-specific scouting inputs."""

import json
import math


def station_code(index):
    """Alphabetic instrument code for the supported 64-site array."""
    prefix, letter = divmod(index, 26)
    return (chr(64 + prefix) if prefix else "") + chr(65 + letter)


def event_definition(document):
    """The editable input of an event, station plan or prepared prediction."""
    if isinstance(document, dict) and "inputs" in document:
        inputs = document["inputs"]
        document = inputs.get("event") if isinstance(inputs, dict) else None
    if isinstance(document, dict):
        return document
    raise ValueError("Choose a Grazetrace event, project or prediction JSON.")


def editable_project(document):
    """Recover the issued array and its time origin from a prepared prediction."""
    event = event_definition(document)
    if "prediction" in event:
        event = {k: v for k, v in event.items() if k != "prediction"}
    if "elevation_sources" in event:
        event = dict(event)
        sources = event.pop("elevation_sources")
        if not isinstance(sources, dict):
            raise ValueError(
                "elevation_sources must map dataset names to source credits."
            )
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


def contact_indices(station):
    """Original D/R endpoint indices, excluding clipped window boundaries."""
    left, right = station.get("clipped", (False, False))
    return range(int(left), 2 * len(station["dark"]) - int(right))


def station_radial_rates(station):
    """Signed skyline speeds (m/s). Older predictions stored timing response (s/m)."""
    if "radial_rate_m_s" in station:
        return station["radial_rate_m_s"]
    if "limb_response_s_per_m" in station:
        return [
            [-1 / value if value else None for value in pair]
            for pair in station["limb_response_s_per_m"]
        ]
    return None


def issued_project(campaign):
    """Portable inputs and the last computed station sequences, without figure data."""
    project = editable_project(campaign)
    if (
        "inputs" not in campaign
        or not campaign.get("stations")
        or not all("dark" in site for site in campaign["stations"])
    ):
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
    result_fields = (
        "offset",
        "closest_ray_height_km",
        "height_above_ground_m",
        "sightline",
        "window",
        "dark",
        "contact_angle_deg",
        "penetration_angle_deg",
        "clearance_angle_deg",
        "clipped",
        "penetration_m",
        "penetration_time",
        "clearance_m",
        "clearance_time",
        "fresnel_s",
        "stellar_contact_modes_s",
        "terrain_contact_errors",
        "terrain_error_warning",
        "site_sensitivity",
        "sampling_sensitive",
        "sampling_comparison",
    )
    station_results = {}
    for station in campaign["stations"]:
        result = {key: station[key] for key in result_fields if key in station}
        if (rates := station_radial_rates(station)) is not None:
            result["radial_rate_m_s"] = rates
        station_results[station["name"]] = result
    project["prediction"] = {
        "epoch": campaign["epoch"],
        **{
            key: campaign[key] for key in ("ray_model", "provenance") if key in campaign
        },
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
