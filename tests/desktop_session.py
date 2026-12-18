"""Exercise project dialogs and save recovery through the installed console workbench."""

import json
from concurrent.futures import Future, ThreadPoolExecutor
from html.parser import HTMLParser
from http.server import HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.request import Request, urlopen

from grazetrace.fetch import default_data_directory
from grazetrace.identity import generator
from grazetrace.workbench import main


class ProjectPage(HTMLParser):
    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "meta" and fields.get("name") == "desktop-project":
            self.binding = json.loads(fields["content"])


def test_session():
    ready = Future()
    serve = HTTPServer.serve_forever
    data = default_data_directory()

    def serve_planner(server):
        ready.set_result(server)
        serve(server)

    selections = {}
    with (
        TemporaryDirectory() as home,
        patch.object(Path, "home", return_value=Path(home)),
        patch.object(HTTPServer, "serve_forever", serve_planner),
        patch("webbrowser.open") as browser,
        patch(
            "tkinter.filedialog.askopenfilename",
            side_effect=lambda **kw: selections["open"],
        ) as open_dialog,
        patch(
            "tkinter.filedialog.asksaveasfilename",
            side_effect=lambda **kw: selections["save"],
        ),
        ThreadPoolExecutor(max_workers=1) as pool,
    ):
        result = pool.submit(main, ["--open", "--port", "0", "--data", str(data)])
        server = ready.result(timeout=30)
        try:
            url = f"http://127.0.0.1:{server.server_port}/"
            browser.assert_called_once_with(url)

            def post(route, data):
                request = Request(
                    url + route, data=data, headers={"Origin": url.rstrip("/")}
                )
                return urlopen(request, timeout=60)

            def open_selected():
                with post("plan?open", b"open=1") as response:
                    page = ProjectPage()
                    page.feed(response.read().decode())
                    return page.binding

            def save(binding, event, **options):
                payload = {"binding": binding, "event": event, **options}
                with post("save-project", json.dumps(payload).encode()) as response:
                    if response.status == 204:
                        return None
                    return Path(json.load(response)["path"])

            with urlopen(url + "events/berlin.project.json") as response:
                event = json.load(response)
            with TemporaryDirectory() as tmp:
                seed = Path(tmp) / "Sternwárte.json"
                seed.write_text(json.dumps(event), encoding="utf-8")
                selections["open"] = str(seed)
                assert save(open_selected(), event) == seed.with_suffix(".project.json")
                chosen = Path(tmp) / "Another array.project.json"
                selections["save"] = str(chosen)
                assert save({}, event) == chosen
                legacy = chosen.rename(Path(tmp) / "Another array_project.json")
                selections["open"] = str(legacy)
                binding = open_selected()
                assert open_dialog.call_args.kwargs["initialdir"] == legacy.parent
                first_edit = dict(event, station_count=2)
                assert save(binding, first_edit) == legacy
                selections["save"] = str(chosen)
                recovered = dict(event, station_count=3)
                assert save(binding, recovered, save_as=True) == chosen
                assert json.loads(legacy.read_bytes()) == dict(
                    first_edit, generator=generator()
                )
                assert json.loads(chosen.read_bytes()) == dict(
                    recovered, generator=generator()
                )
                selections["save"] = ""
                assert save({}, event) is None
        finally:
            server.shutdown()
        result.result()


if __name__ == "__main__":
    test_session()
