import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from shapely import box
from shapely.geometry import mapping, shape

from grazetrace.landmarks import station_landmarks
from grazetrace.roads import local_bounds, station_bounds


class StationLandmarks(unittest.TestCase):
    def test_move_reuses_covering_layer_and_acquires_only_uncovered_area(self):
        stations = [{"latitude": 51, "longitude": -1}]
        bounds = local_bounds(station_bounds(stations))
        region = box(*(value / 100 for value in bounds))
        cached = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {"name": "Lake"},
                    "geometry": mapping(box(-2, 50, 0, 52)),
                }
            ],
            "sources": ["survey"],
            "release": "v1",
        }
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch(
                "grazetrace.landmarks.download_vectors",
                side_effect=ValueError("offline"),
            ) as fetch,
        ):
            directory = Path(tmp)
            (directory / "-110_5090_-90_5110-water-landmarks.json").write_text(
                json.dumps(cached)
            )
            for kind in ("building", "land_use", "land"):
                (directory / f"-110_5090_-90_5110-{kind}-landmarks.json").write_text(
                    json.dumps(dict(cached, features=[]))
                )
            for download in (False, True):
                layers, missing = station_landmarks(
                    stations, directory, download=download
                )
                self.assertEqual(missing, [])
                (feature,) = layers["water"]["features"]
                self.assertTrue(shape(feature["geometry"]).equals(region))
                self.assertEqual(layers["water"]["sources"], ["survey"])
            fetch.assert_not_called()
            self.assertEqual(len(list(directory.iterdir())), 4)
            stations[0][
                "longitude"
            ] = -0.90  # The buffered request crosses the eastern edge.
            _, missing = station_landmarks(stations, directory, download=True)
            self.assertCountEqual(missing, ["Water", "Buildings", "Woodland", "Fields"])
            self.assertEqual(fetch.call_count, 4)

    def test_partial_download_keeps_clipped_named_features_and_retries_only_missing(
        self,
    ):
        stations = [{"latitude": 51, "longitude": 12}]
        region = box(11.98, 50.99, 12.02, 51.01)

        def download(kind, bounds, path):
            if kind == "water":
                raise ValueError("provider unavailable")
            feature = {
                "type": "Feature",
                "geometry": mapping(box(11, 50, 13, 52)),
                "properties": {
                    "subtype": "forest",
                    "names": {"primary": "North Wood"},
                    "sources": [{"dataset": "survey"}],
                },
            }
            path.write_text(
                json.dumps({"features": [feature] if kind == "land" else []})
            )
            path.with_suffix(".geojson.state").write_text('{"last_release": "v1"}')

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch(
                "grazetrace.landmarks.download_vectors", side_effect=download
            ) as fetch,
        ):
            directory = Path(tmp)
            layers, missing = station_landmarks(stations, directory, download=True)
            self.assertEqual(missing, ["Water"])
            woodland = layers["land"]
            self.assertEqual(woodland["sources"], ["survey"])
            (feature,) = woodland["features"]
            self.assertEqual(feature["properties"]["name"], "North Wood")
            self.assertTrue(shape(feature["geometry"]).equals(region))
            fetch.reset_mock()
            next(directory.glob("*-building-landmarks.json")).write_text("null")
            cached, _ = station_landmarks(stations, directory, download=False)
            self.assertEqual(
                cached["land"]["features"][0]["properties"], feature["properties"]
            )
            fetch.assert_not_called()
            station_landmarks(stations, directory, download=True)
            self.assertCountEqual(
                [call.args[0] for call in fetch.call_args_list], ["water", "building"]
            )
