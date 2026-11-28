"""Unit tests for PanelLoaderExt: object_templates (extends:) and layout
groups (auto-positioned children), on top of PanelLoader's base loading.
"""

from __future__ import annotations

from pathlib import Path

import pygame
import pytest

from pygamine.assets.asset_manager import AssetManager
from pygamine.ecs.components.transform import Transform
from pygamine.ecs.game_object import GameObject
from pygamine.panels.panel_loader_ext import PanelLoaderExt
from pygamine.panels.panel_manager import PanelManager


class _Built(GameObject):
    def __init__(self, obj_def, parent):
        super().__init__()
        self.obj_def = obj_def
        self.parent = parent
        size = obj_def.get("size")
        w, h = size if isinstance(size, list) and len(size) == 2 else (10, 10)
        self.rect = pygame.Rect(0, 0, int(w), int(h))


def _factory(obj_def, parent) -> _Built:
    return _Built(obj_def, parent)


@pytest.fixture
def window_transform() -> Transform:
    return Transform(position=(0, 0), size=(800, 600))


@pytest.fixture
def loader(window_transform) -> PanelLoaderExt:
    ld = PanelLoaderExt(PanelManager(), window_transform, AssetManager())
    ld.register("object", _factory, default=True)
    return ld


def _write(tmp_path, text: str) -> Path:
    path = tmp_path / "panels.yaml"
    path.write_text(text)
    return path


# ── object_templates (extends:) ────────────────────────────────────────────


def test_extends_merges_template_into_object(loader, tmp_path):
    path = _write(
        tmp_path,
        "object_templates:\n"
        "  menu_btn:\n"
        "    size: [960, 96]\n"
        "    nine_slice: 8\n"
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      play:\n"
        "        extends: menu_btn\n"
        "        position: [0, 300]\n",
    )
    loader.load(path)
    obj_def = loader.panel_manager["menu"]["play"].obj_def
    assert obj_def["size"] == [960, 96]
    assert obj_def["nine_slice"] == 8
    assert obj_def["position"] == [0, 300]
    assert "extends" not in obj_def


def test_extends_own_keys_win_over_template(loader, tmp_path):
    path = _write(
        tmp_path,
        "object_templates:\n"
        "  menu_btn:\n"
        "    size: [960, 96]\n"
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      play:\n"
        "        extends: menu_btn\n"
        "        size: [100, 100]\n",
    )
    loader.load(path)
    assert loader.panel_manager["menu"]["play"].obj_def["size"] == [100, 100]


def test_extends_unknown_template_raises_keyerror(loader, tmp_path):
    path = _write(
        tmp_path,
        "object_templates:\n"
        "  menu_btn: {size: [10, 10]}\n"
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      play: {extends: nonexistent}\n",
    )
    with pytest.raises(KeyError):
        loader.load(path)


def _chain_def(loader, tmp_path, templates: str, obj: str) -> dict:
    path = _write(
        tmp_path,
        "object_templates:\n"
        + templates
        + "panels:\n  menu:\n    objects:\n      play:\n"
        + obj,
    )
    loader.load(path)
    return loader.panel_manager["menu"]["play"].obj_def


def test_extends_resolves_a_two_level_chain(loader, tmp_path):
    obj_def = _chain_def(
        loader,
        tmp_path,
        "  menu_btn:\n"
        "    tag: base\n"
        "    hover_tag: shared\n"
        "    nine_slice: 20\n"
        "  menu_btn_red:\n"
        "    extends: menu_btn\n"
        "    tag: red\n",
        "        extends: menu_btn_red\n        position: [0, 300]\n",
    )
    assert obj_def["tag"] == "red"
    assert obj_def["hover_tag"] == "shared"
    assert obj_def["nine_slice"] == 20
    assert obj_def["position"] == [0, 300]
    assert "extends" not in obj_def


def test_extends_resolves_a_three_level_chain_and_object_wins(loader, tmp_path):
    obj_def = _chain_def(
        loader,
        tmp_path,
        "  a: {x: 1, y: 1, z: 1, w: 1}\n"
        "  b: {extends: a, y: 2, z: 2}\n"
        "  c: {extends: b, z: 3}\n",
        "        extends: c\n        w: 4\n",
    )
    assert (obj_def["x"], obj_def["y"], obj_def["z"], obj_def["w"]) == (1, 2, 3, 4)
    assert "extends" not in obj_def


