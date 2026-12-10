"""Carry the checkout's revision into source and wheel distributions."""

from pathlib import Path
from runpy import run_path

from setuptools import setup
from setuptools.command.build_py import build_py
from setuptools.command.sdist import sdist


def stamp(directory):
    revision = run_path("grazetrace/identity.py")["revision"]()
    path = Path(directory, "grazetrace", "_revision.txt")
    # An sdist release tree can hard-link its files to the checkout.
    path.unlink(missing_ok=True)
    path.write_text(revision + "\n", encoding="utf-8")


class BuildPy(build_py):
    def run(self):
        super().run()
        if not self.editable_mode:
            stamp(self.build_lib)


class SourceDist(sdist):
    def make_release_tree(self, base_dir, files):
        super().make_release_tree(base_dir, files)
        stamp(base_dir)


setup(cmdclass={"build_py": BuildPy, "sdist": SourceDist})
