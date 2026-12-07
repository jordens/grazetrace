"""Generate a field sheet outside the checkout using the installed planner."""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen

from mooncult.fetch import FILES, default_data_directory
from mooncult.roads import local_bounds, station_bounds


def map_data(sheet):
    match = re.search(
        r'<script type="application/json" id="map-data">(.*?)</script>',
        sheet,
        re.DOTALL,
    )
    return json.loads(match[1])


def main(executable, output=None):
    base = "http://127.0.0.1:18766"
    executable = str(Path(executable).resolve())
    with TemporaryDirectory() as directory:
        subprocess.run(
            [executable, "--overture", "download", "--help"],
            cwd=directory,
            check=True,
            timeout=30,
            stdout=subprocess.DEVNULL,
        )
        cache = Path(directory) / "data"
        cache.mkdir()
        for url in FILES:
            name = url.rsplit("/", 1)[1]
            shutil.copyfile(default_data_directory() / name, cache / name)
        command = [
            executable,
            "--port",
            "18766",
            "--data",
            str(cache),
        ]
        app = subprocess.Popen(command, cwd=directory)
        try:
            for _ in range(60):
                if app.poll() is not None:
                    raise RuntimeError(
                        "The installed application exited during startup"
                    )
                try:
                    with urlopen(base + "/desktop-session", timeout=2) as response:
                        assert response.read() == b"mooncult-desktop"
                    break
                except OSError:
                    time.sleep(1)
            else:
                raise TimeoutError("The installed planner did not start")
            subprocess.run([*command, "--open"], cwd=directory, check=True, timeout=30)
            with urlopen(base) as response:
                home = response.read().decode()
                sample = re.search(r'href="([^"]+_field-sheet.html)"', home)[1]
                project_url = re.search(r'href="([^"]+)" download>Project JSON', home)[
                    1
                ]
            with urlopen(base + sample) as response:
                sheet = response.read().decode()
            display = map_data(sheet)
            with urlopen(base + project_url) as response:
                project = json.load(response)
            assert project["active_station"] == display["active"]
            for site, pin in zip(project["stations"], display["stations"], strict=True):
                assert all(
                    site[key] == pin[key]
                    for key in ("name", "latitude", "longitude", "height")
                )
            # Use geometry already distributed in the example as the offline map fixture.
            bounds = local_bounds(station_bounds(display["stations"]))
            prefix = "_".join(map(str, bounds))
            roads = cache / f"{prefix}-roads.geojson"
            roads.write_text(json.dumps(display["roads"]), encoding="utf-8")
            roads.with_suffix(".geojson.state").write_text(
                json.dumps({"bbox": display["road_extent"]})
            )
            for kind, layer in display["landmarks"].items():
                (cache / f"{prefix}-{kind}-landmarks.json").write_text(
                    json.dumps(layer), encoding="utf-8"
                )
            with urlopen(base + "/events/berlin.project.json") as response:
                event = json.load(response)
            event.update(
                terrain="ldem_16.lbl",
                stations=[
                    {
                        key: site[key]
                        for key in ("name", "latitude", "longitude", "height")
                    }
                    for site in display["stations"]
                ],
                active_station=display["active"],
            )
            request = Request(
                base + "/plan?field",
                data=json.dumps(event).encode(),
                headers={"Content-Type": "application/json", "Origin": base},
            )
            with urlopen(request, timeout=600) as response:
                assert "X-Mooncult-Offline-Roads" not in response.headers
                sheet = response.read().decode()
            generated = map_data(sheet)
            assert generated["active"] == display["active"]
            assert (
                len(generated["roads"]["features"])
                == len(display["roads"]["features"])
                > 0
            )
            assert generated["landmarks"] == display["landmarks"]
            if output:
                Path(output).write_text(sheet, encoding="utf-8")

            # Two sites beyond a single local extract must still get their timings.
            event["stations"][0]["longitude"] += 1
            request.data = json.dumps(event).encode()
            with urlopen(request, timeout=600) as response:
                assert response.headers["X-Mooncult-Offline-Roads"] == "unavailable"
                sheet = response.read().decode()
                assert f"Station {display['active']} field sheet" in sheet
                assert map_data(sheet)["road_error"]
            if os.name == "posix":
                app.send_signal(signal.SIGINT)
                assert app.wait(timeout=10) == 0
        finally:
            app.terminate()
            app.wait(timeout=30)


if __name__ == "__main__":
    main(*sys.argv[1:])
