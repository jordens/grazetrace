"""Desktop HTTP boundaries, exercised without a browser or astronomy data."""

import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from mooncult.projects import DesktopProjects
from mooncult.templating import render_page
from mooncult.web import create_app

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
    def test_gaia_orbit_requires_component_solution(self):
        client = create_app(
            SimpleNamespace(data_directory=ROOT), [], None, None, ROOT
        ).test_client()
        orbit = b"source_id,astrometry_origin\n42,nss_two_body_orbit\n"
        with patch("mooncult.catalogue.urlopen", return_value=BytesIO(orbit)):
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
        with patch("mooncult.web.update_stations", return_value="updated") as update:
            event = {"title": "Portable project"}
            edited = client.post(
                "/plan",
                base_url=LOCAL,
                headers={"Origin": LOCAL},
                json=dict(event, prediction={"provenance": "x" * 65536}),
            )
            self.assertEqual(edited.status_code, 200)
            update.assert_called_once_with(event, None)
        with patch("mooncult.web.open_event", return_value="scouting") as opened:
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
            patch("mooncult.web.render_page", side_effect=KeyError("renderer defect")),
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
