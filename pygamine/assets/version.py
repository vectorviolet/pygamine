"""The game's version string, for the version label and anywhere else a game
shows it.

The one source is the `version` in the game's `pyproject.toml`. A source run
reads the file at the project root and adds `-dev` (so a build from a
checkout can't pass for a release). A packaged build reads the same file, but
bundled by the game's build: PyInstaller's `datas` puts it in the bundle root,
and the pygbag stage copies it next to `main.py`. Packaged builds show the
plain version. The web build is always a release build. See ADR 0007.
"""

from __future__ import annotations

import importlib.metadata
import tomllib
from pathlib import Path

from pygamine import web
from pygamine.assets.paths import is_packaged, resource_path

PROJECT_FILE = "pyproject.toml"
DEV_SUFFIX = "-dev"


def project_file() -> Path:
    """Where the game's `pyproject.toml` is: the bundle root when packaged, the
    project root from source, and the working directory on the web (pygbag runs
    the staged `main.py` from the folder that holds the staged file)."""
    if web.is_web():
        return Path(PROJECT_FILE)
    return resource_path(PROJECT_FILE)


def read_version(path: Path) -> str:
    """The `[project] version` of the `pyproject.toml` at `path`.

    Raises `RuntimeError` naming the file when it is missing, not valid TOML,
    or has no version: that is a build that forgot to bundle it, and it should
    fail loudly, not show a wrong number."""
    try:
        with path.open("rb") as file:
            data = tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise RuntimeError(
            f"Can't read the game version from {path}: {error}"
        ) from error
    project = data.get("project")
    version = project.get("version") if isinstance(project, dict) else None
    if not isinstance(version, str) or not version:
        raise RuntimeError(f"{path} has no [project] version")
    return version


def game_version(path: Path | None = None) -> str:
    """The text for the version label: `v1.1.0` in a packaged build (PyInstaller
    or the web) and `v1.1.0-dev` from source. `path` overrides the
    `pyproject.toml` to read (tests). Raises `RuntimeError` like `read_version`."""
    version = read_version(path if path is not None else project_file())
    packaged = is_packaged() or web.is_web()
    return f"v{version}" if packaged else f"v{version}{DEV_SUFFIX}"


def pygamine_version() -> str:
    """The engine's own version, e.g. `1.0.0` (for the debug panel).

    Read from pygamine's `pyproject.toml` when it sits next to the package (a
    checkout or a game's `src/pygamine` submodule; the file must be named
    "pygamine", so a game's own pyproject in a bundle is never mistaken for
    it), else from the installed distribution's metadata, else `"unknown"`
    (a packaged build that carries neither)."""
    pyproject = Path(__file__).resolve().parents[2] / PROJECT_FILE
    try:
        with pyproject.open("rb") as file:
            project = tomllib.load(file).get("project")
    except (OSError, tomllib.TOMLDecodeError):
        project = None
    if isinstance(project, dict) and project.get("name") == "pygamine":
        version = project.get("version")
        if isinstance(version, str) and version:
            return version
    try:
        return importlib.metadata.version("pygamine")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"
