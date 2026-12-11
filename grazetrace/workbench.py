"""Launch the desktop planner on a serial loopback HTTP server."""

import argparse
import errno
import socket
import sys
import sysconfig
import webbrowser
from pathlib import Path
from urllib.request import urlopen
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from .fetch import default_data_directory
from .identity import build_label
from .projects import DesktopProjects
from .session import PlanningSession
from .web import EXAMPLE_PROJECT, create_app


class DesktopServer(WSGIServer):
    # Winsock's SO_REUSEADDR permits two listeners to bind the same address.
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")
    allow_reuse_port = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class DesktopRequestHandler(WSGIRequestHandler):
    # A browser may preconnect before sending a request. Release the only worker.
    timeout = 2


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["reduce"]:
        from .reduction import main as reduce

        return reduce(argv[1:])
    if argv[:1] == ["search"]:
        from .survey import main as search

        return search(argv[1:])
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="See also grazetrace search --help and grazetrace reduce --help.",
    )
    parser.add_argument("--version", action="version", version=build_label())
    parser.add_argument(
        "campaigns",
        type=Path,
        nargs="*",
        help="event, project or prediction JSON files",
    )
    parser.add_argument(
        "--data", type=Path, help="directory for cached campaign inputs"
    )
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--open", action="store_true", help="open the planner in your browser"
    )
    storage = parser.add_mutually_exclusive_group()
    storage.add_argument(
        "--project-dir", type=Path, help="directory for desktop projects"
    )
    storage.add_argument(
        "--download-only",
        action="store_true",
        help="save projects through browser downloads",
    )
    args = parser.parse_args(argv)

    dialogs = None
    if args.open and not args.download_only:
        try:
            from tkinter import filedialog as dialogs
        except ImportError:
            pass  # The browser also offers a file picker.
    desktop = None
    if not args.download_only:
        directory = args.project_dir or (Path.home() if dialogs else Path.cwd())
        history = Path.home() / ".grazetrace" / "recent.json"
        previous = Path.home() / ".mooncult" / "recent.json"
        if previous.is_file() and not history.exists():
            history = previous
        desktop = DesktopProjects(directory, args.campaigns, history=history)
    root = Path(__file__).resolve().parents[1]
    if not (root / EXAMPLE_PROJECT).is_file():
        root = Path(sysconfig.get_path("data")) / "share/grazetrace"

    with PlanningSession(args.data or default_data_directory()) as session:
        app = create_app(session, args.campaigns, desktop, dialogs, root)
        try:
            server = make_server(
                "127.0.0.1",
                args.port,
                app,
                server_class=DesktopServer,
                handler_class=DesktopRequestHandler,
            )
        except OSError as error:
            # An exclusive Winsock listener can reject a second bind with WSAEACCES.
            if error.errno != errno.EADDRINUSE and getattr(
                error, "winerror", None
            ) not in (10013, 10048):
                raise
            url = f"http://127.0.0.1:{args.port}/"
            if args.open:
                try:
                    with urlopen(url + "desktop-session", timeout=4) as response:
                        if response.read(64) == b"grazetrace-desktop":
                            print(f"Open {url}", flush=True)
                            webbrowser.open(url)
                            return
                except OSError:
                    pass
            if getattr(error, "winerror", None) == 10013:
                raise
            parser.exit(
                1,
                f"{url} is in use. Check the running planner or choose another --port.\n",
            )

        with server:
            url = f"http://127.0.0.1:{server.server_port}/"
            print(
                f"{build_label()}\nOpen {url}\nCampaign data: {session.data_directory.resolve()}\nPress Ctrl+C to quit.",
                flush=True,
            )
            if args.open:
                webbrowser.open(url)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
