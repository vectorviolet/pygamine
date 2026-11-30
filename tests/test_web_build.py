"""pygamine.devtools.web_build: what the web stage holds and the page it fills in.
pygbag itself is never run here (it needs internet); `build` takes a fake runner."""

from __future__ import annotations

import re
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from pygamine.devtools import web_build
from pygamine.devtools.web_build import (
    LoaderLook,
    LogoImage,
    TitleText,
    WebBuildConfig,
)


def _png(width: int, height: int) -> bytes:
    """The start of a PNG: signature and IHDR, which is all the build reads."""
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", width, height)


def _write(path: Path, data: str | bytes = "x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        path.write_text(data, encoding="utf-8")
    else:
        path.write_bytes(data)


@pytest.fixture
def game(tmp_path: Path) -> Path:
    """A tiny game repo: the files the web build reads, and some it must leave out."""
    root = tmp_path / "tiny"
    _write(root / "web" / "main.py", "print('web')")
    _write(root / "pyproject.toml", '[project]\nversion = "1.2.3"\n')
    _write(root / "src" / "app" / "game.py", "class Game: ...")
    _write(root / "src" / "app" / "__pycache__" / "game.cpython-312.pyc", b"\0")
    _write(root / "src" / "settings.py", "A = 1")
    pyg = root / "src" / "pygamine" / "pygamine"
    _write(pyg / "__init__.py", "")
    _write(pyg / "devtools" / "web_build.py", "tool")
    _write(pyg / "devtools" / "store_testing.py", "import pytest")
    _write(pyg / "licenses" / "zlib.txt", "zlib license")
    _write(pyg / "branding" / "vectorviolet" / "logo.png", b"logo")
    _write(pyg / "branding" / "vectorviolet" / "splash" / "0001.png", b"frame")
    _write(pyg / "branding" / "vectorviolet" / "splash.ogg", b"ogg")
    _write(root / "src" / "pygamine" / "tests" / "test_x.py", "nope")
    _write(root / "assets" / "images" / "hero.png", b"hero")
    _write(root / "assets" / "images" / "icon" / "icon_64.png", b"icon")
    _write(root / "assets" / "maps" / "editor.tiled-project", "{}")
    _write(root / "docs" / "cover.png", _png(1402, 1122))
    _write(root / "CREDITS.md", "credits")
    _write(root / "licenses" / "pack.txt", "pack license")
    return root


@pytest.fixture
def config() -> WebBuildConfig:
    return WebBuildConfig(
        name="tiny",
        display_name="Tiny Game",
        logo=LogoImage(Path("docs/cover.png"), alt="Tiny"),
        icon=Path("assets/images/icon/icon_64.png"),
        excluded_assets=("images/icon", "maps/editor.tiled-project"),
    )


def _files(folder: Path) -> set[str]:
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}


def test_stage_has_the_entry_point_as_main_py_and_the_version_source(game, config):
    stage = web_build.stage(config, game)
    assert stage == game / "build" / "web-stage" / "tiny"
    assert (stage / "main.py").read_text() == "print('web')"
    assert (stage / "pyproject.toml").read_bytes() == (
        game / "pyproject.toml"
    ).read_bytes()


def test_stage_has_the_game_the_engine_and_the_assets(game, config):
    files = _files(web_build.stage(config, game))
    assert {
        "src/app/game.py",
        "src/settings.py",
        "src/pygamine/pygamine/__init__.py",
        "src/pygamine/pygamine/branding/vectorviolet/logo.png",
        "src/pygamine/pygamine/licenses/zlib.txt",
        "assets/images/hero.png",
    } <= files


def test_stage_leaves_out_everything_the_browser_never_uses(game, config):
    files = _files(web_build.stage(config, game))
    assert not any("__pycache__" in f or f.endswith(".pyc") for f in files)
    assert not any("/tests/" in f for f in files)
    assert not any("splash" in f for f in files)
    assert not any("pygamine/devtools" in f for f in files)
    assert "assets/images/icon/icon_64.png" not in files
    assert "assets/maps/editor.tiled-project" not in files
    assert not any(f.startswith(("docs/", "CREDITS")) for f in files)


def test_stage_vendors_pure_python_yaml_only(game, config):
    stage = web_build.stage(config, game)
    yaml_files = _files(stage / "src" / "yaml")
    assert "__init__.py" in yaml_files
    assert not any(f.endswith((".so", ".pyd", ".pyc")) for f in yaml_files)


