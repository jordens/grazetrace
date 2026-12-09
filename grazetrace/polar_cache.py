"""Read and cache native polar LOLA windows from local or remote GeoTIFFs."""

import re
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from time import sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import numpy as np
import rasterio
from rasterio.coords import BoundingBox
from rasterio.transform import from_origin
from rasterio.windows import Window, from_bounds

from .fetch import digest
from .terrain import POLAR_SOURCES, PolarLola, adjusted_product


def contains(outer, inner):
    return (
        outer.left <= inner.left
        and outer.bottom <= inner.bottom
        and outer.right >= inner.right
        and outer.top >= inner.top
    )


def native_grid(source, pole=-1):
    t = source.transform
    return (
        source.crs in PolarLola.projections[pole]
        and source.dtypes == ("float32",)
        and source.scales == (1,)
        and source.offsets == (0,)
        and (t.a, t.b, t.d, t.e) == (60, 0, 0, -60)
        and t.c % 60 == 0
        and t.f % 60 == 0
    )


def cached_crops(directory, extent, pole):
    """Local grids covering the window, smallest first to limit solver memory."""
    candidates = []
    for path in (*directory.glob("*-lola60.tif"), *directory.glob("lola60-cut-*.tif")):
        try:
            with rasterio.open(path) as src:
                if (
                    contains(src.bounds, extent)
                    and native_grid(src, pole)
                    and adjusted_product(src, pole)
                ):
                    candidates.append((src.width * src.height, path.name))
        except rasterio.errors.RasterioIOError:
            continue
    return [name for _, name in sorted(candidates)]


def polar_crop(directory, extent, pole=-1):
    """Reuse a containing crop or read the requested window from one product."""
    if crops := cached_crops(directory, extent, pole):
        return crops[0]
    hemisphere = "n" if pole == 1 else "s"
    name = f"lola60-cut-{hemisphere}-" + "_".join(str(int(v)) for v in extent) + ".tif"
    write_window(directory / name, extent, pole, POLAR_SOURCES[pole])
    return name


def restore_crop(path, expected):
    """Recreate a saved native window, publishing it only on an exact file match."""
    # Early southern crops predate the explicit hemisphere in the file name.
    match = re.fullmatch(
        r"lola60-cut-(?:([ns])-)?(-?\d+)_(-?\d+)_(-?\d+)_(-?\d+)\.tif", path.name
    )
    if not match:
        return
    pole = 1 if match[1] == "n" else -1
    extent = BoundingBox(*map(int, match.groups()[1:]))
    if any(v % 60 for v in extent) or not (
        extent.left < extent.right and extent.bottom < extent.top
    ):
        raise ValueError(f"{path.name} does not describe a native 60 m lunar window.")
    write_window(path, extent, pole, POLAR_SOURCES[pole], expected=expected)


def remote_revision(url):
    """HTTP representation validators for reusing decoded rows across requests."""
    request = Request(url, method="HEAD")
    for attempt in range(3):
        try:
            with urlopen(request, timeout=30) as reply:
                headers = reply.headers
            break
        except HTTPError as error:
            error.close()
            if error.code in (405, 501):
                return None
            if error.code not in (502, 503, 504) or attempt == 2:
                raise
            sleep(2**attempt)
    etag = headers.get("ETag", "")
    modified = headers.get("Last-Modified", "")
    if etag and not etag.startswith("W/") or modified:
        return etag, modified, headers.get("Content-Length", "")
    return None


def raster_rows(src, window, checkpoint, *, strips_per_read=1):
    """Yield decoded 512-row strips; publish each checkpoint atomically."""
    read_end = 0
    for row in range(0, int(window.height), 512):
        height = min(512, window.height - row)
        path = checkpoint.with_suffix(f".{row}.npy") if checkpoint else None
        if path:
            try:
                pixels = np.load(path, allow_pickle=False)
            except FileNotFoundError:
                pass
            else:
                yield row, pixels
                continue
        if row >= read_end:
            read_start = row
            read_end = min(row + 512 * strips_per_read, int(window.height))
            batch = Window(
                window.col_off, window.row_off + row, window.width, read_end - row
            )
            decoded = src.read(1, window=batch, masked=True).filled(np.nan)
        pixels = decoded[row - read_start : row - read_start + height]
        if path:
            with TemporaryDirectory(
                dir=path.parent, prefix=".grazetrace-part-"
            ) as stage:
                pending = Path(stage) / "rows.npy"
                np.save(pending, pixels, allow_pickle=False)
                pending.replace(path)
        yield row, pixels


