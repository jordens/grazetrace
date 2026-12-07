import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from mooncult.campaign import editable_project
from mooncult.projects import DesktopProjects, ProjectChanged


class ProjectFiles(unittest.TestCase):
    def test_import_uses_issued_stations_and_time_origin(self):
        prediction = {
            "inputs": {"event": {"stations": [{"name": "Earlier", "height": 80}]}},
            "epoch": "2026-02-01T04:05:06Z",
            "stations": [{"name": "Issued", "height": 82.4, "dark": []}],
            "active_station": "Issued",
        }
        project = editable_project(prediction)
        self.assertEqual(project["stations"], [{"name": "Issued", "height": 82.4}])
        self.assertEqual(project["active_station"], "Issued")
        self.assertEqual(project["timeline_epoch"], prediction["epoch"])

    def test_seed_project_reopens_after_restart_and_detects_conflicts(self):
        event = {"title": "Graze", "epoch": "2026-01-01", "reference": {}, "star": {}}
        with TemporaryDirectory() as tmp:
            seed = Path(tmp) / "event.json"
            seed.write_text(json.dumps(event))
            directory = Path(tmp) / "workspace"
            projects = DesktopProjects(directory, [seed])
            target = projects.source(seed)
            saved = projects.save(event, target)
            path = seed.with_suffix(".project.json")
            self.assertEqual(Path(saved["path"]), path)
            with self.assertRaises(ProjectChanged):
                projects.save(event, target)
            projects = DesktopProjects(directory, [seed])
            self.assertEqual(list(projects.list().values()), [path])
            original, reopened = projects.open(saved["key"])
            self.assertEqual(original, event)
            edited = dict(event, station_count=3)
            projects.save(edited, reopened)
            with self.assertRaises(ProjectChanged):
                projects.save(event, reopened)
            self.assertEqual(json.loads(path.read_text()), edited)
            self.assertEqual(json.loads(seed.read_text()), event)
            first = projects.save(event, {})
            second = projects.save(event, {})
            self.assertEqual(Path(first["path"]).parent, directory)
            self.assertNotEqual(first["path"], second["path"])
