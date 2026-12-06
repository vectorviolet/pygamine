"""game_version() (source vs packaged vs web) and the VersionLabel."""

from __future__ import annotations

import sys
from pathlib import Path

import pygame
import pytest

from pygamine.app.notice import PillStyle
from pygamine.app.version_label import VersionLabel, VersionLabelStyle
from pygamine.assets import version as version_module
from pygamine.assets.version import game_version
from test_application import _TrackedApp


@pytest.fixture
def project(tmp_path: Path) -> Path:
    path = tmp_path / "pyproject.toml"
    path.write_text('[project]\nname = "g"\nversion = "1.1.0"\n')
    return path


@pytest.fixture
def source_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)


def test_source_run_adds_dev(project, source_run):
    assert game_version(project) == "v1.1.0-dev"


def test_packaged_build_is_the_plain_version(project, monkeypatch):
    monkeypatch.setattr(sys, "_MEIPASS", str(project.parent), raising=False)
    assert game_version(project) == "v1.1.0"


def test_web_build_is_the_plain_version(project, browser, source_run):
    assert game_version(project) == "v1.1.0"


def test_packaged_build_reads_the_bundled_file(tmp_path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "2.0.1"\n')
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert game_version() == "v2.0.1"


def test_source_run_reads_the_project_root(tmp_path, source_run, monkeypatch):
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "4.0.0"\n')
    monkeypatch.setattr(
        version_module, "resource_path", lambda *parts: tmp_path.joinpath(*parts)
    )
    assert game_version() == "v4.0.0-dev"


def test_web_build_reads_the_file_next_to_main(tmp_path, browser, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "3.0.0"\n')
    assert version_module.project_file() == Path("pyproject.toml")
    assert game_version() == "v3.0.0"


def test_missing_file_names_it(tmp_path):
    with pytest.raises(RuntimeError, match="nothing.toml"):
        game_version(tmp_path / "nothing.toml")


def test_project_that_is_not_a_table_or_a_non_string_version_fail(tmp_path):
    cases = (("a.toml", "project = 1"), ("b.toml", "[project]\nversion = 1"))
    for name, text in cases:
        path = tmp_path / name
        path.write_text(text)
        with pytest.raises(RuntimeError, match=name):
            game_version(path)


def test_invalid_toml_and_missing_version_fail(tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text("not [toml")
    with pytest.raises(RuntimeError, match="bad.toml"):
        game_version(bad)
    empty = tmp_path / "empty.toml"
    empty.write_text('[project]\nname = "g"\n')
    with pytest.raises(RuntimeError, match="no .project. version"):
        game_version(empty)


@pytest.fixture
def label(monkeypatch: pytest.MonkeyPatch) -> VersionLabel:
    monkeypatch.setattr("pygamine.app.version_label.game_version", lambda: "v1.1.0-dev")
    result = VersionLabel()
    result.enabled = True
    return result


def lit_bounds(surface: pygame.Surface) -> pygame.Rect | None:
    """The bounding rect of every non-black pixel, or None when all are black."""
    mask = pygame.mask.from_threshold(surface, (0, 0, 0), (1, 1, 1, 255))
    mask.invert()
    rects = mask.get_bounding_rects()
    return rects[0].unionall(rects[1:]) if rects else None


def test_off_by_default_and_draws_nothing():
    label = VersionLabel()
    surface = pygame.Surface((400, 300))
    label.draw(surface)  # would raise if it read the (missing) project file
    assert label.enabled is False
    assert lit_bounds(surface) is None


def test_application_has_a_disabled_label():
    app = _TrackedApp()
    assert isinstance(app.version_label, VersionLabel)
    assert app.version_label.enabled is False


@pytest.mark.parametrize("size", [(320, 240), (800, 600), (1920, 1080), (1000, 200)])
@pytest.mark.parametrize("ui_scale", [1.0, 1.5, 2.0])
def test_bottom_right_at_every_canvas_size_and_ui_scale(label, size, ui_scale):
    label.ui_scale = ui_scale
    surface = pygame.Surface(size)
    label.draw(surface)
    rect = label.rect(surface)
    margin = round(label.style.margin * ui_scale)
    assert rect.right == size[0] - margin
    assert rect.bottom == size[1] - margin
    assert surface.get_rect().contains(rect)
    bounds = lit_bounds(surface)
    assert bounds is not None
    assert rect.contains(bounds)


def test_ui_scale_grows_the_label(label):
    surface = pygame.Surface((800, 600))
    small = label.rect(surface).size
    label.ui_scale = 2.0
    big = label.rect(surface).size
    assert big[0] > small[0] and big[1] > small[1]


def test_rejects_a_non_positive_ui_scale(label):
    for bad in (0, -1.0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            label.ui_scale = bad
    assert label.ui_scale == 1.0


def test_toggle_at_runtime(label):
    surface = pygame.Surface((400, 300))
    label.enabled = False
    label.draw(surface)
    assert lit_bounds(surface) is None
    label.enabled = True
    label.draw(surface)
    assert lit_bounds(surface) is not None


def test_text_is_the_game_version_read_once(monkeypatch):
    calls: list[int] = []

    def read() -> str:
        calls.append(1)
        return "v9"

    monkeypatch.setattr("pygamine.app.version_label.game_version", read)
    label = VersionLabel()
    assert calls == []  # nothing is read until the text is needed
    assert label.text == "v9"
    assert label.text == "v9"
    assert calls == [1]


def test_restyle_rerenders(label):
    surface = pygame.Surface((400, 300))
    before = label.rect(surface).width
    label.style = VersionLabelStyle(font_size=32)
    assert label.rect(surface).width > before


@pytest.mark.parametrize("ui_scale", [1.0, 1.5, 2.0, 4.0])
def test_stays_below_the_notice_pill(label, ui_scale):
    """At every ui_scale the label's top is under the bottom-center pill."""
    surface = pygame.Surface((800, 600))
    label.ui_scale = ui_scale
    pill_bottom = surface.get_height() - PillStyle().bottom_margin
    assert label.rect(surface).top > pill_bottom


def _label_colors(label: VersionLabel, antialias: bool) -> set[tuple[int, int, int]]:
    """Every color the label draws on a black screen, at full opacity."""
    label.style = VersionLabelStyle(
        color=(255, 255, 255), opacity=255, antialias=antialias
    )
    surface = pygame.Surface((400, 300))
    surface.fill((0, 0, 0))
    label.draw(surface)
    return {tuple(surface.get_at((x, y)))[:3] for x in range(400) for y in range(300)}


def test_label_text_is_pixel_crisp_without_antialiasing(label):
    assert _label_colors(label, antialias=False) == {(0, 0, 0), (255, 255, 255)}


def test_label_text_is_antialiased_by_default(label):
    assert VersionLabelStyle().antialias is True
    assert len(_label_colors(label, antialias=True) - {(0, 0, 0), (255, 255, 255)}) > 0


def test_pygamine_version_is_the_version_in_pygamines_pyproject():
    expected = version_module.read_version(
        Path(version_module.__file__).parents[2] / "pyproject.toml"
    )

    assert version_module.pygamine_version() == expected


def test_pygamine_version_ignores_another_projects_pyproject(tmp_path, monkeypatch):
    """A packaged game bundles its own pyproject.toml where pygamine looks."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "game"\nversion = "9.9.9"\n'
    )
    fake_module = tmp_path / "pygamine" / "assets" / "version.py"
    monkeypatch.setattr(version_module, "__file__", str(fake_module))
    monkeypatch.setattr(
        version_module.importlib.metadata, "version", lambda name: "1.2.3"
    )

    assert version_module.pygamine_version() == "1.2.3"


def test_pygamine_version_is_unknown_without_a_pyproject_or_metadata(
    tmp_path, monkeypatch
):
    fake_module = tmp_path / "pygamine" / "assets" / "version.py"
    monkeypatch.setattr(version_module, "__file__", str(fake_module))

    def missing(name):
        raise version_module.importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(version_module.importlib.metadata, "version", missing)

    assert version_module.pygamine_version() == "unknown"