def test_extends_chain_replaces_nested_values_whole_per_level(loader, tmp_path):
    obj_def = _chain_def(
        loader,
        tmp_path,
        "  base:\n"
        "    states: {idle: a, hover: b}\n"
        "  child:\n"
        "    extends: base\n"
        "    states: {idle: c}\n",
        "        extends: child\n",
    )
    assert obj_def["states"] == {"idle": "c"}


def test_extends_chain_does_not_leak_between_objects(loader, tmp_path):
    path = _write(
        tmp_path,
        "object_templates:\n"
        "  a: {x: 1}\n"
        "  b: {extends: a, y: 2}\n"
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      first: {extends: b, y: 9}\n"
        "      second: {extends: b}\n"
        "      third: {extends: a}\n",
    )
    loader.load(path)
    menu = loader.panel_manager["menu"]
    assert menu["first"].obj_def == {"x": 1, "y": 9}
    assert menu["second"].obj_def == {"x": 1, "y": 2}
    assert menu["third"].obj_def == {"x": 1}


def test_extends_template_cycle_raises_valueerror_naming_the_chain(loader, tmp_path):
    path = _write(
        tmp_path,
        "object_templates:\n"
        "  a: {extends: b}\n"
        "  b: {extends: a}\n"
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      play: {extends: a}\n",
    )
    with pytest.raises(ValueError, match="a -> b -> a"):
        loader.load(path)


def test_extends_self_cycle_raises_valueerror(loader, tmp_path):
    path = _write(
        tmp_path,
        "object_templates:\n"
        "  a: {extends: a}\n"
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      play: {extends: a}\n",
    )
    with pytest.raises(ValueError, match="a -> a"):
        loader.load(path)


def test_extends_non_string_base_raises_typeerror_naming_the_object(loader, tmp_path):
    path = _write(
        tmp_path,
        "object_templates:\n"
        "  a: {x: 1}\n"
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      play: {extends: [a]}\n",
    )
    with pytest.raises(TypeError, match="Object 'play'"):
        loader.load(path)


def test_extends_non_string_template_base_raises_typeerror_naming_the_template(
    loader, tmp_path
):
    path = _write(
        tmp_path,
        "object_templates:\n"
        "  a: {extends: [b]}\n"
        "  b: {x: 1}\n"
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      play: {extends: a}\n",
    )
    with pytest.raises(TypeError, match="Template 'a'"):
        loader.load(path)


def test_extends_unknown_template_further_up_the_chain_raises_keyerror(
    loader, tmp_path
):
    path = _write(
        tmp_path,
        "object_templates:\n"
        "  a: {extends: missing}\n"
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      play: {extends: a}\n",
    )
    with pytest.raises(KeyError, match="missing"):
        loader.load(path)


def test_extends_applies_inside_groups_too(loader, tmp_path):
    path = _write(
        tmp_path,
        "object_templates:\n"
        "  menu_btn: {size: [10, 10]}\n"
        "groups:\n"
        "  shared:\n"
        "    back: {extends: menu_btn}\n"
        "panels:\n"
        "  menu:\n"
        "    extends: [shared]\n"
        "    objects: {}\n",
    )
    loader.load(path)
    assert loader.panel_manager["menu"]["back"].obj_def["size"] == [10, 10]


def test_no_object_templates_section_is_fine(loader, tmp_path):
    """A YAML with no object_templates key at all must not crash -- most
    panel files won't use template inheritance."""
    path = _write(tmp_path, "panels:\n  menu:\n    objects:\n      play: {}\n")
    loader.load(path)
    assert "play" in loader.panel_manager["menu"]


# ── layout groups ───────────────────────────────────────────────────────────


