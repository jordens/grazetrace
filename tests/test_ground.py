import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import rasterio
from rasterio.io import MemoryFile
from rasterio.transform import from_origin

from grazetrace.ground import (
    GLO90_NOTICE,
    HeightUnavailable,
    estimate_station_height,
    glo90_tile,
    instrument_height,
    instrument_offset,
    resolve_stations,
)
from grazetrace.report_notes import elevation_credits


class StationHeight(unittest.TestCase):
    def test_german_point_is_saved_and_unavailable_survey_uses_global_surface(self):
        response = b"""{"Attributes":{"Longitude":13.34,"Latitude":52.26,"IsError":false,
            "Elevation":43.23,"Actuality":"2010-11-20","Origin":"DE-BB","Attribution":"LGB",
            "TileIndex":"33_386_5791"}}"""
        site = {"longitude": 13.34, "latitude": 52.26}
        with (
            TemporaryDirectory() as directory,
            patch("grazetrace.ground.urlopen", return_value=BytesIO(response)) as point,
            patch("grazetrace.ground.fetch") as download,
            patch("grazetrace.ground.rasterio.open"),
            patch("grazetrace.ground.geoid_undulation", return_value=40.276),
            patch("grazetrace.ground.global_surface") as global_lookup,
        ):
            placed = instrument_height(site, [], 0, 1, Path(directory))
            self.assertAlmostEqual(placed["height"], 84.506)
            self.assertEqual(placed["mapped_surface"]["tile"], "33_386_5791")
            self.assertAlmostEqual(
                estimate_station_height(placed, [], Path(directory), 2)["height"],
                85.506,
            )
            point.assert_called_once()
            download.assert_called_once()
            global_lookup.assert_not_called()
            point.side_effect = TimeoutError()
            global_lookup.return_value = {"height": 80, "source": "Copernicus GLO-90"}
            self.assertEqual(
                instrument_height(site, [], 0, 1, Path(directory))["height"], 81
            )
            download.assert_called_once()

    def test_native_samples_across_degree_and_date_line(self):
        tile, longitude = glo90_tile(-85.5, 179.999)
        self.assertIn("S86_00_W180", tile)
        self.assertAlmostEqual(longitude, -180.001)
        self.assertIn("S02_00_E179", glo90_tile(-1, 179.999)[0])

    def test_saved_array_profile_station(self):
        event = {"reference": {"height": 80}, "instrument_offset_m": 1}
        sites = [{"name": name, "longitude": 10, "latitude": 20} for name in "ABCD"]
        sites[0]["height"] = 65
        resolved, active = resolve_stations(event, sites, [])
        self.assertEqual(active, dict(sites[2], height=80, height_source="reference"))
        self.assertEqual(resolved[0], sites[0])
        self.assertEqual(
            resolve_stations(dict(event, active_station="A"), sites, [])[1], sites[0]
        )
        with self.assertRaisesRegex(ValueError, "unknown active station"):
            resolve_stations(dict(event, active_station="E"), sites, [])
        with self.assertRaisesRegex(ValueError, "distinct name"):
            resolve_stations(event, [sites[0], sites[0]], [])
        with self.assertRaisesRegex(ValueError, "one and 64"):
            resolve_stations(event, [], [])

    def test_global_surface_adds_geoid_and_instrument_offset(self):
        tile = "Copernicus_DSM_COG_30_S02_00_W003_00_DEM.tif"
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for name, pixels in [
                (tile, [[80, 80], [80, 80]]),
                ("us_nga_egm08_25.tif", [[20, 22], [22, 24]]),
            ]:
                with rasterio.open(
                    directory / name,
                    "w",
                    driver="GTiff",
                    width=2,
                    height=2,
                    count=1,
                    dtype="float32",
                    crs="EPSG:4326",
                    transform=from_origin(-3, -1, 0.5, 0.5),
                ) as raster:
                    raster.write(np.asarray(pixels, dtype="float32"), 1)
            site = {
                "latitude": -1.5,
                "longitude": -2.5,
                "height": 50,
                "height_source": "reference",
            }
            estimate = estimate_station_height(site, [], directory, 1.5)
            placed = instrument_height(
                {"latitude": -1.5, "longitude": -2.5}, [], 0, 1.5, directory
            )
            self.assertEqual(placed["height"], estimate["height"])
            self.assertEqual(placed["height_source"], estimate["height_source"])
            self.assertEqual(estimate["height"], 103.5)
            self.assertEqual(estimate["mapped_surface"]["height"], 102)
            surveyed = dict(site, height=99, height_source="manual")
            lookup = estimate_station_height(surveyed, [], directory, 1.5)
            self.assertEqual(lookup["height"], 103.5)
            self.assertEqual(
                lookup["height_source"], lookup["mapped_surface"]["source"]
            )
            self.assertEqual(lookup["mapped_surface"]["height"], 102)
            self.assertEqual(lookup["mapped_surface"]["file"], tile)
            local = {
                "height_source": "manual",
                "sightline": {"surface": {"source": "Local lidar"}},
            }
            credits = elevation_credits([estimate, surveyed, lookup, local])
            self.assertIn("Local lidar", credits)
            self.assertEqual(sum(GLO90_NOTICE in credit for credit in credits), 1)

            # A local geoid alone suffices when the surface comes from a point query.
            with patch("grazetrace.ground.urlopen") as point:
                point.return_value = BytesIO(b'{"elevation":[80]}')
                (directory / tile).rename(directory / "saved.tif")
                queried = estimate_station_height(site, [], directory, 1.5)
                self.assertEqual(queried["height"], estimate["height"])
                self.assertIn("Open-Meteo", " ".join(elevation_credits([queried])))
                self.assertNotIn("file", queried["mapped_surface"])
                point.assert_called_once()

            open_raster = rasterio.open
            with (
                patch(
                    "grazetrace.ground.urlopen",
                    return_value=BytesIO(b'{"elevation":[null]}'),
                ),
                patch(
                    "grazetrace.ground.rasterio.open",
                    side_effect=lambda path: open_raster(
                        directory / "saved.tif"
                        if str(path).startswith("https://copernicus-")
                        else path
                    ),
                ),
            ):
                recovered = estimate_station_height(site, [], directory, 1.5)
                self.assertEqual(recovered["height"], estimate["height"])
                self.assertEqual(recovered["mapped_surface"]["file"], tile)
                self.assertFalse((directory / tile).exists())

            # With networking disabled, moving a pin requires actual coverage.
            with (
                patch.dict("os.environ", GRAZETRACE_ELEVATION="offline"),
                patch(
                    "grazetrace.ground.urlopen",
                    side_effect=AssertionError("network lookup"),
                ),
            ):
                with self.assertRaisesRegex(HeightUnavailable, tile):
                    estimate_station_height(site, [], directory, 1.5)
                self.assertEqual(
                    estimate_station_height(queried, [], directory, 2)["height"], 104
                )
                (directory / "saved.tif").rename(directory / tile)
                self.assertEqual(
                    estimate_station_height(site, [], directory, 1.5)["height"], 103.5
                )

    def test_move_across_coverage_and_restore_surveyed_height(self):
        site = {"longitude": 1.5, "latitude": 1.5}
        with (
            MemoryFile() as memory,
            memory.open(
                driver="GTiff",
                width=2,
                height=1,
                count=1,
                dtype="float32",
                transform=from_origin(1, 2, 1, 1),
                nodata=-9999,
            ) as ground,
        ):
            ground.write(np.array([[82, -9999]], dtype="float32"), 1)
            ground.update_tags(SOURCE="survey", DATASET="Lidar20", EDITION="2024")
            ground_site = instrument_height(site, [ground], 70, instrument_offset({}))
            self.assertEqual(
                (ground_site["height"], ground_site["height_source"]), (83, "survey")
            )
            sample = ground_site["mapped_surface"]
            self.assertEqual(
                (sample["dataset"], sample["edition"]), ("Lidar20", "2024")
            )
            for lon in (2.5, 3.5):
                moved = dict(site, longitude=lon)
                self.assertEqual(
                    instrument_height(moved, [ground], 70, 1)["height"], 70
                )
            saved = dict(site, height=70, height_source="reference")
            self.assertEqual(instrument_height(saved, [ground], 70, 1), saved)
            surveyed = dict(site, height=85, height_source="manual")
            self.assertEqual(instrument_height(surveyed, [ground], 70, 1), surveyed)
