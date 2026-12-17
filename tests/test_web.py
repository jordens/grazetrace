"""Desktop HTTP boundaries, exercised without a browser or astronomy data."""

import json
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import URLError

from grazetrace.projects import DesktopProjects
from grazetrace.session import PlanningSession
from grazetrace.templating import render_page
from grazetrace.web import create_app

ROOT = Path(__file__).resolve().parents[1]
LOCAL = "http://127.0.0.1:8765"


class StationMap(unittest.TestCase):
    def test_map_credit_accepts_plain_survey_names(self):
        page = render_page(
            "station-map.html",
            map_data={"event": None, "sources": ["Survey <west> & east"]},
            editable=False,
            chart=None,
        )
        self.assertIn("Survey &lt;west&gt; &amp; east", page)


class DesktopRequests(unittest.TestCase):
    def test_new_project_keeps_same_title_solutions(self):
        app = create_app(
            SimpleNamespace(data_directory=ROOT / "data"), [], None, None, ROOT
        )
        bench = app.extensions["grazetrace"]
        events = {
            release: SimpleNamespace(
                event={
                    "title": "Shared title",
                    "star": {"source": f"Gaia {release} 9007199254740993"},
                }
            )
            for release in ("DR3", "DR4")
        }
        client = app.test_client()
        with patch.object(bench, "events", events):
            page = client.get("/new").get_data(as_text=True)
            for release in events:
                self.assertIn(f"Gaia {release} 9007199254740993", page)

    @unittest.skipUnless(
        (ROOT / "data/xz80q.dat").exists(), "needs the XZ80Q catalogue"
    )
    def test_bright_star_resolves_without_gaia(self):
        client = create_app(
            SimpleNamespace(data_directory=ROOT / "data"), [], None, None, ROOT
        ).test_client()
        with patch(
            "grazetrace.catalogue.gaia_star",
            side_effect=AssertionError("unexpected Gaia request"),
        ):
            for target in ("ZC 1487", "XZ80Q SAO 98967"):
                result = client.post(
                    "/plan?star",
                    data={"id": target},
                    base_url=LOCAL,
                    headers={"Origin": LOCAL},
                )
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json["source"], "XZ80Q 15260")
                self.assertIn("ZC 1487", result.json["identifiers"])

    def test_issued_contacts_open_without_a_solver(self):
        path = ROOT / "events/berlin.project.json"
        project = json.loads(path.read_bytes())
        with TemporaryDirectory() as directory:
            client = create_app(
                SimpleNamespace(data_directory=Path(directory)),
                [path],
                None,
                None,
                ROOT,
            ).test_client()
            for response in (
                client.get("/berlin.project"),
                client.post(
                    "/plan?import",
                    data={"file": (BytesIO(path.read_bytes()), path.name)},
                    base_url=LOCAL,
                    headers={"Origin": LOCAL},
                ),
            ):
                self.assertEqual(response.status_code, 200)
                html = response.get_data(as_text=True)
                self.assertIn("Issued station positions", html)
                self.assertIn(project["prediction"]["epoch"], html)
                self.assertEqual(
                    html.count("<tbody data-station="), len(project["stations"])
                )

    def test_prepared_contacts_without_provenance_open_as_issued(self):
        path = ROOT / "events/berlin.project.json"
        project = json.loads(path.read_bytes())
        prediction = project.pop("prediction")
        document = {
            "inputs": {"event": project},
            "epoch": prediction["epoch"],
            "stations": [
                s | prediction["stations"][s["name"]] for s in project["stations"]
            ],
        }
        client = create_app(
            SimpleNamespace(data_directory=ROOT), [], None, None, ROOT
        ).test_client()
        response = client.post(
            "/plan?import",
            data={"file": (BytesIO(json.dumps(document).encode()), "prepared.json")},
            base_url=LOCAL,
            headers={"Origin": LOCAL},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Issued station positions", response.get_data(as_text=True))

    def test_only_the_supplied_file_is_served_for_download(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "sample.json"
            path.write_bytes((ROOT / "events/berlin.json").read_bytes())
            sidecars = ["sample.pdf", "sample.svg", "sample-field.html"]
            for name in sidecars:
                (path.parent / name).write_text("adjacent file")
            client = create_app(
                SimpleNamespace(data_directory=path.parent), [path], None, None, ROOT
            ).test_client()
            with client.get("/sample.json") as response:
                self.assertEqual(response.data, path.read_bytes())
            for name in sidecars:
                self.assertEqual(client.get("/" + name).status_code, 404)

    def test_first_download_can_be_retried_from_scout(self):
        with TemporaryDirectory() as directory, PlanningSession(directory) as session:
            client = create_app(session, [], None, None, ROOT).test_client()
            with patch("grazetrace.fetch.urlopen", side_effect=URLError("offline")):
                response = client.get("/berlin.project?scout")
            self.assertEqual(response.status_code, 502)
            self.assertIn("de440s.bsp", response.get_data(as_text=True))
            self.assertIn(
                'href="/berlin.project?scout"', response.get_data(as_text=True)
            )
            # Opening the example uses today's astronomy; downloading it preserves the issued plan.
            with patch.object(session, "track_preview", return_value=[]) as preview:
                self.assertEqual(client.get("/berlin.project?scout").status_code, 200)
            self.assertNotIn("astronomy_sha256", preview.call_args.args[0])
            with client.get("/berlin.project.json") as issued:
                self.assertIn("astronomy_sha256", issued.json)

    def test_stellar_copy_uses_chosen_counterpart_and_keeps_array(self):
        project = {
            "title": "Target",
            "star": {"source": "Gaia DR3 41 (Target)", "identifiers": ["Target"]},
            "stations": [{"name": "B", "height": 73.1}],
            "active_station": "B",
            "observations": [{"records": [{"dark": [[1, 2]]}]}],
            "prediction": {"epoch": "previous forecast"},
        }
        client = create_app(
            SimpleNamespace(data_directory=ROOT), [], None, None, ROOT
        ).test_client()
        local = {"base_url": LOCAL, "headers": {"Origin": LOCAL}}
        data = {"plan": json.dumps(project)}
        neighbours = (
            b"source_id,angular_distance,magnitude_difference,probable_match\n"
            b"42,2.1,0.01,true\n43,80.1,1.5,false\n"
        )
        with patch("grazetrace.catalogue.urlopen", return_value=BytesIO(neighbours)):
            choices = client.post("/stellar-solution", data=data, **local)
        self.assertEqual(choices.status_code, 200)
        for candidate in ("Gaia DR4 42", "Gaia DR4 43"):
            self.assertIn(candidate, choices.get_data(as_text=True))
        with (
            patch(
                "grazetrace.web.gaia_star", return_value={"source": "Gaia DR4 43"}
            ) as lookup,
            patch("grazetrace.web.open_event", return_value="new prediction") as opened,
        ):
            result = client.post(
                "/plan?stellar", data=dict(data, designation="Gaia DR4 43"), **local
            )
        self.assertEqual(result.status_code, 200)
        lookup.assert_called_once_with("Gaia DR4 43")
        revised = opened.call_args.args[0]
        self.assertEqual(revised["star"], {"source": "Gaia DR4 43"})
        self.assertEqual(revised["stations"], project["stations"])
        self.assertEqual(revised["active_station"], "B")
        self.assertEqual(revised["observations"], project["observations"])
        self.assertNotIn("prediction", revised)

    def test_sao_lookup_returns_named_gaia_solution_or_requests_component(self):
        client = create_app(
            SimpleNamespace(data_directory=ROOT), [], None, None, ROOT
        ).test_client()
        designation = "Gaia DR3 123"

        def lookup(*responses):
            with patch(
                "grazetrace.catalogue.urlopen", side_effect=map(BytesIO, responses)
            ):
                return client.post(
                    "/plan?star",
                    data={"id": "sao12345"},
                    base_url=LOCAL,
                    headers={"Origin": LOCAL},
                )

        result = lookup(
            f"source_id\n{designation}\n".encode(),
            b"source_id,ref_epoch,ra,dec,pmra,pmdec,parallax,radial_velocity\n"
            b"123,2016,90,20,,,,\n",
        )
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json["source"], designation)
        self.assertEqual(result.json["identifiers"], ["SAO 12345"])
        for rows in ("", "Gaia DR3 41\nGaia DR3 42\n"):
            result = lookup(("source_id\n" + rows).encode())
            self.assertEqual(result.status_code, 400)
            self.assertIn("component", result.get_data(as_text=True))

    def test_gaia_position_only_project(self):
        client = create_app(
            SimpleNamespace(data_directory=ROOT), [], None, None, ROOT
        ).test_client()
        catalogue = (
            b"source_id,astrometry_origin,winning_source_id_astro,unreliable_astrometry,"
            b"ref_epoch,ra,dec,pmra,pmdec,parallax,radial_velocity,ra_error,dec_error\n"
            b"42,all_source_astrometry,42,,2016,90,20,,,,,0.2,0.3\n"
        )
        with patch("grazetrace.catalogue.urlopen", return_value=BytesIO(catalogue)):
            result = client.post(
                "/plan?star",
                data={"id": "Gaia DR4 42"},
                base_url=LOCAL,
                headers={"Origin": LOCAL},
            )
        self.assertEqual(result.status_code, 200)
        star = result.get_json()
        self.assertIsNone(star["parallax_mas"])
        self.assertIn("pm_ra_cosdec_mas_yr", star["provenance"]["assumed"])
        self.assertNotIn("astrometry_errors", star)
        self.assertEqual(star["position_errors_mas"], [0.2, 0.3])

    def test_gaia_orbit_requires_component_solution(self):
        client = create_app(
            SimpleNamespace(data_directory=ROOT), [], None, None, ROOT
        ).test_client()
        orbit = b"source_id,astrometry_origin\n42,nss_two_body_orbit\n"
        with patch("grazetrace.catalogue.urlopen", return_value=BytesIO(orbit)):
            result = client.post(
                "/plan?star",
                base_url=LOCAL,
                headers={"Origin": LOCAL},
                data={"id": "Gaia DR4 42"},
            )
        self.assertEqual(result.status_code, 400)
        self.assertIn("nss_two_body_orbit", result.get_data(as_text=True))

    def test_bad_import_and_broken_renderer_have_distinct_responses(self):
        app = create_app(SimpleNamespace(data_directory=ROOT), [], None, None, ROOT)
        client = app.test_client()
        invalid = client.post(
            "/plan?import",
            base_url=LOCAL,
            headers={"Origin": LOCAL},
            data={"file": (BytesIO(b"not a published path"), "path.txt")},
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(invalid.mimetype, "text/plain")
        with patch("grazetrace.web.update_stations", return_value="updated") as update:
            event = {"title": "Portable project"}
            edited = client.post(
                "/plan",
                base_url=LOCAL,
                headers={"Origin": LOCAL},
                json=dict(event, prediction={"provenance": "x" * 65536}),
            )
            self.assertEqual(edited.status_code, 200)
            update.assert_called_once_with(event, None)
        with patch("grazetrace.web.open_event", return_value="scouting") as opened:
            plan = '{"title":"' + "x" * 510_000 + '"}'
            rescout = client.post(
                "/plan?scout",
                base_url=LOCAL,
                headers={"Origin": LOCAL},
                data={"plan": plan},
            )
            self.assertEqual(rescout.status_code, 200)
            self.assertEqual(len(opened.call_args.args[0]["title"]), 510_000)
        malformed = client.post(
            "/plan",
            base_url=LOCAL,
            headers={"Origin": LOCAL},
            json={"elevation_sources": []},
        )
        self.assertEqual(malformed.status_code, 400)
        with (
            patch(
                "grazetrace.web.render_page", side_effect=KeyError("renderer defect")
            ),
            self.assertLogs(app.logger, "ERROR") as errors,
        ):
            broken = client.get("/new", base_url=LOCAL)
        self.assertEqual(broken.status_code, 500)
        self.assertIn("renderer defect", errors.output[0])

    def test_only_local_browser_can_save(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            event = {
                "title": "Example",
                "epoch": "2030-01-01",
                "reference": {},
                "star": {},
            }
            desktop = DesktopProjects(root, [])
            app = create_app(
                SimpleNamespace(data_directory=root), [], desktop, None, ROOT
            )
            client = app.test_client()
            payload = {"event": event, "binding": {}}

            for headers in (
                {},
                {"Origin": "https://example.org"},
                {"Origin": LOCAL, "Host": "example.org:8765"},
            ):
                with self.subTest(headers=headers):
                    response = client.post(
                        "/save-project", base_url=LOCAL, headers=headers, json=payload
                    )
                    self.assertEqual(response.status_code, 403)
            self.assertEqual(desktop.list(), {})

            response = client.post(
                "/save-project",
                base_url=LOCAL,
                headers={"Origin": LOCAL},
                json=payload,
                environ_overrides={"CONTENT_LENGTH": str(64 * 2**20 + 1)},
            )
            self.assertEqual(response.status_code, 413)
            response = client.post(
                "/save-project",
                base_url=LOCAL,
                headers={"Origin": LOCAL},
                json=dict(
                    payload, event=dict(event, prediction={"provenance": "x" * 65536})
                ),
            )
            self.assertEqual(response.status_code, 200)
