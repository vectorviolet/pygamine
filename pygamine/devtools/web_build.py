"""The browser (pygbag) build every game shares.

A game's `scripts/build_web.py` is a few lines: a `WebBuildConfig` and a call to `main`.

    from pathlib import Path

    from pygamine.devtools.web_build import LogoImage, WebBuildConfig, main

    ROOT = Path(__file__).resolve().parent.parent
    CONFIG = WebBuildConfig(
        name="highrise",
        display_name="Highrise",
        logo=LogoImage(Path("docs/design/cover.png"), alt="Highrise"),
        copied_dirs=("config", "assets"),
        icon=Path("assets/images/icon/icon_64.png"),
    )

    if __name__ == "__main__":
        raise SystemExit(main(CONFIG, ROOT))

    uv run python scripts/build_web.py              # stage, build, write build/web/
    uv run python scripts/build_web.py --stage-only # offline after uv sync; skips pygbag
    uv run python scripts/build_web.py --check-limits  # check build/web against itch.io

The stage (`build/web-stage/<name>/`) holds only what the browser needs: the game's
`web/main.py` as `main.py`, `pyproject.toml` (the version label reads the game's version
from it), the game's `src/` modules, pygamine's package (without the splash clip, which
the web build never shows), the configured folders and files, and the pure-Python
packages the browser has no compiled copy of (PyYAML always, with its license text next
to pygamine's other bundled licenses). No tests, no .git, no saves.

pygbag is pinned (`PYGBAG_VERSION`) and run through `uvx`; it downloads the browser
runtime, so running it needs internet. The loading and "click to play" page is the shared
template next to this module (`web_template.tmpl`), filled from the config, instead of
pygbag's stock one. Staging, rendering the page and running pygbag are separate steps
(`stage`, `render_template`, `run_pygbag`), so tests and `--stage-only` skip pygbag.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import math
import re
import shutil
import struct
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from html import escape
from pathlib import Path

# The one pygbag pin of every game. The CDN URLs in the template are filled from it.
PYGBAG_VERSION = "0.9.3"
# pygbag ships its own browser Python; this only picks the host interpreter that runs
# the pygbag tool itself, and PYBUILD in the page (the browser's Python version).
PYGBAG_HOST_PYTHON = "3.12"
BUILD_TIMEOUT_SECONDS = 300

# itch.io's HTML5 limits for a zip upload. Source:
# https://itch.io/docs/creators/html5 ("ZIP file requirements"). Update the numbers if
# that page changes.
ITCH_MAX_FILES = 1000
ITCH_MAX_NAME_LENGTH = 240
ITCH_MAX_FILE_BYTES = 200 * 1024 * 1024
ITCH_MAX_TOTAL_BYTES = 500 * 1024 * 1024

# Imported packages every web stage vendors (the browser has no compiled PyYAML, and the
# engine reads its own strings from YAML).
ALWAYS_VENDORED = ("yaml",)
# Paths relative to pygamine's package that the web build never reads.
EXCLUDED_PYGAMINE = (
    "branding/vectorviolet/splash",  # video frames of the splash screen
    "branding/vectorviolet/splash.ogg",
)

ENTRY_POINT_REL = Path("web") / "main.py"
# The one source of the game's version: pygamine's version label reads it next to main.py.
VERSION_SOURCE_REL = Path("pyproject.toml")
TEMPLATE_PATH = Path(__file__).resolve().parent / "web_template.tmpl"
# Never copied from anywhere.
_IGNORED = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo")

_NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")
_HEX_COLOR = re.compile(r"#[0-9a-fA-F]{6}")
# Characters that would break the template's Python strings and HTML.
_UNSAFE_TEXT = re.compile(r"[\"\\{}<>&\n]")
_PLACEHOLDER = re.compile(r"@@[A-Z_]+@@")


@dataclass(frozen=True)
class LoaderLook:
    """The colors of the loading page. The defaults are Logic Games' and Highrise's.
    Every text/background pair should keep at least 7:1 contrast (WCAG); a game's own
    tests check the pairs it uses."""

    page: str = "#000000"  # background of the page (the game's letterbox)
    plate: str = "#10161e"  # behind the progress bar and the click prompt
    text: str = "#ffffff"
    prompt: str = "#fbbc20"  # the "CLICK TO PLAY" text and border
    prompt_outline: str = "#1e1b16"  # outline around the prompt's letters
    bar: str = "#a8e063"  # the progress bar

    def __post_init__(self) -> None:
        for field_name in ("page", "plate", "text", "prompt", "prompt_outline", "bar"):
            value = getattr(self, field_name)
            if not _HEX_COLOR.fullmatch(value):
                raise ValueError(f"{field_name} must be a #rrggbb color, got {value!r}")


@dataclass(frozen=True)
class LogoImage:
    """A PNG shown above the progress bar. `source` is relative to the game's repo root;
    the build copies it next to index.html as logo.png. `width` is a CSS length."""

    source: Path
    alt: str
    width: str = "min(60vw, 440px)"


@dataclass(frozen=True)
class TitleText:
    """The game's title as text above the progress bar (no image). `font` is a CSS
    `font` shorthand; `letter_spacing` and `text_shadow` are CSS values, or empty to
    leave them out. The CSS values are the game's own code, not user input."""

    text: str
    font: str = "bold min(10vw, 72px) Arial, sans-serif"
    color: str = "#ffffff"
    letter_spacing: str = ""
    text_shadow: str = ""

    def __post_init__(self) -> None:
        if not _HEX_COLOR.fullmatch(self.color):
            raise ValueError(f"color must be a #rrggbb color, got {self.color!r}")


