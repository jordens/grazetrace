"""Build the desktop directory using the current platform's Python environment."""

from pathlib import Path

from PyInstaller.__main__ import run

from grazetrace.identity import revision

root = Path(__file__).resolve().parents[1]
build = root / "build"
stamp = build / "freeze" / "_revision.txt"
stamp.parent.mkdir(parents=True, exist_ok=True)
stamp.write_text(revision() + "\n", encoding="utf-8")
run(
    [
        "--noconfirm",
        "--onedir",
        "--name=Grazetrace",
        f"--distpath={build / 'desktop'}",
        f"--specpath={build / 'freeze'}",
        f"--workpath={build / 'freeze'}",
        "--collect-data=grazetrace",
        f"--add-data={stamp}:grazetrace",
        "--collect-all=rasterio",
        "--hidden-import=matplotlib.backends.backend_svg",
        "--recursive-copy-metadata=grazetrace",
        f"--add-data={root / 'events/berlin.project.json'}:events",
        f"--add-data={root / 'NOTICE.md'}:.",
        f"--add-data={root / 'LICENSE'}:.",
        str(root / "tools/desktop_app.py"),
    ]
)
