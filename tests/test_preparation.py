import tempfile
import unittest
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch
from urllib.error import HTTPError

import numpy as np
import rasterio
from rasterio.coords import BoundingBox
from rasterio.transform import from_origin

from grazetrace.fetch import LOLA, LOLA_MIRROR, fetch
from grazetrace.polar_cache import (
    cached_crops,
    polar_crop,
    raster_rows,
    remote_revision,
)
from grazetrace.preparation import depth_window, resolve_terrain, scan_terrain
from grazetrace.terrain import PolarLola, terrain_checksums


class ReferenceDownload(unittest.TestCase):
    def test_lola_mirror_requires_the_same_digest(self):
        url = LOLA + "ldem_16.img"
        files = {url: sha256(b"reference").hexdigest()}
        outage = HTTPError(url, 500, "unavailable", {}, None)
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for responses in ([BytesIO(b"wrong")], [outage, BytesIO(b"wrong")]):
                with patch("grazetrace.fetch.urlopen", side_effect=responses) as get:
                    with self.assertRaisesRegex(ValueError, "digest changed"):
                        fetch(directory, files=files)
                    self.assertEqual(get.call_count, len(responses))
                    self.assertEqual(list(directory.iterdir()), [])
            with patch(
                "grazetrace.fetch.urlopen", side_effect=[outage, BytesIO(b"reference")]
            ) as get:
                fetch(directory, files=files)
                self.assertEqual(get.call_args.args[0], LOLA_MIRROR + "LDEM_16.IMG")
                self.assertEqual((directory / "ldem_16.img").read_bytes(), b"reference")


class NativeCrop(unittest.TestCase):
    def test_revision_survives_temporary_service_failure(self):
        url = "https://example.org/terrain.tif"
        unavailable = HTTPError(url, 503, "Unavailable", {}, None)
        reply = MagicMock()
        reply.__enter__.return_value.headers = {"ETag": '"revision"'}
        with (
            patch("grazetrace.polar_cache.sleep"),
            patch("grazetrace.polar_cache.urlopen", side_effect=[unavailable, reply]),
        ):
            self.assertEqual(remote_revision(url), ('"revision"', "", ""))

    def test_polar_margin_selects_fine_grid_on_first_visit_and_offline(self):
        # A meridional cut through 69° N passes below 60° under the global
        # radius bound, but its contributing terrain stays poleward of 60°.
        lat = np.radians(69)
        radial = np.array([[np.cos(lat), 0, np.sin(lat)]])
        ray = np.array([[-np.sin(lat), 0, np.cos(lat)]])
        self.assertIsNone(depth_window(radial, ray, 1, 1720000))
        area = depth_window(radial, ray, 1, PolarLola.reference)
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            parent = directory / "LDEM_60N_60MPP_ADJ.TIF"
            with rasterio.open(
                parent,
                "w",
                driver="GTiff",
                count=1,
                dtype="float32",
                width=round((area.right - area.left) / 60),
                height=round((area.top - area.bottom) / 60),
                crs=PolarLola.projections[1][0],
                transform=from_origin(area.left, area.top, 60, 60),
            ):
                pass  # The zero-elevation grid represents the reference sphere.
            self.assertIsNone(scan_terrain(directory, radial, ray, offline=True))
            chosen = scan_terrain(directory, radial, ray)
            with rasterio.open(directory / chosen) as crop:
                self.assertEqual(crop.bounds, area)
            parent.unlink()
            self.assertEqual(scan_terrain(directory, radial, ray, offline=True), chosen)
            # At 65° the tangent height cannot exclude a ridge below 60°.
            lat = np.radians(65)
            radial = np.array([[np.cos(lat), 0, np.sin(lat)]])
            ray = np.array([[-np.sin(lat), 0, np.cos(lat)]])
            self.assertEqual(scan_terrain(directory, radial, ray), "ldem_16.lbl")

    def test_interrupted_transfer_reuses_only_completed_rows_of_same_revision(self):
        area = rasterio.windows.Window(120, 300, 2, 513)
        first = np.ma.array(np.ones((512, 2), dtype="float32"))
        last = np.ma.array([[4, 5]], dtype="float32")
        with tempfile.TemporaryDirectory() as tmp:
            checkpoint = Path(tmp) / "revision-one"
            source = Mock()
            source.read.side_effect = [first, OSError("interrupted")]
            with self.assertRaises(OSError):
                list(raster_rows(source, area, checkpoint))
            source.read.side_effect = [last]
            rows = list(raster_rows(source, area, checkpoint, strips_per_read=4))
            np.testing.assert_array_equal(rows[0][1], first)
            np.testing.assert_array_equal(rows[1][1], last)
            source.read.side_effect = [np.ma.concatenate([first + 1, last])]
            revised = list(
                raster_rows(source, area, Path(tmp) / "revision-two", strips_per_read=4)
            )
            np.testing.assert_array_equal(revised[0][1], first + 1)
            np.testing.assert_array_equal(revised[1][1], last)

    def test_larger_window_uses_one_revision_and_reopens_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "a-lola60.tif").write_bytes(b"unreadable cache entry")
            source = directory / "LDEM_60S_60MPP_ADJ.TIF"
            pixels = np.arange(1024, dtype="float32")[None, :]
            with rasterio.open(
                source,
                "w",
                driver="GTiff",
                width=1024,
                height=1,
                count=1,
                dtype="float32",
                crs=PolarLola.projections[-1][0],
                transform=from_origin(0, 60, 60, 60),
            ) as raster:
                raster.write(pixels, 1)
            left = BoundingBox(0, 0, 512 * 60, 60)
            full = BoundingBox(0, 0, 1024 * 60, 60)
            small = polar_crop(directory, left)
            saved = {
                "terrain": small,
                "terrain_sha256": terrain_checksums(directory / small),
            }
            (directory / small).unlink()
            self.assertEqual(resolve_terrain(directory, saved), small)
            self.assertEqual(
                terrain_checksums(directory / small), saved["terrain_sha256"]
            )
            self.assertEqual(cached_crops(directory, left, 1), [])
            # A revision under the same product name changes the overlapping cells.
            pixels[:, :512] += 1000
            with rasterio.open(source, "r+") as raster:
                raster.write(
                    pixels[:, :512],
                    1,
                    window=rasterio.windows.Window(0, 0, 512, 1),
                )
            large = polar_crop(directory, full)
            archived = directory / "original.tif"
            (directory / small).rename(archived)
            with self.assertRaisesRegex(ValueError, "differs from the saved plan"):
                resolve_terrain(directory, saved)
            self.assertFalse((directory / small).exists())
            archived.rename(directory / small)
            source.rename(directory / "upstream-offline.tif")
            self.assertEqual(polar_crop(directory, full), large)
            with rasterio.open(directory / large) as raster:
                np.testing.assert_array_equal(raster.read(1), pixels)
            (directory / large).rename(directory / "first-lola60.tif")
            self.assertEqual(polar_crop(directory, left), small)