@dataclass(frozen=True)
class WebBuildConfig:
    """What differs between games' web builds."""

    # The bundle name: the stage folder, `<name>.apk`, `/data/data/<name>`. Lowercase
    # letters, digits, "-" and "_".
    name: str
    # The name shown in the page title and the loader's error message.
    display_name: str
    # The title above the progress bar: an image or text.
    logo: LogoImage | TitleText
    # The browser tab's favicon, relative to the repo root (given to pygbag by path).
    icon: Path
    # The game's pixel size, for the page's canvas and pygbag's framebuffer hints.
    screen: tuple[int, int] = (1280, 720)
    look: LoaderLook = field(default_factory=LoaderLook)
    # Folders and files copied whole into the stage, relative to the repo root.
    copied_dirs: tuple[str, ...] = ("assets",)
    copied_files: tuple[str, ...] = ()
    # Paths inside `assets/` the browser never reads (the Tiled project, the window icon).
    excluded_assets: tuple[str, ...] = ()
    # More pure-Python packages to vendor, as import names, besides PyYAML. Each must
    # be installed in the game's environment as a package folder with a license file.
    extra_packages: tuple[str, ...] = ()
    # Also merge pygamine's license texts into the stage's top-level `licenses/` folder,
    # next to the game's own (a game that ships attribution there, as its desktop bundle does).
    root_licenses: bool = False

    def __post_init__(self) -> None:
        if not _NAME.fullmatch(self.name):
            raise ValueError(f"name must match {_NAME.pattern}, got {self.name!r}")
        if _UNSAFE_TEXT.search(self.display_name) or not self.display_name:
            raise ValueError(
                f"display_name is empty or has unsafe characters: {self.display_name!r}"
            )
        if len(self.screen) != 2 or min(self.screen) <= 0:
            raise ValueError(f"screen must be (width, height), got {self.screen!r}")


@dataclass(frozen=True)
class Paths:
    """Where one build reads and writes, all under the game's repo `root`."""

    root: Path

    @property
    def build(self) -> Path:
        return self.root / "build"

    @property
    def out(self) -> Path:
        return self.build / "web"

    @property
    def rendered_template(self) -> Path:
        return self.build / "web-template" / "template.tmpl"

    def stage(self, config: WebBuildConfig) -> Path:
        # Not build/<name>: PyInstaller's work path is there. The folder's own name is
        # the app name pygbag gives the bundle (<name>.apk).
        return self.build / "web-stage" / config.name


# --- Inputs ---------------------------------------------------------------------------


def _required_files(config: WebBuildConfig) -> list[tuple[Path, str]]:
    files = [
        (ENTRY_POINT_REL, "web entry point"),
        (VERSION_SOURCE_REL, "version source for the version label"),
        (config.icon, "web page icon"),
    ]
    if isinstance(config.logo, LogoImage):
        files.append((config.logo.source, "logo for the web page"))
    files.extend(
        (Path(name), f"configured file {name}") for name in config.copied_files
    )
    return files


