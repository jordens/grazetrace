import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from shapely import box
from shapely.geometry import mapping, shape

from grazetrace.landmarks import station_landmarks


class StationLandmarks(unittest.TestCase):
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
