"""HTTP interface to a local Grazetrace planning session."""

import hashlib
import json
from contextlib import contextmanager
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from urllib.error import URLError

from flask import (
    Blueprint,
    Flask,
    Response,
    abort,
    current_app,
    g,
    redirect,
    request,
    send_file,
    send_from_directory,
    url_for,
)

from .campaign import editable_project, issued_project, load_campaign
from .catalogue import dr4_counterparts, gaia_star, lookup_star
from .contact_table import contact_table
from .fetch import KERNELS, AstronomyChanged, DownloadError
from .figures import station_labels, stations_outermost_first
from .ground import HeightUnavailable, instrument_offset
from .identity import generator, prediction_build
from .occult import annual_paths, read_path
from .preparation import STRETCH_SECONDS
from .projects import ProjectChanged, is_project, project_stem
from .report import prediction_view, render_report, render_terrain_map
from .report_notes import elevation_credits, height_source_label
from .roads import station_roads
from .templating import render_page, target_heading
from .terrain import OutsideLunarWindow

routes = Blueprint("planner", __name__)
EXAMPLE_PROJECT = Path("events/berlin.project.json")
PROJECT_ERRORS = (
    ValueError,
    KeyError,
    TypeError,
    IndexError,
    FileNotFoundError,
    PermissionError,
)


@dataclass
class LoadedEvent:
    event: dict
    document: dict
    binding: dict | None
    editor_html: str | None = None


class Workbench:
    """Files registered at launch, native file dialogs and the scientific session."""

    def __init__(self, session, sources, desktop, dialogs, root):
        self.session = session
        self.desktop = desktop
        self.dialogs = dialogs
        self.events = {}
        self.show_example = not sources
        self.exports = {}
        for path in sources or [root / EXAMPLE_PROJECT]:
            if path.stem in self.events:
                raise ValueError("campaign filenames must have distinct stems")
            document = load_campaign(path)
            event = editable_project(document)
            if self.show_example:
                # The working example uses the installed astronomy. Its download is the issued file.
                event.pop("astronomy_sha256", None)
                event.pop("iers_data_version", None)
            binding = None
            if desktop and sources:
                binding = desktop.source(path.resolve())
            self.events[path.stem] = LoadedEvent(
                event,
                document,
                binding,
            )
            self.exports[path.name] = path
        if desktop:
            desktop.list()

    def desktop_metadata(self):
        if self.desktop is None:
            return None
        binding = g.get("binding", {})
        target = self.desktop.paths.get(binding.get("key"))
        return {
            "binding": binding,
            "native": bool(self.dialogs),
            "name": target.name if target else "",
            "destination": str(target or self.desktop.directory),
        }

    def stellar_solutions(self):
        solutions = {}
        for key, item in self.events.items():
            star = item.event["star"]
            if star in solutions.values():
                continue
            source = star.get("source", "Catalogue position")
            name = next(iter(star.get("identifiers", [])), item.event["title"])
            label = source if name == source else f"{name} · {source}"
            while label in solutions:
                label += f" ({key})"
            solutions[label] = star
        return solutions

    def event_groups(self):
        """Group an original event with the station plans derived from it."""
        groups = {}
        for name, loaded in self.events.items():
            identity = [
                loaded.event.get(k) for k in ("title", "epoch", "reference", "star")
            ]
            groups.setdefault(json.dumps(identity, sort_keys=True), []).append(name)

        for names in groups.values():
            plans = [name for name in names if "stations" in self.events[name].event]
            origin = next((name for name in names if name not in plans), names[0])
            event = self.events[origin].event
            yield {
                "title": target_heading(event),
                "date": event["epoch"][:10],
                "scout_url": url_for(".loaded_event", name=origin) + "?scout",
                "event_url": url_for(".event_json", name=origin),
                "plans": [
                    (
                        "Open stations" if len(plans) == 1 else name,
                        url_for(".loaded_event", name=name),
                    )
                    for name in plans
                ],
            }