def check_inputs(config: WebBuildConfig, root: Path) -> Path:
    """Fail before the slow pygbag run (and in CI's --stage-only) on a missing input.
    Returns pygamine's package folder."""
    if not TEMPLATE_PATH.is_file():
        raise SystemExit(f"Missing web page template: {TEMPLATE_PATH}")
    for rel, what in _required_files(config):
        if not (root / rel).is_file():
            raise SystemExit(f"Missing {what}: {root / rel}")
    for name in config.copied_dirs:
        if not (root / name).is_dir():
            raise SystemExit(f"Missing configured folder {name}: {root / name}")
    pygamine = root / "src" / "pygamine" / "pygamine"
    if not pygamine.is_dir():
        raise SystemExit(
            f"Missing {pygamine}: run `git submodule update --init` first."
        )
    return pygamine


@dataclass(frozen=True)
class VendoredPackage:
    """An installed pure-Python package to copy into the stage, with its license."""

    folder: Path
    license_file: Path
    license_name: str  # file name inside pygamine's licenses folder


def find_package(import_name: str) -> VendoredPackage:
    """The installed package's folder and its license file. SystemExit if the package or
    its license is missing (the game's environment has them through `uv sync`)."""
    spec = importlib.util.find_spec(import_name)
    if spec is None or not spec.submodule_search_locations or spec.origin is None:
        raise SystemExit(
            f"{import_name} is not installed as a package: run `uv sync` first."
        )
    dists = importlib.metadata.packages_distributions().get(import_name, [])
    if not dists:
        raise SystemExit(f"{import_name} has no installed distribution metadata.")
    dist = importlib.metadata.distribution(dists[0])
    licenses = [f for f in dist.files or [] if f.name.upper().startswith("LICENSE")]
    if not licenses:
        raise SystemExit(f"{dists[0]}'s license file is missing from its dist-info.")
    return VendoredPackage(
        folder=Path(spec.origin).parent,
        license_file=Path(str(licenses[0].locate())),
        license_name=f"{dists[0].lower()}.txt",
    )


# --- Stage ----------------------------------------------------------------------------


def _ignore(
    root: Path, excluded: tuple[str, ...]
) -> Callable[[str, list[str]], set[str]]:
    """A shutil.copytree `ignore` that also drops the `excluded` paths of `root`."""
    skip = {Path(rel).as_posix() for rel in excluded}

    def ignore(directory: str, names: list[str]) -> set[str]:
        dropped = set(_IGNORED(directory, names))
        here = Path(directory).relative_to(root)
        dropped.update(n for n in names if (here / n).as_posix() in skip)
        return dropped

    return ignore


def _copy_src(root: Path, pygamine: Path, src: Path) -> None:
    src.mkdir()
    for item in sorted((root / "src").iterdir()):
        # src/pygamine is the engine's repo: only its package goes in.
        if item.name in ("pygamine", "__pycache__") or item.suffix == ".pyc":
            continue
        if item.is_dir():
            shutil.copytree(item, src / item.name, ignore=_IGNORED)
        else:
            shutil.copy2(item, src / item.name)
    shutil.copytree(
        pygamine,
        src / "pygamine" / "pygamine",
        ignore=_ignore(pygamine, EXCLUDED_PYGAMINE),
    )


def _copy_configured(config: WebBuildConfig, root: Path, dest: Path) -> None:
    for name in config.copied_dirs:
        excluded = config.excluded_assets if name == "assets" else ()
        shutil.copytree(root / name, dest / name, ignore=_ignore(root / name, excluded))
    for name in config.copied_files:
        shutil.copy2(root / name, dest / name)


def vendor_package(dest_src: Path, import_name: str, package: VendoredPackage) -> None:
    """Copy a pure-Python `package` into `dest_src/<import_name>`, and its license text
    next to the other bundled-software licenses (pygamine's `licenses/`)."""
    shutil.copytree(
        package.folder,
        dest_src / import_name,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.so", "*.pyd"),
    )
    licenses = dest_src / "pygamine" / "pygamine" / "licenses"
    licenses.mkdir(exist_ok=True)
    shutil.copy2(package.license_file, licenses / package.license_name)