def test_vertical_layout_spaces_children_along_y(loader, tmp_path):
    path = _write(
        tmp_path,
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      buttons:\n"
        "        layout: {direction: vertical, start: [50, 100], spacing: 20}\n"
        "        objects:\n"
        "          play: {}\n"
        "          settings: {}\n"
        "          exit: {}\n",
    )
    loader.load(path)
    assert loader.panel_manager["menu"]["play"].obj_def["position"] == [50, 100]
    assert loader.panel_manager["menu"]["settings"].obj_def["position"] == [50, 120]
    assert loader.panel_manager["menu"]["exit"].obj_def["position"] == [50, 140]


def test_horizontal_layout_spaces_children_along_x(loader, tmp_path):
    path = _write(
        tmp_path,
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      toolbar:\n"
        "        layout: {direction: horizontal, start: [0, 10], spacing: 30}\n"
        "        objects:\n"
        "          a: {}\n"
        "          b: {}\n",
    )
    loader.load(path)
    assert loader.panel_manager["menu"]["a"].obj_def["position"] == [0, 10]
    assert loader.panel_manager["menu"]["b"].obj_def["position"] == [30, 10]


def test_layout_group_never_becomes_an_object_itself(loader, tmp_path):
    """The layout group container ('buttons') is replaced by its expanded
    children -- it must not also get loaded as its own object."""
    path = _write(
        tmp_path,
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      buttons:\n"
        "        layout: {direction: vertical, start: [0, 0]}\n"
        "        objects:\n"
        "          play: {}\n",
    )
    loader.load(path)
    assert "buttons" not in loader.panel_manager["menu"]
    assert "play" in loader.panel_manager["menu"]


def test_layout_group_parent_propagates_to_children(loader, tmp_path):
    path = _write(
        tmp_path,
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      panel: {}\n"
        "      buttons:\n"
        "        layout: {direction: vertical, start: [0, 0]}\n"
        "        parent: panel\n"
        "        objects:\n"
        "          play: {}\n",
    )
    loader.load(path)
    assert (
        loader.panel_manager["menu"]["play"].parent
        is loader.panel_manager["menu"]["panel"].rect
    )


def test_layout_invalid_direction_raises(loader, tmp_path):
    path = _write(
        tmp_path,
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      buttons:\n"
        "        layout: {direction: diagonal, start: [0, 0]}\n"
        "        objects: {play: {}}\n",
    )
    with pytest.raises(ValueError):
        loader.load(path)


def test_layout_missing_start_raises(loader, tmp_path):
    path = _write(
        tmp_path,
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      buttons:\n"
        "        layout: {direction: vertical}\n"
        "        objects: {play: {}}\n",
    )
    with pytest.raises(ValueError):
        loader.load(path)


def test_layout_non_numeric_main_axis_start_raises(loader, tmp_path):
    path = _write(
        tmp_path,
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      buttons:\n"
        "        layout: {direction: vertical, start: [0, CENTER]}\n"
        "        objects: {play: {}}\n",
    )
    with pytest.raises(ValueError):
        loader.load(path)


def test_nested_layout_group_raises(loader, tmp_path):
    path = _write(
        tmp_path,
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      outer:\n"
        "        layout: {direction: vertical, start: [0, 0]}\n"
        "        objects:\n"
        "          inner:\n"
        "            layout: {direction: horizontal, start: [0, 0]}\n"
        "            objects: {play: {}}\n",
    )
    with pytest.raises(ValueError):
        loader.load(path)


def test_layout_duplicate_child_name_across_groups_raises(loader, tmp_path):
    path = _write(
        tmp_path,
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      group_a:\n"
        "        layout: {direction: vertical, start: [0, 0]}\n"
        "        objects: {play: {}}\n"
        "      group_b:\n"
        "        layout: {direction: vertical, start: [0, 0]}\n"
        "        objects: {play: {}}\n",
    )
    with pytest.raises(KeyError):
        loader.load(path)


# ── layout + templates combined (realistic usage) ──────────────────────────


def test_layout_children_can_also_extend_templates(loader, tmp_path):
    path = _write(
        tmp_path,
        "object_templates:\n"
        "  menu_btn: {size: [200, 40]}\n"
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      buttons:\n"
        "        layout: {direction: vertical, start: [10, 10], spacing: 50}\n"
        "        objects:\n"
        "          play: {extends: menu_btn}\n"
        "          exit: {extends: menu_btn}\n",
    )
    loader.load(path)
    play = loader.panel_manager["menu"]["play"].obj_def
    assert play["size"] == [200, 40]
    assert play["position"] == [10, 10]
    assert loader.panel_manager["menu"]["exit"].obj_def["position"] == [10, 60]