def workbench():
    return current_app.extensions["grazetrace"]


def create_app(session, sources, desktop, dialogs, root):
    app = Flask(__name__)
    project_limit = 64 * 2**20
    app.config.update(
        MAX_CONTENT_LENGTH=project_limit, MAX_FORM_MEMORY_SIZE=project_limit
    )
    app.extensions["grazetrace"] = Workbench(session, sources, desktop, dialogs, root)
    app.register_blueprint(routes)
    app.before_request(check_local_request)
    app.register_error_handler(400, request_error)
    app.register_error_handler(422, request_error)
    app.register_error_handler(502, request_error)
    app.register_error_handler(AstronomyChanged, astronomy_changed)
    app.register_error_handler(DownloadError, download_failed)
    app.register_error_handler(ProjectChanged, project_conflict)
    return app


def check_local_request():
    desktop = workbench().desktop
    if desktop is None and request.endpoint == "planner.save_project":
        abort(404)
    port = request.environ["SERVER_PORT"]
    hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
    if (desktop or request.method == "POST") and request.headers.get(
        "Host"
    ) not in hosts:
        abort(403)
    if request.method == "POST":
        if request.headers.get("Origin") not in {f"http://{host}" for host in hosts}:
            abort(403)
        if not 0 < (request.content_length or 0) <= request.max_content_length:
            abort(413)


def request_error(error):
    if (
        error.code == 400
        and request.endpoint == "planner.plan"
        and not request.is_json
        and ("import" in request.args or "open" in request.args)
        and request.accept_mimetypes.best_match(["text/plain", "text/html"])
        == "text/html"
    ):
        return home(error.description), 400
    return Response(error.description, error.code, mimetype="text/plain")


@contextmanager
def project_input(errors=PROJECT_ERRORS):
    """Translate failures when reading observer inputs or calculating their prediction."""
    try:
        yield
    except (AstronomyChanged, ProjectChanged):
        raise
    except URLError as error:
        abort(502, description=str(error))
    except HeightUnavailable as error:
        abort(422, description=str(error))
    except errors as error:
        abort(400, description=str(error))


def project_conflict(error):
    return Response(str(error), 409, mimetype="text/plain")


def continuation_action():
    if "selected" in request.args:
        return "/plan?selected"
    return "/plan?scout" if "scout" in request.args else "/plan"


def download_failed(error):
    if request.is_json:
        return Response(str(error), 502, mimetype="text/plain")
    return page(
        "download-failed.html",
        reason=str(error),
        event=g.get("event"),
        retry_url=request.full_path if request.method == "GET" else None,
        action=continuation_action(),
        model=request.form.get("model"),
    ), 502


def astronomy_changed(error):
    if request.is_json:
        return project_conflict(error)
    return page(
        "astronomy.html",
        project=g.event,
        action=continuation_action(),
        model=request.form.get("model"),
        reason=str(error),
    ), 409


def page(template, **context):
    return render_page(
        template,
        desktop=workbench().desktop_metadata(),
        edited=g.get("edited", False),
        **context,
    )


@routes.get("/desktop-session")
def desktop_session():
    return Response("grazetrace-desktop", mimetype="text/plain")


@routes.get("/vendor/leaflet/<path:filename>")
def leaflet(filename):
    return send_from_directory(Path(current_app.root_path) / "vendor/leaflet", filename)


@routes.get("/")
def home(error=None):
    bench = workbench()
    saved = []
    if bench.desktop:
        saved = [
            (path, url_for(".project", key=key))
            for key, path in bench.desktop.list().items()
        ]
    return page(
        "events.html",
        error=error,
        groups=list(bench.event_groups()),
        saved=saved,
        cache=bench.session.data_directory.resolve() if bench.desktop else None,
        native=bool(bench.dialogs),
        example_project=EXAMPLE_PROJECT.name if bench.show_example else None,
        missing_kernels=any(
            not (bench.session.data_directory / k).is_file() for k in KERNELS
        ),
    )


