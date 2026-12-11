"""Identity of the software that produced an artifact, independent of its input data."""

import subprocess
import tomllib
from functools import cache
from importlib.metadata import PackageNotFoundError, distribution, version
from pathlib import Path

SOURCE = "https://github.com/jordens/grazetrace"
COPYRIGHT = "© 2026 grazetrace contributors"


@cache
def revision():
    package = Path(__file__).resolve().parent
    stamp = package / "_revision.txt"
    if stamp.is_file():
        for line in stamp.read_text(encoding="utf-8").splitlines():
            if line and not line.startswith("$Format:"):
                return line
    if (package.parent / ".git").exists():
        try:
            return subprocess.check_output(
                ["git", "describe", "--tags", "--always", "--dirty"],
                cwd=package.parent,
                stderr=subprocess.DEVNULL,
                text=True,
            ).strip()
        except (OSError, subprocess.CalledProcessError):
            pass
    return "revision unavailable"


def format_build(release, git_revision):
    label = f"Grazetrace {release}"
    return f"{label} ({git_revision})" if git_revision else label


def prediction_build(provenance):
    """Display the issuing build, including projects carrying only a generator credit."""
    software = provenance.get("software", {})
    if release := software.get("grazetrace"):
        return format_build(release, software.get("grazetrace_revision"))
    return (provenance.get("generator") or "").partition(" · ")[0]


@cache
def build_label():
    try:
        release = version("grazetrace")
    except PackageNotFoundError:
        with (
            Path(__file__)
            .resolve()
            .parents[1]
            .joinpath("pyproject.toml")
            .open("rb") as source
        ):
            release = tomllib.load(source)["project"]["version"]
    return format_build(release, revision())


def generator():
    return f"{build_label()} · {COPYRIGHT} · {SOURCE}"


@cache
def software_license():
    local = Path(__file__).resolve().parents[1] / "LICENSE"
    if local.is_file() and (local.parent / "NOTICE.md").is_file():
        return local.read_text(encoding="utf-8")
    return distribution("grazetrace").read_text("licenses/LICENSE")