def stage(config: WebBuildConfig, root: Path, dest: Path | None = None) -> Path:
    """Build a clean stage folder (default `build/web-stage/<name>` under `root`) and
    return it. An old one is removed. Every input is checked first, so a failure leaves
    the old stage intact."""
    dest = dest if dest is not None else Paths(root).stage(config)
    pygamine = check_inputs(config, root)
    packages = {n: find_package(n) for n in (*ALWAYS_VENDORED, *config.extra_packages)}
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    shutil.copy2(root / ENTRY_POINT_REL, dest / "main.py")
    shutil.copy2(root / VERSION_SOURCE_REL, dest / VERSION_SOURCE_REL.name)
    _copy_src(root, pygamine, dest / "src")
    _copy_configured(config, root, dest)
    if config.root_licenses:
        shutil.copytree(
            pygamine / "licenses",
            dest / "licenses",
            dirs_exist_ok=True,
            ignore=_IGNORED,
        )
    for import_name, package in packages.items():
        vendor_package(dest / "src", import_name, package)
    return dest


# --- The loading page -----------------------------------------------------------------


def _png_size(path: Path) -> tuple[int, int]:
    header = path.read_bytes()[:24]
    if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise SystemExit(f"The web page logo must be a PNG file: {path}")
    width, height = struct.unpack(">II", header[16:24])
    return width, height


def _logo_parts(config: WebBuildConfig, root: Path) -> tuple[str, str]:
    """The logo's (CSS, HTML) for the template."""
    logo = config.logo
    if isinstance(logo, LogoImage):
        width, height = _png_size(root / logo.source)
        css = f"""        #logo {{
            display: block;
            width: {logo.width};
            height: auto;
            max-height: 50vh;
            object-fit: contain;
            margin: 6vh auto 4vh auto;
        }}"""
        html = (
            f'<img id="logo" src="logo.png" alt="{escape(logo.alt)}" '
            f'width="{width}" height="{height}">'
        )
        return css, html
    lines = [
        "display: block;",
        "margin: 14vh auto 6vh auto;",
        "text-align: center;",
        f"font: {logo.font};",
        f"color: {logo.color};",
    ]
    if logo.letter_spacing:
        lines.insert(4, f"letter-spacing: {logo.letter_spacing};")
    if logo.text_shadow:
        lines.append(f"text-shadow: {logo.text_shadow};")
    body = "\n".join(f"            {line}" for line in lines)
    css = (
        "        /* The game's title on the loading page (hidden once the game starts). */\n"
        f"        #logo {{\n{body}\n        }}"
    )
    return css, f'<h1 id="logo">{escape(logo.text)}</h1>'


def template_values(config: WebBuildConfig, root: Path) -> dict[str, str]:
    """The text each `@@NAME@@` placeholder of the template becomes."""
    width, height = config.screen
    look = config.look
    logo_css, logo_html = _logo_parts(config, root)
    return {
        "PYGBAG_VERSION": PYGBAG_VERSION,
        "PYTHON": PYGBAG_HOST_PYTHON,
        "NAME": config.name,
        "DISPLAY_NAME": config.display_name,
        "WIDTH": str(width),
        "HEIGHT": str(height),
        "ASPECT": f"{math.floor(width / height * 100) / 100:.2f}",
        "PAGE": look.page,
        "PLATE": look.plate,
        "TEXT": look.text,
        "PROMPT": look.prompt,
        "PROMPT_OUTLINE": look.prompt_outline,
        "BAR": look.bar,
        "LOGO_CSS": logo_css,
        "LOGO_HTML": logo_html,
    }


def render_template(config: WebBuildConfig, root: Path) -> Path:
    """Fill the shared template from the config; return the written file's path."""
    text = TEMPLATE_PATH.read_text(encoding="utf-8")
    values = template_values(config, root)
    filled = _PLACEHOLDER.sub(lambda match: values[match.group(0).strip("@")], text)
    target = Paths(root).rendered_template
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(filled, encoding="utf-8", newline="\n")
    return target


# --- pygbag ---------------------------------------------------------------------------