@routes.get("/new")
def new_event():
    return page("new.html", stars=workbench().stellar_solutions())


@routes.get("/events/<name>.json")
def event_json(name):
    loaded = workbench().events.get(name)
    if loaded is None:
        abort(404)
    event = loaded.event
    keys = (
        "title",
        "epoch",
        "reference",
        "star",
        "references",
        "station_count",
        "published_path",
        "station_report",
        "observations",
        "crest_prominence_m",
        "sampling",
    )
    definition = {key: event[key] for key in keys if key in event}
    definition["instrument_offset_m"] = instrument_offset(event)
    return definition


def scout(event, *, model=None, error=""):
    g.event = event
    with project_input():
        nodes = workbench().session.track_preview(event)
    return page(
        "scout.html",
        station_count=len(event["stations"])
        if "stations" in event
        else event.get("station_count", 5),
        global_terrain=(
            model == "global"
            if model is not None
            else event.get("terrain") == "ldem_16.lbl"
        ),
        payload={
            "event": event,
            "nodes": nodes,
            "half": STRETCH_SECONDS,
            "error": error,
        },
    )


def render_editor(campaign):
    bench = workbench()
    directory = bench.session.data_directory
    return render_report(
        campaign,
        station_roads(campaign, directory, download=False),
        editable=True,
        data_directory=directory,
        desktop=bench.desktop_metadata(),
        edited=g.get("edited", False),
    )


@routes.get("/<name>")
def loaded_event(name):
    bench = workbench()
    export = bench.exports.get(name)
    if export and export.is_file():
        return send_file(export.resolve())
    name = name.removesuffix(".html")
    loaded = bench.events.get(name)
    if loaded is None:
        abort(404)
    if loaded.binding:
        g.binding = loaded.binding
        key = loaded.binding["key"]
        if bench.desktop.paths[key].name == name + ".json":
            return redirect(
                url_for(".project", key=key)
                + ("?scout" if "scout" in request.args else ""),
                303,
            )
    if "scout" in request.args or "stations" not in loaded.event:
        return scout(loaded.event)
    if loaded.editor_html is None:
        document = loaded.event if bench.show_example else loaded.document
        loaded.editor_html = open_event(document)
    return loaded.editor_html


@routes.get("/projects/<key>")
def project(key):
    bench = workbench()
    key = key.removesuffix(".html")
    if not bench.desktop or key not in bench.desktop.paths:
        abort(404)
    with project_input((ValueError, FileNotFoundError, PermissionError)):
        event, g.binding = bench.desktop.open(key)
    return open_event(event)


def open_event(document, campaign=None):
    with project_input():
        event = editable_project(document)
        missing = [
            key for key in ("title", "epoch", "reference", "star") if key not in event
        ]
        if missing:
            raise ValueError("Missing Grazetrace project fields: " + ", ".join(missing))
    g.event = event
    if "scout" in request.args or "stations" not in event:
        return scout(event)
    with project_input():
        project = issued_project(document) if "inputs" in document else document
        if "prediction" in project:
            result = project["prediction"]
            labels = station_labels(event["stations"])
            sites = stations_outermost_first(
                {
                    "stations": [
                        site | result["stations"][site["name"]]
                        for site in event["stations"]
                    ]
                }
            )
            return page(
                "issued.html",
                prediction_build=prediction_build(result.get("provenance", {})),
                project=project,
                sites=sites,
                height_source_label=height_source_label,
                elevation_credits=elevation_credits(sites),
                labels=labels,
                contacts=contact_table(sites, labels=labels, epoch=result["epoch"]),
                active=event.get("active_station") or sites[0]["name"],
            )
        updated = workbench().session.predict(campaign, event, defer_terrain_map=True)
    return render_editor(updated)