def test_stage_carries_pyyamls_license_next_to_pygamines_licenses(game, config):
    stage = web_build.stage(config, game)
    text = (
        stage / "src" / "pygamine" / "pygamine" / "licenses" / "pyyaml.txt"
    ).read_text(encoding="utf-8")
    assert "Permission is hereby granted" in text
    assert (stage / "src" / "pygamine" / "pygamine" / "licenses" / "zlib.txt").is_file()


def test_staged_game_imports_the_vendored_yaml(game, config):
    """The browser has only the stage's PyYAML copy: with the stage's `src` first on the
    path, `yaml` must come from there. Runs isolated (-I) with the stage as cwd."""
    stage = web_build.stage(config, game)
    script = (
        "import sys; sys.path[:0] = ['src', 'src/pygamine']\n"
        "import yaml, pygamine\n"
        "from pathlib import Path\n"
        "assert Path(yaml.__file__).parent == Path('src/yaml').resolve(), yaml.__file__\n"
        "assert Path(pygamine.__file__).parent == Path('src/pygamine/pygamine').resolve()\n"
    )
    result = subprocess.run(
        [sys.executable, "-B", "-I", "-c", script],
        cwd=stage,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert not any(f.endswith(".pyc") for f in _files(stage))


def test_stage_copies_configured_folders_and_files(game):
    config = WebBuildConfig(
        name="tiny",
        display_name="Tiny",
        logo=TitleText("TINY"),
        icon=Path("assets/images/icon/icon_64.png"),
        copied_dirs=("assets", "licenses"),
        copied_files=("CREDITS.md",),
        root_licenses=True,
    )
    files = _files(web_build.stage(config, game))
    assert {"CREDITS.md", "licenses/pack.txt", "licenses/zlib.txt"} <= files
    assert "assets/images/icon/icon_64.png" in files  # nothing excluded this time


def test_stage_vendors_extra_packages_with_their_license(game, config):
    extra = WebBuildConfig(
        name="tiny",
        display_name="Tiny",
        logo=TitleText("TINY"),
        icon=Path("assets/images/icon/icon_64.png"),
        extra_packages=("pytest",),
    )
    stage = web_build.stage(extra, game)
    assert (stage / "src" / "pytest" / "__init__.py").is_file()
    assert (
        stage / "src" / "pygamine" / "pygamine" / "licenses" / "pytest.txt"
    ).is_file()


def test_stage_replaces_an_old_stage(game, config):
    stage = web_build.stage(config, game)
    _write(stage / "stale.txt")
    assert "stale.txt" not in _files(web_build.stage(config, game))


def test_stage_is_not_pyinstallers_work_path(game, config):
    assert web_build.stage(config, game).parent.name == "web-stage"


@pytest.mark.parametrize(
    "missing",
    [
        "web/main.py",
        "pyproject.toml",
        "assets/images/icon/icon_64.png",
        "docs/cover.png",
    ],
)
def test_stage_stops_early_when_an_input_is_missing(game, config, missing):
    old = web_build.stage(config, game)
    (game / missing).unlink()
    with pytest.raises(SystemExit, match="Missing"):
        web_build.stage(config, game)
    assert (old / "main.py").is_file()  # the old stage is intact


def test_stage_stops_without_the_submodule(game, config):
    import shutil

    shutil.rmtree(game / "src" / "pygamine")
    with pytest.raises(SystemExit, match="git submodule update --init"):
        web_build.stage(config, game)


def test_stage_stops_on_a_missing_configured_folder(game):
    config = WebBuildConfig(
        name="tiny",
        display_name="Tiny",
        logo=TitleText("TINY"),
        icon=Path("assets/images/icon/icon_64.png"),
        copied_dirs=("assets", "config"),
    )
    with pytest.raises(SystemExit, match="config"):
        web_build.stage(config, game)


def test_missing_package_is_a_clear_exit():
    with pytest.raises(SystemExit, match="not installed"):
        web_build.find_package("no_such_package_for_pygamine")


def test_package_without_a_license_is_a_clear_exit(monkeypatch):
    class Dist:
        files: list = []

    monkeypatch.setattr(web_build.importlib.metadata, "distribution", lambda n: Dist())
    with pytest.raises(SystemExit, match="license file is missing"):
        web_build.find_package("yaml")


# --- the page -------------------------------------------------------------------------


def _render(config: WebBuildConfig, game: Path) -> str:
    return web_build.render_template(config, game).read_text(encoding="utf-8")


def test_template_is_filled_with_the_config_values(game, config):
    text = _render(config, game)
    assert not re.search(r"@@[A-Z_]+@@", text)
    assert 'archive : "tiny"' in text
    assert 'bundle = "tiny"' in text
    assert '"tiny.apk"' in text and '"tiny.tar.gz"' in text
    assert "<title>Tiny Game</title>" in text
    assert "Tiny Game archive could not load" in text
    assert 'fb_width : "1280"' in text and "fb_ar   :  1.77," in text
    assert 'width="1280px"' in text
    assert "CLICK TO PLAY" in text


def test_logo_image_uses_the_pngs_own_size(game, config):
    text = _render(config, game)
    assert (
        '<img id="logo" src="logo.png" alt="Tiny" width="1402" height="1122">' in text
    )
    assert "width: min(60vw, 440px);" in text


def test_title_text_look_is_expressible(game):
    """The Hunted's look: a crimson-shadowed Impact title, its own palette and size."""
    config = WebBuildConfig(
        name="hunted",
        display_name="The Hunted",
        logo=TitleText(
            "THE HUNTED",
            font='bold min(12vw, 96px) Impact, "Arial Black", sans-serif',
            color="#fff4d6",
            letter_spacing="6px",
            text_shadow="0 4px 0 #9f1b29",
        ),
        icon=Path("assets/images/icon/icon_64.png"),
        screen=(960, 540),
        look=LoaderLook(
            plate="#140e14",
            prompt="#f3be51",
            prompt_outline="#140e14",
            bar="#a8b46c",
        ),
    )
    text = _render(config, game)
    assert '<h1 id="logo">THE HUNTED</h1>' in text
    assert "color: #fff4d6;" in text
    assert "letter-spacing: 6px;" in text
    assert "text-shadow: 0 4px 0 #9f1b29;" in text
    assert 'fb_width : "960"' in text and "fb_ar   :  1.77," in text
    assert "border: 4px solid #f3be51;" in text
    assert "#10161e" not in text and "#a8e063" not in text


def test_title_text_is_html_escaped_and_names_are_validated(game):
    logo = TitleText("Tom & <b>Jerry</b>")
    config = WebBuildConfig(
        name="t",
        display_name="T",
        logo=logo,
        icon=Path("assets/images/icon/icon_64.png"),
    )
    assert "Tom &amp; &lt;b&gt;Jerry&lt;/b&gt;" in _render(config, game)
    with pytest.raises(ValueError, match="name"):
        WebBuildConfig(name="Bad Name", display_name="T", logo=logo, icon=Path("i"))
    with pytest.raises(ValueError, match="display_name"):
        WebBuildConfig(name="t", display_name='A"B', logo=logo, icon=Path("i"))
    with pytest.raises(ValueError, match="#rrggbb"):
        LoaderLook(bar="green")


def test_logo_must_be_a_png(game, config):
    _write(game / "docs" / "cover.png", b"not a png at all, just text")
    with pytest.raises(SystemExit, match="PNG"):
        web_build.render_template(config, game)


def test_template_cdn_version_is_the_pinned_pygbag(game, config):
    text = _render(config, game)
    versions = set(re.findall(r"pygame-web\.github\.io/cdn/(\d+\.\d+\.\d+)", text))
    assert versions == {web_build.PYGBAG_VERSION}
    assert f"Pygbag Version : {web_build.PYGBAG_VERSION}" in text


def test_template_keeps_pygbags_loader_hooks(game, config):
    text = _render(config, game)
    for hook in (
        "async def custom_site()",
        "platform.run_main(",
        "MM.UME",
        "custom_onload",
        'id="status"',
        'id="progress"',
        'id="infobox"',
        'id="canvas"',
    ):
        assert hook in text, hook


def test_template_has_no_focus_ring_on_the_canvas(game, config):
    """The canvas has tabindex=1; without `outline: none` Chrome draws a focus ring."""
    text = _render(config, game)
    block = text[text.index("canvas.emscripten {") :]
    assert "outline: none;" in block[: block.index("}")]


def test_template_removes_the_loading_page_before_the_game_starts(game, config):
    text = _render(config, game)
    before_start = text[: text.index("await shell.source(main")]
    after_click = before_start[
        before_start.rindex("while not platform.window.MM.UME") :
    ]
    for element in ("logo", "transfer", "infobox"):
        assert f'platform.window.{element}.style.display = "none"' in after_click


# --- pygbag and the limits ------------------------------------------------------------


def _fake_pygbag(calls: list):
    def run(stage_dir: Path, template: Path, icon: Path) -> None:
        calls.append((stage_dir, template, icon))
        out = stage_dir / "build" / "web"
        _write(out / "index.html", "<html>")
        _write(out / "tiny.apk", b"apk")

    return run


def test_build_runs_pygbag_on_the_stage_with_the_rendered_template(game, config):
    calls: list = []
    out = web_build.build(config, game, pygbag=_fake_pygbag(calls))
    stage_dir, template, icon = calls[0]
    assert stage_dir == game / "build" / "web-stage" / "tiny"
    assert template.read_text(encoding="utf-8").count("<title>Tiny Game</title>") == 1
    assert icon == game / "assets" / "images" / "icon" / "icon_64.png"
    assert out == game / "build" / "web"
    assert {"index.html", "tiny.apk", "logo.png", "favicon.png"} <= _files(out)
    assert (out / "logo.png").read_bytes() == (game / "docs" / "cover.png").read_bytes()


def test_build_keeps_pygbags_own_favicon(game, config):
    def run(stage_dir: Path, template: Path, icon: Path) -> None:
        _fake_pygbag([])(stage_dir, template, icon)
        _write(stage_dir / "build" / "web" / "favicon.png", b"pygbags")

    out = web_build.build(config, game, pygbag=run)
    assert (out / "favicon.png").read_bytes() == b"pygbags"


def test_build_replaces_an_old_output_folder(game, config):
    _write(game / "build" / "web" / "old.txt")
    out = web_build.build(config, game, pygbag=_fake_pygbag([]))
    assert "old.txt" not in _files(out)


def _fake_run(monkeypatch, results: list):
    monkeypatch.setattr(web_build.shutil, "which", lambda name: "uvx")
    commands: list = []

    def run(command, **kwargs):
        commands.append((command, kwargs))
        outcome = results.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return subprocess.CompletedProcess(command, outcome)

    monkeypatch.setattr(web_build.subprocess, "run", run)
    return commands


def test_pygbag_is_pinned_and_run_with_our_template_and_icon(monkeypatch, tmp_path):
    commands = _fake_run(monkeypatch, [0])
    _write(tmp_path / "build" / "web" / "index.html")
    web_build.run_pygbag(tmp_path, Path("t.tmpl"), Path("i.png"))
    command, kwargs = commands[0]
    assert f"pygbag=={web_build.PYGBAG_VERSION}" in command
    assert command[command.index("--template") + 1] == "t.tmpl"
    assert command[command.index("--icon") + 1] == "i.png"
    assert command[-2:] == ["--build", str(tmp_path)]
    assert kwargs["timeout"] == web_build.BUILD_TIMEOUT_SECONDS


def test_pygbag_failure_is_retried_once_then_reported(monkeypatch, tmp_path):
    commands = _fake_run(monkeypatch, [1, 1])
    with pytest.raises(SystemExit, match="failed twice"):
        web_build.run_pygbag(tmp_path, Path("t"), Path("i"))
    assert len(commands) == 2


def test_pygbag_timeout_is_retried(monkeypatch, tmp_path):
    _write(tmp_path / "build" / "web" / "index.html")
    commands = _fake_run(monkeypatch, [subprocess.TimeoutExpired("uvx", 1), 0])
    web_build.run_pygbag(tmp_path, Path("t"), Path("i"))
    assert len(commands) == 2


def test_pygbag_needs_uvx(monkeypatch, tmp_path):
    monkeypatch.setattr(web_build.shutil, "which", lambda name: None)
    with pytest.raises(SystemExit, match="uvx"):
        web_build.run_pygbag(tmp_path, Path("t"), Path("i"))


def test_itch_limits_pass_for_a_small_bundle(tmp_path):
    _write(tmp_path / "index.html", "x")
    assert web_build.check_itch_limits(tmp_path) == []


def test_itch_limits_report_every_broken_limit(tmp_path):
    _write(tmp_path / "a.bin", b"12345")
    _write(tmp_path / "b.bin", b"1")
    _write(tmp_path / "sub" / "a-very-long-name.txt", b"1")
    problems = web_build.check_itch_limits(
        tmp_path, max_files=2, max_name=10, max_file_bytes=4, max_total_bytes=6
    )
    text = "\n".join(problems)
    assert "3 files" in text
    assert "7 bytes extracted" in text
    assert "sub/a-very-long-name.txt" in text and "characters" in text
    assert "a.bin is 5 bytes" in text


def test_build_fails_when_the_bundle_breaks_itch_limits(game, config, monkeypatch):
    monkeypatch.setattr(
        web_build,
        "check_itch_limits",
        lambda folder: ["too many files"],
    )
    with pytest.raises(SystemExit, match="too many files"):
        web_build.build(config, game, pygbag=_fake_pygbag([]))


def test_main_stage_only_skips_pygbag(game, config, capsys):
    assert web_build.main(config, game, ["--stage-only"]) == 0
    assert "Staged:" in capsys.readouterr().out
    assert (game / "build" / "web-stage" / "tiny" / "main.py").is_file()
    assert not (game / "build" / "web").exists()


def test_main_check_limits_reads_the_built_folder(game, config, capsys):
    _write(game / "build" / "web" / "index.html")
    assert web_build.main(config, game, ["--check-limits"]) == 0
    assert "within itch.io" in capsys.readouterr().out


def test_the_template_ships_as_package_data():
    import tomllib

    root = Path(__file__).resolve().parent.parent
    data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    patterns = data["tool"]["setuptools"]["package-data"]["pygamine"]
    assert "devtools/*.tmpl" in patterns
    assert web_build.TEMPLATE_PATH.is_file()


# --- review fixes ---------------------------------------------------------------------


def test_check_limits_fails_without_a_built_folder(game, config):
    with pytest.raises(SystemExit, match="No web build to check"):
        web_build.main(config, game, ["--check-limits"])
    _write(game / "build" / "web" / "other.txt")  # a folder, but no index.html
    with pytest.raises(SystemExit, match="index.html"):
        web_build.main(config, game, ["--check-limits"])


def test_root_licenses_include_the_vendored_packages_licenses(game):
    config = WebBuildConfig(
        name="tiny",
        display_name="Tiny",
        logo=TitleText("TINY"),
        icon=Path("assets/images/icon/icon_64.png"),
        root_licenses=True,
    )
    stage = web_build.stage(config, game)
    assert (stage / "licenses" / "pyyaml.txt").is_file()
    assert (stage / "licenses" / "zlib.txt").is_file()


def test_nested_copied_files_are_staged(game):
    _write(game / "docs" / "legal" / "NOTICE.md", "notice")
    config = WebBuildConfig(
        name="tiny",
        display_name="Tiny",
        logo=TitleText("TINY"),
        icon=Path("assets/images/icon/icon_64.png"),
        copied_files=("docs/legal/NOTICE.md",),
    )
    stage = web_build.stage(config, game)
    assert (stage / "docs" / "legal" / "NOTICE.md").read_text() == "notice"


def test_a_logo_that_is_not_a_png_fails_before_the_old_stage_is_wiped(game, config):
    old = web_build.stage(config, game)
    _write(game / "docs" / "cover.png", b"not a png at all, just text")
    with pytest.raises(SystemExit, match="PNG"):
        web_build.stage(config, game)
    assert (old / "main.py").is_file()


@pytest.mark.parametrize("name", ["A\rB", "A\tB", "A\x00B", "A\x7fB"])
def test_display_name_rejects_control_characters(name):
    with pytest.raises(ValueError, match="display_name"):
        WebBuildConfig(name="t", display_name=name, logo=TitleText("T"), icon=Path("i"))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"copied_dirs": ("src",)},
        {"copied_files": ("main.py",)},
        {"copied_files": ("pyproject.toml",)},
        {"copied_dirs": ("assets", "src/extra")},
        {"copied_files": ("../outside.txt",)},
        {"copied_dirs": ("assets",), "copied_files": ("assets/readme.md",)},
    ],
)
def test_configured_paths_may_not_collide_with_the_stage(kwargs):
    with pytest.raises(ValueError):
        WebBuildConfig(
            name="t",
            display_name="T",
            logo=TitleText("T"),
            icon=Path("i"),
            **kwargs,
        )


