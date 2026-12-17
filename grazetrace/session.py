"""Scientific inputs and cached predictions for a serial planning session."""

import json
from contextlib import ExitStack
from functools import cached_property
from importlib.metadata import version
from pathlib import Path

import spiceypy as spice
from astropy import units as u
from astropy.time import Time
from astropy.utils import iers

from .campaign import editable_project, issued_project, sampling_settings
from .fetch import KERNELS, astronomy_inputs, verify_astronomy
from .geometry import RAY_MODEL
from .ground import (
    deployment_rasters,
    estimate_station_height,
    height_rasters,
    instrument_offset,
    resolve_stations,
    validate_instrument,
)
from .predict import (
    StationArray,
    array_profile,
    event_corridor,
    forecast,
    predict,
    station_terrain_map,
)
from .preparation import extend_terrain, resolve_terrain, track_preview
from .provenance import astrometric_state, prediction_software, replay_fingerprint
from .station_prediction import station_epoch, station_solution
from .stations import propose_array
from .survey import search
from .terrain import load_terrain


def corridor_key(event, ray_model):
    """Inputs shared by every station using the same regional forecast."""
    fields = (
        "reference",
        "array_reference",
        "epoch",
        "terrain_sha256",
        "astronomy_sha256",
        "sampling",
        "track_half_seconds",
        "pressure_reading",
    )
    return json.dumps(
        [
            ray_model,
            astrometric_state(event["star"]),
            *(event.get(field) for field in fields),
        ],
        sort_keys=True,
    )