def write_window(destination, extent, pole, url, *, expected=None):
    product = url.rsplit("/", 1)[1]
    directory = destination.parent
    with rasterio.Env(
        GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="2"
    ):
        transform = from_origin(extent.left, extent.top, 60, 60)
        with NamedTemporaryFile(
            dir=directory, prefix=".grazetrace-part-", suffix=".tif", delete=False
        ) as tmp:
            temporary = Path(tmp.name)
        try:
            local = directory / product
            print(f"Preparing {destination.name} from {product}", flush=True)
            source = url
            if local.is_file():
                with rasterio.open(local) as parent:
                    if contains(parent.bounds, extent):
                        source = local
            revision = remote_revision(url) if source == url else None
            checkpoint = None
            options = {}
            if source == url:
                # Fetch the COG tile index up front and let GDAL group tile rows
                # into HTTP ranges instead of exhausting its 10 MiB read budget.
                options.update(
                    GDAL_INGESTED_BYTES_AT_OPEN="65536",
                    GDAL_MAX_RAW_BLOCK_CACHE_SIZE="67108864",
                )
            if revision:
                etag, modified, _ = revision
                condition = (
                    f"If-Match: {etag}"
                    if etag and not etag.startswith("W/")
                    else f"If-Unmodified-Since: {modified}"
                )
                options["GDAL_HTTP_HEADERS"] = condition
                key = sha256(repr((url, revision, tuple(extent))).encode()).hexdigest()
                checkpoint = directory / (".grazetrace-part-" + key)
            with rasterio.Env(**options), rasterio.open(source) as src:
                if not native_grid(src, pole):
                    raise ValueError(
                        f"{product} must use native 60 m cells with unscaled elevations."
                    )
                if not contains(src.bounds, extent):
                    raise ValueError(
                        "Selected window extends beyond the source raster."
                    )
                with rasterio.open(
                    temporary,
                    "w",
                    driver="GTiff",
                    count=1,
                    dtype="float32",
                    crs=src.crs,
                    transform=transform,
                    nodata=np.nan,
                    width=round((extent.right - extent.left) / 60),
                    height=round((extent.top - extent.bottom) / 60),
                    tiled=True,
                    blockxsize=512,
                    blockysize=512,
                    compress="deflate",
                    predictor=3,
                ) as out:
                    source_window = from_bounds(*extent, src.transform).round_offsets()
                    # Bound decoded float32 read-ahead to 64 MiB (one strip minimum).
                    strips = min(4, max(1, (64 << 20) // (out.width * 512 * 4)))
                    for row, pixels in raster_rows(
                        src,
                        source_window.round_lengths(),
                        checkpoint,
                        strips_per_read=strips if source == url else 1,
                    ):
                        out.write(
                            pixels, 1, window=Window(0, row, out.width, len(pixels))
                        )
                    out.update_tags(SOURCE=url)
                    if revision:
                        out.update_tags(ETAG=etag, LAST_MODIFIED=modified)
            if revision and remote_revision(url) != revision:
                raise ValueError(
                    f"{product} changed during download. Retry to use the new revision."
                )
            if expected is not None and digest(temporary) != expected:
                raise ValueError(
                    f"Recreated {destination.name} differs from the saved plan. "
                    f"Restore the archived file with SHA-256 {expected}."
                )
            temporary.replace(destination)
            if checkpoint:
                for path in directory.glob(checkpoint.name + ".*.npy"):
                    path.unlink(missing_ok=True)
        finally:
            temporary.unlink(missing_ok=True)
