"""Generate a field sheet outside the checkout using the installed planner."""

import json
import os
import re
import signal
import subprocess
import sys
import time
from html import unescape
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen

from grazetrace.fetch import default_data_directory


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
        label = subprocess.check_output(
            [executable, "--version"], cwd=directory, text=True, timeout=30
        ).strip()
        checkout = Path(__file__).resolve().parents[1]
        if (checkout / ".git").exists():
            described = subprocess.check_output(
                ["git", "describe", "--tags", "--always", "--dirty"],
                cwd=checkout,
                text=True,
            ).strip()
            assert label.endswith(f"({described})"), label
        worker = (
            [executable, "--overture"]
            if Path(executable).suffix.lower() == ".exe"
            else [sys.executable, "-m", "overturemaps"]
        )
        help_text = subprocess.check_output(
            [*worker, "download", "--help"],
            cwd=directory,
            timeout=30,
            text=True,
        )
        assert "--bbox" in help_text
        command = [
            executable,
            "--port",
            "18766",
            "--data",
            str(default_data_directory().resolve()),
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
                        assert response.read() == b"grazetrace-desktop"
                    break
                except OSError:
                    time.sleep(1)
            else:
                raise TimeoutError("The installed planner did not start")
            subprocess.run([*command, "--open"], cwd=directory, check=True, timeout=30)
            with urlopen(base) as response:
                home = response.read().decode()
                assert f'<meta name="generator" content="{label} ·' in unescape(home)
                project_url = re.search(r'href="([^"]+)" download>Project JSON', home)[
                    1
                ]
            with urlopen(base + project_url) as response:
                project = json.load(response)
            with urlopen(base + "/events/berlin.project.json") as response:
                event = json.load(response)
            event.update(
                terrain="ldem_16.lbl",
                stations=project["stations"],
                elevation_sources=project.get("elevation_sources", {}),
                active_station=project["active_station"],
            )
            request = Request(
                base + "/plan?field",
                data=json.dumps(event).encode(),
                headers={"Content-Type": "application/json", "Origin": base},
            )
            with urlopen(request, timeout=600) as response:
                sheet = response.read().decode()
                roads_unavailable = "X-Grazetrace-Offline-Roads" in response.headers
            generated = map_data(sheet)
            assert f'<meta name="generator" content="{label} ·' in unescape(sheet)
            assert generated["event"]["prediction"]["provenance"][
                "generator"
            ].startswith(label + " ·")
            assert generated["active"] == project["active_station"]
            for site, pin in zip(event["stations"], generated["stations"], strict=True):
                assert all(
                    site[k] == pin[k]
                    for k in ("name", "latitude", "longitude", "height")
                )
            if roads_unavailable:
                assert generated["road_error"]
            else:
                assert generated["roads"]["features"]
            if output:
                Path(output).write_text(sheet, encoding="utf-8")

            # Two sites beyond a single local extract must still get their timings.
            event["stations"][0]["longitude"] += 1
            request.data = json.dumps(event).encode()
            with urlopen(request, timeout=600) as response:
                assert response.headers["X-Grazetrace-Offline-Roads"] == "unavailable"
                sheet = response.read().decode()
                assert f"Station {project['active_station']} field sheet" in sheet
                assert map_data(sheet)["road_error"]
            if os.name == "posix":
                app.send_signal(signal.SIGINT)
                assert app.wait(timeout=10) == 0
        finally:
            app.terminate()
            app.wait(timeout=30)


if __name__ == "__main__":
    main(*sys.argv[1:])