def run_pygbag(stage_dir: Path, template: Path, icon: Path) -> None:
    """Run pygbag on the stage, once more if the first try fails (flaky network)."""
    uvx = shutil.which("uvx")
    if uvx is None:
        raise SystemExit("uvx is needed to run the pinned pygbag; install uv first.")
    command = [
        uvx,
        "--python",
        PYGBAG_HOST_PYTHON,
        f"pygbag=={PYGBAG_VERSION}",
        "--can_close",
        "1",
        "--icon",
        str(icon),
        "--template",
        str(template),
        "--build",
        str(stage_dir),
    ]
    for attempt in (1, 2):
        try:
            succeeded = (
                subprocess.run(command, timeout=BUILD_TIMEOUT_SECONDS).returncode == 0
            )
        except subprocess.TimeoutExpired:
            succeeded = False
            print("pygbag timed out.", file=sys.stderr)
        if succeeded and (stage_dir / "build" / "web" / "index.html").is_file():
            return
        if attempt == 1:
            print(
                "pygbag failed; retrying once (it needs internet)...", file=sys.stderr
            )
    raise SystemExit(
        "pygbag failed twice. It downloads the browser runtime, so check the "
        "internet connection and run the script again."
    )


# --- itch.io limits -------------------------------------------------------------------


def check_itch_limits(
    folder: Path,
    *,
    max_files: int = ITCH_MAX_FILES,
    max_name: int = ITCH_MAX_NAME_LENGTH,
    max_file_bytes: int = ITCH_MAX_FILE_BYTES,
    max_total_bytes: int = ITCH_MAX_TOTAL_BYTES,
) -> list[str]:
    """The ways the built web folder breaks itch.io's HTML5 zip limits (empty if none)."""
    files = [p for p in folder.rglob("*") if p.is_file()]
    sizes = {p: p.stat().st_size for p in files}
    problems = []
    if len(files) > max_files:
        problems.append(f"{len(files)} files; itch.io allows at most {max_files}.")
    total = sum(sizes.values())
    if total > max_total_bytes:
        problems.append(
            f"{total} bytes extracted; itch.io allows at most {max_total_bytes}."
        )
    for path in files:
        name = path.relative_to(folder).as_posix()
        if len(name) > max_name:
            problems.append(
                f"file name is {len(name)} characters (limit {max_name}): {name}"
            )
        if sizes[path] > max_file_bytes:
            problems.append(
                f"{name} is {sizes[path]} bytes; itch.io allows at most {max_file_bytes} per file."
            )
    return problems


def require_itch_limits(folder: Path) -> None:
    """SystemExit listing every itch.io limit the built web folder breaks."""
    problems = check_itch_limits(folder)
    if problems:
        raise SystemExit(
            "The web bundle breaks itch.io's HTML5 limits:\n  " + "\n  ".join(problems)
        )


# --- Build ----------------------------------------------------------------------------

PygbagRunner = Callable[[Path, Path, Path], None]


def build(
    config: WebBuildConfig, root: Path, pygbag: PygbagRunner = run_pygbag
) -> Path:
    """Stage, run pygbag (`pygbag(stage_dir, template, icon)`; tests pass a fake), copy
    the result to build/web/ and check it against itch.io's limits. Returns that folder."""
    paths = Paths(root)
    stage_dir = stage(config, root)
    template = render_template(config, root)
    pygbag(stage_dir, template, root / config.icon)
    if paths.out.exists():
        shutil.rmtree(paths.out)
    shutil.copytree(stage_dir / "build" / "web", paths.out)
    if isinstance(config.logo, LogoImage):
        shutil.copy2(root / config.logo.source, paths.out / "logo.png")
    # The page links favicon.png; pygbag makes one from --icon, but be sure.
    if not (paths.out / "favicon.png").exists():
        shutil.copy2(root / config.icon, paths.out / "favicon.png")
    require_itch_limits(paths.out)
    return paths.out


def main(config: WebBuildConfig, root: Path, argv: list[str] | None = None) -> int:
    """The command line of a game's `scripts/build_web.py`."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument(
        "--stage-only",
        action="store_true",
        help="only stage, skipping pygbag; offline after the project environment is synced with uv sync",
    )
    parser.add_argument(
        "--check-limits",
        action="store_true",
        help="only check an existing build/web against itch.io's HTML5 limits",
    )
    args = parser.parse_args(argv)
    if args.check_limits:
        require_itch_limits(Paths(root).out)
        print("Web bundle is within itch.io's HTML5 limits.")
        return 0
    if args.stage_only:
        print(f"Staged: {stage(config, root)}")
        return 0
    print(
        f"Web build ready: {build(config, root)} (open index.html through a web server)"
    )
    return 0