def test_every_license_file_of_a_package_is_copied(monkeypatch):
    class File:
        def __init__(self, name: str) -> None:
            self.name = name

        def locate(self) -> Path:
            return Path("/site") / self.name

    class Dist:
        files = [File("LICENSE"), File("LICENCE.txt"), File("COPYING"), File("a.py")]

    monkeypatch.setattr(web_build.importlib.metadata, "distribution", lambda n: Dist())
    package = web_build.find_package("yaml")
    assert [name for _, name in package.licenses] == [
        "pyyaml-LICENSE",
        "pyyaml-LICENCE.txt",
        "pyyaml-COPYING",
    ]


def test_stage_only_and_check_limits_are_mutually_exclusive(game, config):
    with pytest.raises(SystemExit) as error:
        web_build.main(config, game, ["--stage-only", "--check-limits"])
    assert error.value.code == 2
    assert not (game / "build").exists()


def test_a_stale_excluded_asset_fails_before_the_old_stage_is_wiped(game):
    config = WebBuildConfig(
        name="tiny",
        display_name="Tiny",
        logo=TitleText("T"),
        icon=Path("assets/images/icon/icon_64.png"),
        excluded_assets=("images/icon", "maps/typo.tiled-project"),
    )
    with pytest.raises(SystemExit, match="maps/typo.tiled-project"):
        web_build.stage(config, game)
    assert not (game / "build").exists()
