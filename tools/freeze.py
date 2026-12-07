"""Build the desktop directory using the current platform's Python environment."""

from pathlib import Path

from PyInstaller.__main__ import run

root = Path(__file__).resolve().parents[1]
build = root / "build"
run(
    [
        "--noconfirm",
        "--onedir",
        "--name=Mooncult",
        f"--distpath={build / 'desktop'}",
        f"--specpath={build / 'freeze'}",
        f"--workpath={build / 'freeze'}",
        "--collect-data=mooncult",
        "--collect-all=rasterio",
        "--hidden-import=matplotlib.backends.backend_svg",
        "--recursive-copy-metadata=mooncult",
        f"--add-data={root / 'events/berlin.project.json'}:events",
        f"--add-data={root / 'docs/*_field-sheet.html'}:docs",
        f"--add-data={root / 'NOTICE.md'}:.",
        f"--add-data={root / 'LICENSE'}:.",
        str(root / "tools/desktop_app.py"),
    ]
)
