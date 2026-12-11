import json
import tempfile
import unittest
from pathlib import Path

from grazetrace.campaign import load_campaign
from grazetrace.fetch import FILES, KERNELS, AstronomyChanged, verify_astronomy
from grazetrace.geometry import RAY_MODEL
from grazetrace.report_notes import light_path_notes
from grazetrace.roads import configured_road_extract, station_roads


class CampaignFiles(unittest.TestCase):
    def test_ray_displacements_preserve_axes_and_legacy_magnitude(self):
        campaign = {"ray_model": RAY_MODEL, "active_station": "B"}
        shifts = dict.fromkeys(
            ("space_motion", "parallax", "solar_bending", "atmosphere", "lunar_centre"),
            (0, 0),
        )
        shifts["solar_bending"] = [-0.0084, 11237.56]
        model, table = light_path_notes(campaign, {}, {"ray_shifts_m": shifts})
        self.assertIn("solar bending", model.text)
        self.assertIn("station B", table.text)
        self.assertIn(
            ("Solar-bent − straight chord", "−0.0084", "+11,238"),
            table.displacements,
        )
        (legacy,) = light_path_notes(campaign, {}, {"solar_bending_m": 2})
        self.assertIn("2 m", legacy.text)
        self.assertFalse(legacy.displacements)

    def test_moved_stations_select_the_local_extract(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for name, west in (("original", 10), ("scouted", 11)):
                path = directory / f"{name}-roads.geojson"
                path.touch()
                path.with_suffix(".geojson.state").write_text(
                    json.dumps(
                        {
                            "bbox": {
                                "xmin": west,
                                "xmax": west + 1,
                                "ymin": 50,
                                "ymax": 51,
                            }
                        }
                    )
                )
            plan = {"scouting": {"roads": "original-roads.geojson"}}
            stations = [{"latitude": 50.5, "longitude": 11.5}]
            campaign = {"stations": stations, "inputs": {"event": plan}}
            self.assertEqual(
                station_roads(campaign, directory, download=False).name,
                "scouted-roads.geojson",
            )
            stations.append({"latitude": 50.5, "longitude": 10.5})
            self.assertIsNone(station_roads(campaign, directory, download=False))

    def test_kernel_identity_for_new_and_saved_plans(self):
        installed = {"de440s.bsp": "different revision"}
        with self.assertRaisesRegex(ValueError, "de440s.bsp"):
            verify_astronomy({}, installed)
        verify_astronomy({"astronomy_sha256": installed}, installed)
        reference = {
            Path(url).name: hash_
            for url, hash_ in FILES.items()
            if Path(url).name in KERNELS
        }
        with self.assertRaisesRegex(AstronomyChanged, "table"):
            verify_astronomy(
                {"astronomy_sha256": reference}, dict(reference, table="updated")
            )
        with self.assertRaises(ValueError) as rejected:
            verify_astronomy({"astronomy_sha256": reference}, installed)
        self.assertNotIsInstance(rejected.exception, AstronomyChanged)

    def test_scouting_defaults_travel_with_a_saved_plan(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            source = directory / "candidate.json"
            source.write_text('{"title":"Graze"}')
            self.assertNotIn("scouting", load_campaign(source))
            source.with_suffix(".scouting.json").write_text('{"roads":"local.geojson"}')
            plan = load_campaign(source)
            self.assertIsNone(configured_road_extract(plan, directory))
            extract = directory / "local.geojson"
            extract.touch()
            relocated = directory / "deployment.json"
            relocated.write_text(json.dumps(plan))
            relocated.with_suffix(".scouting.json").write_text(
                '{"roads":"other.geojson"}'
            )
            self.assertEqual(
                configured_road_extract(load_campaign(relocated), directory), extract
            )
            plan["scouting"]["roads"] = str(extract)
            self.assertIsNone(configured_road_extract(plan, directory))