def published_path(content, filename):
    with project_input():
        text = content.decode("utf-8-sig").strip().replace("\r\n", "\n")
        if text.startswith("Grazing Occultations"):
            paths, omitted = annual_paths(text)
            payload = {
                "paths": paths,
                "omitted": omitted,
                "edition": text.splitlines()[0],
            }
        else:
            target, altitude, rows = read_path(text)
            payload = {"target": target, "altitude": altitude, "rows": rows}
    return page(
        "path.html",
        payload=dict(
            payload,
            filename=filename,
            sha256=hashlib.sha256(content).hexdigest(),
            solutions=workbench().stellar_solutions(),
        ),
    )


def open_native():
    bench = workbench()
    source_name = bench.dialogs.askopenfilename(
        title="Open event or project",
        initialdir=next(
            (path.parent for path in bench.desktop.recent() if path.parent.is_dir()),
            bench.desktop.directory,
        ),
        filetypes=[
            ("Grazetrace projects and predictions", ("*.json", "*.txt")),
            ("All files", "*"),
        ],
    )
    if not source_name:
        return "", 204
    source = Path(source_name)
    if source.suffix.lower() == ".txt":
        with project_input():
            content = source.read_bytes()
        return published_path(content, source.name)
    g.binding = bench.desktop.source(source)
    with project_input():
        if is_project(source):
            event, g.binding = bench.desktop.open(g.binding["key"])
        else:
            event = load_campaign(source)
    bench.desktop.directories.add(source.parent)
    return open_event(event)


@routes.post("/save-project")
def save_project():
    bench = workbench()
    payload = request.get_json(force=True)
    with project_input():
        event, binding = payload["event"], payload["binding"]
    if not isinstance(event, dict) or not isinstance(binding, dict):
        abort(400, description="Expected a Grazetrace event and project binding.")
    if bench.dialogs and (payload.get("save_as") or not binding.get("key")):
        with project_input():
            filename = project_stem(event) + ".project.json"
        name = bench.dialogs.asksaveasfilename(
            title="Save Grazetrace project",
            initialfile=filename,
            defaultextension=".project.json",
            filetypes=[("Grazetrace project", "*.project.json")],
        )
        if not name:
            return "", 204
        path = Path(name)
        if not is_project(path):
            abort(400, description="Choose a filename ending in .project.json.")
        key = bench.desktop.register(path)
        with project_input((ValueError, FileNotFoundError, PermissionError)):
            binding = bench.desktop.open(key)[1] if path.exists() else {"key": key}
    if binding.get("key") is not None and (
        not isinstance(binding["key"], str) or binding["key"] not in bench.desktop.paths
    ):
        abort(400, description="Unknown save target. Reopen the project.")
    with project_input((ValueError, FileNotFoundError, PermissionError)):
        return bench.desktop.save(dict(event, generator=generator()), binding)


@routes.post("/stellar-solution")
def stellar_solution():
    with project_input():
        event = editable_project(json.loads(request.form["plan"]))
        candidates = dr4_counterparts(event["star"].get("source", ""))
    return page("stellar-solution.html", event=event, candidates=candidates)


@routes.post("/plan.html")
@routes.post("/plan")
def plan():
    if "stellar" in request.args:
        with project_input():
            event = editable_project(json.loads(request.form["plan"]))
            old = event["star"]
            star = gaia_star(request.form["designation"])
            if event["title"] == old.get("source"):
                event["title"] = star["source"]
            event["star"] = star
        # A recalculation starts a new desktop project, even when the parent has a binding.
        g.edited = True
        return open_event(event)
    if "star" in request.args:
        with project_input():
            return lookup_star(request.form["id"], workbench().session.data_directory)
    if "find-stretch" in request.args:
        with project_input():
            data = request.get_json()
            return workbench().session.find_stretch(data["star"], data["epoch"])
    if "import" in request.args:
        upload = request.files.get("file")
        if not upload:
            abort(
                400, description="Choose a Grazetrace JSON or published path text file."
            )
        name = Path(upload.filename).name
        if Path(name).suffix.lower() == ".txt":
            return published_path(upload.read(), name)
        with project_input():
            event = json.load(upload)
        return open_event(event)
    if "open" in request.args and workbench().dialogs:
        return open_native()
    return edit()