# ── extracted helpers ────────────────────────────────────────────────────


def test_parse_layout_vertical_returns_axes():
    from pygamine.panels.panel_loader_ext import _parse_layout

    assert _parse_layout("g", {"start": [10, 20]}) == (True, 20, 10, 0)


def test_parse_layout_horizontal_returns_axes():
    from pygamine.panels.panel_loader_ext import _parse_layout

    assert _parse_layout(
        "g", {"direction": "horizontal", "start": [10, 20], "spacing": 4}
    ) == (
        False,
        10,
        20,
        4,
    )


def test_parse_layout_rejects_bad_direction_start_and_non_numeric_main_axis():
    from pygamine.panels.panel_loader_ext import _parse_layout

    with pytest.raises(ValueError, match="direction"):
        _parse_layout("g", {"direction": "diagonal", "start": [0, 0]})
    with pytest.raises(ValueError, match="start must be"):
        _parse_layout("g", {"start": [0]})
    with pytest.raises(ValueError, match="numeric"):
        _parse_layout("g", {"start": [0, "CENTER"]})


def test_place_children_offsets_along_main_axis_and_inherits_parent():
    from pygamine.panels.panel_loader_ext import _Layout, _place_children

    out: dict = {}
    obj_def = {"parent": "p", "objects": {"a": {}, "b": {}}}
    _place_children("g", obj_def, _Layout(True, 100, 5, 50), out)
    assert out["a"] == {"position": [5, 100], "parent": "p"}
    assert out["b"] == {"position": [5, 150], "parent": "p"}


def test_place_children_rejects_duplicate_names():
    from pygamine.panels.panel_loader_ext import _Layout, _place_children

    with pytest.raises(KeyError, match="duplicate"):
        _place_children("g", {"objects": {"a": {}}}, _Layout(True, 0, 0, 1), {"a": {}})


# ── empty / null YAML entries ──────────────────────────────────────────────


def test_empty_group_body_raises_when_templates_are_used(loader, tmp_path):
    path = _write(
        tmp_path,
        "object_templates:\n"
        "  menu_btn: {size: [10, 10]}\n"
        "groups:\n"
        "  shared:\n"
        "panels:\n"
        "  menu:\n"
        "    extends: [shared]\n",
    )
    with pytest.raises(ValueError, match="Group 'shared'"):
        loader.load(path)


def test_empty_object_entry_raises_when_templates_are_used(loader, tmp_path):
    path = _write(
        tmp_path,
        "object_templates:\n"
        "  menu_btn: {size: [10, 10]}\n"
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      play:\n",
    )
    with pytest.raises(ValueError, match="Object 'play' in panel 'menu'"):
        loader.load(path)


def test_empty_object_entry_in_a_group_raises_when_templates_are_used(loader, tmp_path):
    path = _write(
        tmp_path,
        "object_templates:\n"
        "  menu_btn: {size: [10, 10]}\n"
        "groups:\n"
        "  shared:\n"
        "    back:\n"
        "panels:\n"
        "  menu:\n"
        "    extends: [shared]\n",
    )
    with pytest.raises(ValueError, match="Object 'back' in group 'shared'"):
        loader.load(path)


def test_empty_object_template_raises_naming_the_template(loader, tmp_path):
    path = _write(
        tmp_path,
        "object_templates:\n"
        "  menu_btn:\n"
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      play: {extends: menu_btn}\n",
    )
    with pytest.raises(ValueError, match="Template 'menu_btn'"):
        loader.load(path)


def test_empty_panel_raises_naming_the_panel_before_layouts_run(loader, tmp_path):
    path = _write(
        tmp_path,
        "object_templates:\n  menu_btn: {size: [10, 10]}\npanels:\n  menu:\n",
    )
    with pytest.raises(ValueError, match="Panel 'menu'"):
        loader.load(path)