class PlanningSession:
    """Own open surveys, the active lunar DEM and forecasts across station edits."""

    def __init__(self, data_directory):
        self.data_directory = Path(data_directory)
        self._kernels = [str(self.data_directory / name) for name in KERNELS]
        self._resources = ExitStack()
        self._surveys = {}
        self._terrain = None
        self._terrain_name = None
        self._corridors = {}

    def __enter__(self):
        self._resources.enter_context(iers.conf.set_temp("auto_download", False))
        # The station caches use the process-wide SPICE and IERS configuration.
        station_epoch.cache_clear()
        station_solution.cache_clear()
        return self

    def __exit__(self, *exc):
        station_epoch.cache_clear()
        station_solution.cache_clear()
        self._terrain = self._terrain_name = None
        self._surveys.clear()
        self._corridors.clear()
        self.__dict__.pop("astronomy", None)
        return self._resources.__exit__(*exc)

    @cached_property
    def astronomy(self):
        return astronomy_inputs(self.data_directory)

    def find_stretch(self, star, epoch):
        time = Time(epoch)
        verify_astronomy({}, self.astronomy)
        with spice.KernelPool(self._kernels):
            paths = search(
                [star], time - u.hour * 1, time + u.hour * 1, (-180, -90, 180, 90)
            )
        rows = (row for path in paths for row in path["rows"])
        unix = time.unix
        row = min(rows, key=lambda row: abs(row[2] - unix), default=None)
        if row is None:
            raise ValueError(
                "No grazing track for this star within one hour of the entered UTC. Check the target and UTC date."
            )
        return {
            "epoch": Time(row[2], format="unix").utc.isot + "Z",
            "reference": {"latitude": row[0], "longitude": row[1]},
        }

    def track_preview(self, event):
        verify_astronomy(event, self.astronomy)
        with spice.KernelPool(self._kernels):
            nodes = track_preview(event)
        if len(nodes) < 2:
            raise ValueError("This stretch is below the horizon.")
        return nodes

    def extend_terrain(self, event):
        with spice.KernelPool(self._kernels):
            return extend_terrain(self.data_directory, event)

    def _lunar_terrain(self, name, checksums):
        if name != self._terrain_name:
            station_solution.cache_clear()
            # Release the previous grid before allocating the next one.
            self._terrain = self._terrain_name = None
            self._terrain = load_terrain(self.data_directory / name)
            self._terrain_name = name
        self._terrain.verify(checksums)
        return self._terrain

    def _survey(self, event, kind):
        if kind not in self._surveys:
            self._surveys[kind] = self._resources.enter_context(
                height_rasters(self.data_directory, kind)
            )
        return deployment_rasters(self._surveys[kind], event, kind)

    def station_view(self, project):
        """Draw a selected site's geometry with the live project's issued contact sequences."""
        event = editable_project(project)
        issued = project["prediction"]
        anchor = event["timeline_epoch"]
        provenance = issued["provenance"]
        if (
            issued["ray_model"] != RAY_MODEL
            or issued["epoch"] != anchor
            # Committing a project changes git describe even when the executable
            # or Python source digest and every numerical dependency still match.
            or dict(provenance["software"], grazetrace_revision=None)
            != dict(prediction_software(), grazetrace_revision=None)
            or provenance["replay_sha256"]
            != replay_fingerprint(event, event["stations"], anchor, issued["ray_model"])
        ):
            raise ValueError(
                "Recalculate the project to draw station details with these inputs."
            )
        verify_astronomy(event, self.astronomy)
        with spice.KernelPool(self._kernels):
            terrain = self._lunar_terrain(event["terrain"], event["terrain_sha256"])
            array = StationArray(event, terrain)
            sites = event["stations"]
            reference = next(
                (s for s in sites if s["name"] == event["active_station"]), None
            )
            if reference is None:
                raise ValueError("Choose a station in the issued array.")
            view = array_profile(
                array,
                reference=reference,
                sites=sites,
                ground=self._survey(event, "ground"),
                surfaces=self._survey(event, "surface"),
                issued=issued,
            )
            view["inputs"] = {"event": event}
            view["issued_project"] = project
            view["corridor"] = self._corridor(
                None, event, issued["ray_model"], terrain, event["sampling"]
            )
        return view

    def station_terrain_map(self, event):
        verify_astronomy(event, self.astronomy)
        with spice.KernelPool(self._kernels):
            name = resolve_terrain(self.data_directory, event)
            terrain = self._lunar_terrain(name, event.get("terrain_sha256"))
            return station_terrain_map(
                dict(event, sampling=sampling_settings(event)), terrain
            )

    def _corridor(self, campaign, event, ray_model, terrain, settings):
        key = corridor_key(event, ray_model)
        if key not in self._corridors:
            saved = None
            if campaign and key == corridor_key(
                campaign["inputs"]["event"], campaign.get("ray_model")
            ):
                saved = campaign.get("corridor")
            self._corridors = {key: saved or event_corridor(event, terrain, settings)}
        return self._corridors[key]

    def predict(
        self,
        campaign,
        event,
        *,
        estimate_height=False,
        mean_limb=False,
        grid=None,
        project_only=False,
        defer_terrain_map=False,
    ):
        """Return a report-ready campaign, or its portable station project with project_only."""
        if "stations" not in event and not mean_limb:
            count = event.get("station_count", 5)
            if type(count) is not int or not 1 <= count <= 64:
                raise ValueError("station_count must be an integer between one and 64")
        event = dict(event, instrument_offset_m=instrument_offset(event))
        verify_astronomy(event, self.astronomy)
        with spice.KernelPool(self._kernels):
            name = resolve_terrain(self.data_directory, event)
            event["astronomy_sha256"] = self.astronomy
            event["terrain"] = name
            terrain = self._lunar_terrain(name, event.get("terrain_sha256"))
            validate_instrument(event["reference"])
            settings = sampling_settings(event)
            event["sampling"] = settings
            ground = self._survey(event, "ground")
            surfaces = self._survey(event, "surface")
            sites = event.get("stations")
            if sites is None and not mean_limb:
                sites = propose_array(
                    event, terrain, ground, settings, self.data_directory
                )
            active = None
            if sites is not None:
                sites, active = resolve_stations(
                    event, sites, ground, self.data_directory
                )
            if estimate_height:
                active = estimate_station_height(
                    active, ground, self.data_directory, event["instrument_offset_m"]
                )
                validate_instrument(active)
                sites = [
                    active if site["name"] == active["name"] else site for site in sites
                ]
            reference = None if mean_limb else active
            if project_only and sites is not None:
                array = StationArray(event, terrain)
                records = [
                    array.measure(s, reference, ground, surfaces)[0] for s in sites
                ]
                updated = array.product(records, reference)
            else:
                calculate = forecast if defer_terrain_map else predict
                updated = calculate(
                    event,
                    terrain,
                    reference=reference,
                    ground=ground,
                    surfaces=surfaces,
                    sites=sites,
                    draw_crests=not project_only,
                    grid=grid,
                )
            inputs = {
                **event,
                "terrain_sha256": terrain.checksums,
                "terrain_error_sha256": updated["terrain_error_sha256"],
                "iers_data_version": version("astropy-iers-data"),
                "timeline_epoch": updated["epoch"],
            }
            updated["inputs"] = {"event": inputs}
            updated["provenance"]["replay_sha256"] = replay_fingerprint(
                inputs, updated["stations"], updated["epoch"], updated["ray_model"]
            )
            if project_only:
                return issued_project(updated)
            updated["corridor"] = self._corridor(
                campaign, inputs, updated["ray_model"], terrain, settings
            )
        return updated