@routes.post("/projects/<key>")
def edit_project(key):
    desktop = workbench().desktop
    if not desktop or key.removesuffix(".html") not in desktop.paths:
        abort(404)
    return edit()


@routes.post("/<name>")
def edit_loaded_event(name):
    loaded = workbench().events.get(name.removesuffix(".html"))
    if loaded is None:
        abort(404)
    return edit(loaded.document if "inputs" in loaded.document else None)


def edit(campaign=None):
    bench = workbench()
    if request.is_json:
        event = request.get_json()
        if not isinstance(event, dict):
            abort(400, description="Expected a Grazetrace event or station project.")
        with project_input():
            if "station" in request.args or (
                "field" in request.args and "prediction" in event
            ):
                session = bench.session
                view = session.station_view(event)
                if "field" in request.args:
                    view.update(session.station_terrain_map(event))
                    return export_sheet(view, session.data_directory)
                return prediction_response(view)
            event = editable_project(event)
        return update_stations(event, campaign)
    form = request.form
    g.edited = "edited" in form
    with project_input():
        if bench.desktop and "desktop" in form:
            g.binding = json.loads(form["desktop"])
            if not isinstance(g.binding, dict):
                abort(400, description="Expected a desktop project binding.")
        event = json.loads(form["plan"])
        if "recalculate" in form:
            event = dict(editable_project(event), active_station=form["station"])
            g.edited = True
        if "adopt_astronomy" in form:
            event = dict(
                editable_project(event),
                astronomy_sha256=bench.session.astronomy,
                iers_data_version=version("astropy-iers-data"),
            )
            g.edited = True
    if "selected" in request.args:
        with project_input():
            event = editable_project(event)
        g.event = event
        model = form["model"]
        try:
            campaign = bench.session.predict(campaign, event, defer_terrain_map=True)
        except AstronomyChanged:
            raise
        except URLError as error:
            return scout(event, model=model, error=str(error)), 502
        except PROJECT_ERRORS as error:
            return scout(event, model=model, error=str(error)), 400
        g.edited = True
        return render_editor(campaign)
    return open_event(event, campaign)


def update_stations(event, campaign):
    session = workbench().session
    g.event = event
    with project_input():
        if "terrain-map" in request.args:
            return render_terrain_map(session.station_terrain_map(event))
        exporting = "field" in request.args
        try:
            updated = session.predict(
                campaign,
                event,
                estimate_height="height" in request.args,
                defer_terrain_map=not exporting,
            )
        except OutsideLunarWindow:
            if request.args or "track_half_seconds" not in event:
                raise
            extended = session.extend_terrain(event)
            if extended == event["terrain"]:
                raise
            event["terrain"] = extended
            event.pop("terrain_sha256", None)
            event.pop("terrain_error_sha256", None)
            updated = session.predict(campaign, event, defer_terrain_map=True)
    if exporting:
        return export_sheet(updated, session.data_directory)
    return prediction_response(updated)


def prediction_response(campaign):
    view = prediction_view(campaign, editable=True)
    return Response(json.dumps(view, allow_nan=False), mimetype="application/json")


def export_sheet(campaign, directory):
    try:
        roads = station_roads(campaign, directory, download=True)
    except (OSError, ValueError) as error:
        sheet = render_report(campaign, road_error=str(error), data_directory=directory)
        return sheet, {"X-Grazetrace-Offline-Roads": "unavailable"}
    return render_report(campaign, roads, data_directory=directory)
