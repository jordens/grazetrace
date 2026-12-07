"""Editable desktop projects. The browser refers only to registered save targets."""

import hashlib
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory


class ProjectChanged(ValueError):
    pass


def is_project(path):
    return path.name.lower().endswith((".project.json", "_project.json"))


def project_stem(event):
    slug = re.sub(r"[^\w-]+", "-", event["title"].split(" · ")[0].lower()).strip("-")[
        :60
    ]
    date = re.sub(r"[^0-9-]", "", event["epoch"][:10])
    return f"{date}_{slug or 'graze'}"


class DesktopProjects:
    def __init__(self, directory, sources):
        self.directory = directory.resolve()
        self.directories = {self.directory, *(p.resolve().parent for p in sources)}
        self.paths = {}

    def register(self, path):
        key = hashlib.sha256(os.fsencode(path)).hexdigest()
        self.paths[key] = path
        return key

    def source(self, path):
        path = path.absolute()
        target = path if is_project(path) else path.with_suffix(".project.json")
        return {"key": self.register(target), "version": None}

    def list(self):
        return {
            self.register(path): path
            for directory in sorted(self.directories)
            for path in sorted(p for p in directory.glob("*") if is_project(p))
            if not path.is_symlink() and path.is_file()
        }

    def open(self, key):
        path = self.paths[key]
        if path.is_symlink():
            raise ValueError("Choose a regular project file.")
        data = path.read_bytes()
        return json.loads(data), {
            "key": key,
            "version": hashlib.sha256(data).hexdigest(),
        }

    def save(self, event, binding):
        if (
            not isinstance(event, dict)
            or not isinstance(binding, dict)
            or not (
                all(isinstance(event.get(k), str) for k in ("title", "epoch"))
                and all(isinstance(event.get(k), dict) for k in ("reference", "star"))
            )
        ):
            raise ValueError("Expected a Mooncult event or station project.")
        data = (
            json.dumps(event, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        ).encode()
        version = binding.get("version")
        if binding.get("key"):
            path = self.paths[binding["key"]]
        else:
            # A new or uploaded event has no trusted source path on this computer.
            base = project_stem(event)
            path = self.directory / f"{base}.project.json"
            number = 1
            while os.path.lexists(path):
                number += 1
                path = self.directory / f"{base}-{number}.project.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent, prefix=".mooncult-save-") as directory:
            pending = Path(directory) / "project"
            pending.touch(mode=0o600)
            pending.write_bytes(data)
            if version is None:
                try:
                    # Windows rename is exclusive and also works on exFAT.
                    if os.name == "nt":
                        pending.rename(path)
                    else:
                        os.link(pending, path)
                except FileExistsError as error:
                    raise ProjectChanged(
                        f"{path.name} already exists. Open it from Saved projects to edit it."
                    ) from error
            else:
                if (
                    path.is_symlink()
                    or not path.is_file()
                    or hashlib.sha256(path.read_bytes()).hexdigest() != version
                ):
                    raise ProjectChanged(
                        f"{path.name} changed on disk. Reopen it before saving."
                    )
                pending.replace(path)
        self.directories.add(path.parent)
        return {
            "key": self.register(path),
            "version": hashlib.sha256(data).hexdigest(),
            "path": str(path),
        }
