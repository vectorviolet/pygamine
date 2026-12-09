"""Unit tests for PanelLoader: YAML panel definitions -> objects in a
PanelManager.

Covers object/type/parent resolution (the load-time wiring every panel goes
through), object_templates (`extends:`, including chains), layout groups
(auto-positioned children) and _scale_def in isolation (the UI-rescaling math used when a
game renders at a different resolution than its layout was authored for,
e.g. standoff's desktop-vs-mobile render size).
"""

from __future__ import annotations

from pathlib import Path

import pygame
import pytest

from pygamine.assets.asset_manager import AssetManager
from pygamine.ecs._dispatch import dispatch_draw
from pygamine.ecs.components.transform import Transform
from pygamine.ecs.game_object import GameObject
from pygamine.panels.panel_loader import PanelLoader
from pygamine.panels.panel_manager import PanelManager


class _Built(GameObject):
    """Minimal stand-in for whatever a real factory (GuiObject, TextObject,
    ...) would build: records what it was called with, and exposes a `.rect`
    so it can serve as another object's parent."""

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
def assets(tmp_path) -> AssetManager:
    manifest = tmp_path / "assets.yaml"
    manifest.write_text(
        "images:\n"
        "  btn_play: {folder: buttons, name: play}\n"
        "  btn_play_hover: {folder: buttons, name: play_hover}\n"
    )
    mgr = AssetManager()
    mgr.load_manifest(manifest)
    return mgr


@pytest.fixture
def loader(window_transform, assets) -> PanelLoader:
    pm = PanelManager()
    ld = PanelLoader(pm, window_transform, assets)
    ld.register("object", _factory, default=True)
    return ld


def _write(tmp_path, text: str) -> Path:
    path = tmp_path / "panels.yaml"
    path.write_text(text)
    return path


# ── load() / file handling ────────────────────────────────────────────────


def test_load_missing_file_raises(loader):
    with pytest.raises(FileNotFoundError):
        loader.load("does_not_exist.yaml")


# ── type resolution ────────────────────────────────────────────────────────


def test_add_object_uses_default_type_when_unspecified(loader, tmp_path):
    path = _write(tmp_path, "panels:\n  menu:\n    objects:\n      play: {}\n")
    loader.load(path)
    assert isinstance(loader.panel_manager["menu"]["play"], _Built)


def test_add_object_raises_when_no_type_and_no_default(
    window_transform, assets, tmp_path
):
    pm = PanelManager()
    ld = PanelLoader(pm, window_transform, assets)
    ld.register("object", _factory)  # no default=True
    path = _write(tmp_path, "panels:\n  menu:\n    objects:\n      play: {}\n")
    with pytest.raises(ValueError):
        ld.load(path)


def test_add_object_raises_for_unregistered_type(loader, tmp_path):
    path = _write(
        tmp_path,
        "panels:\n  menu:\n    objects:\n      play: {type: text}\n",
    )
    with pytest.raises(KeyError):
        loader.load(path)


# ── parent resolution ──────────────────────────────────────────────────────


def test_object_without_parent_gets_window_transform(
    loader, tmp_path, window_transform
):
    path = _write(tmp_path, "panels:\n  menu:\n    objects:\n      play: {}\n")
    loader.load(path)
    assert loader.panel_manager["menu"]["play"].parent is window_transform


def test_object_with_valid_parent_gets_parent_rect(loader, tmp_path):
    path = _write(
        tmp_path,
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      panel: {}\n"
        "      play: {parent: panel}\n",
    )
    loader.load(path)
    assert (
        loader.panel_manager["menu"]["play"].parent
        is loader.panel_manager["menu"]["panel"].rect
    )


def test_object_with_unknown_parent_name_raises_keyerror(loader, tmp_path):
    path = _write(
        tmp_path,
        "panels:\n  menu:\n    objects:\n      play: {parent: nonexistent}\n",
    )
    with pytest.raises(KeyError):
        loader.load(path)


def test_object_referencing_parent_declared_later_raises_keyerror(loader, tmp_path):
    """Parent objects must be declared before their children -- YAML dict order
    is load order, so a forward reference is a genuine authoring error."""
    path = _write(
        tmp_path,
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      play: {parent: panel}\n"
        "      panel: {}\n",
    )
    with pytest.raises(KeyError):
        loader.load(path)


def test_object_with_parent_in_different_tab_raises_keyerror(loader, tmp_path):
    path = _write(
        tmp_path,
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      panel: {}\n"
        "  other:\n"
        "    objects:\n"
        "      play: {parent: panel}\n",
    )
    with pytest.raises(KeyError):
        loader.load(path)


# ── groups / extends (panel-level) ─────────────────────────────────────────


def test_panel_extends_pulls_in_group_objects(loader, tmp_path):
    path = _write(
        tmp_path,
        "groups:\n"
        "  shared:\n"
        "    back_button: {}\n"
        "panels:\n"
        "  menu:\n"
        "    extends: [shared]\n"
        "    objects:\n"
        "      play: {}\n",
    )
    loader.load(path)
    assert "back_button" in loader.panel_manager["menu"]
    assert "play" in loader.panel_manager["menu"]


# ── asset resolution ────────────────────────────────────────────────────────


def test_asset_and_hover_keys_resolved_via_asset_manager(loader, tmp_path):
    path = _write(
        tmp_path,
        "panels:\n"
        "  menu:\n"
        "    objects:\n"
        "      play: {asset: btn_play, hover: btn_play_hover}\n",
    )
    loader.load(path)
    obj_def = loader.panel_manager["menu"]["play"].obj_def
    assert obj_def["asset"].name == "play"
    assert obj_def["hover"].name == "play_hover"


def test_unknown_asset_key_raises_keyerror(loader, tmp_path):
    path = _write(
        tmp_path,
        "panels:\n  menu:\n    objects:\n      play: {asset: does_not_exist}\n",
    )
    with pytest.raises(KeyError):
        loader.load(path)


# ── _scale_def ───────────────────────────────────────────────────────────


def test_scale_def_noop_when_scale_is_1_and_same_canvas(loader):
    loader.scale = 1.0
    obj_def = {"position": [10, 20], "size": [100, 50]}
    loader._scale_def(obj_def, window_parented=False)
    assert obj_def == {"position": [10, 20], "size": [100, 50]}


def test_scale_def_scales_size_and_font_size(loader):
    loader.scale = 2.0
    obj_def = {"size": [100, 50], "font_size": 20, "text_size": 3}
    loader._scale_def(obj_def, window_parented=True)
    assert obj_def["size"] == [200, 100]
    assert obj_def["font_size"] == 40
    assert obj_def["text_size"] == 6


def test_scale_def_scales_speed_without_rounding(loader):
    loader.scale = 0.5
    obj_def = {"speed": 45}
    loader._scale_def(obj_def, window_parented=True)
    assert obj_def["speed"] == 22.5


def test_scale_def_font_size_never_rounds_to_zero(loader):
    loader.scale = 0.1
    obj_def = {"font_size": 2}
    loader._scale_def(obj_def, window_parented=True)
    assert obj_def["font_size"] == 1


def test_scale_def_scales_non_window_parented_position_directly(loader):
    loader.scale = 2.0
    obj_def = {"position": [10, 20]}
    loader._scale_def(obj_def, window_parented=False)
    assert obj_def["position"] == [20, 40]


def test_scale_def_preserves_non_numeric_position_component_non_window_parented(loader):
    loader.scale = 2.0
    obj_def = {"position": ["CENTER", 50]}
    loader._scale_def(obj_def, window_parented=False)
    assert obj_def["position"] == ["CENTER", 100]


def test_scale_def_remaps_window_parented_position_between_authored_and_actual_canvas():
    """The core mobile/desktop remap case: layout authored for one canvas size,
    rendered at another. A window-parented position is remapped from the
    authored centre to the actual centre, not just scaled in place."""
    window_transform = Transform(position=(0, 0), size=(1000, 500))
    ld = PanelLoader(PanelManager(), window_transform, AssetManager())
    ld.scale = 1.0
    ld.authored_size = (2000, 1000)

    obj_def = {"position": [1200, 700]}
    ld._scale_def(obj_def, window_parented=True)

    assert obj_def["position"] == [700, 450]


def test_scale_def_preserves_non_numeric_position_component_window_parented():
    window_transform = Transform(position=(0, 0), size=(1000, 500))
    ld = PanelLoader(PanelManager(), window_transform, AssetManager())
    ld.scale = 1.0
    ld.authored_size = (2000, 1000)

    obj_def = {"position": ["CENTER", 500]}
    ld._scale_def(obj_def, window_parented=True)

    assert obj_def["position"][0] == "CENTER"
    assert obj_def["position"][1] == 250


def test_scale_def_scales_a_non_top_left_anchor_directly_instead_of_centre_remapping():
    """A window-parented object anchored to a corner/edge (e.g. bottom-right)
    holds an inset offset, not an absolute authored-canvas coordinate --
    centre-remapping it (like the default top-left anchor) would push it off
    the edge it's meant to hug. This is the exact bug that let
    kenney_logo (anchor: bottom-right, position: [-25,-25]) render partly
    off-screen at a smaller-than-authored window size."""
    window_transform = Transform(position=(0, 0), size=(1000, 500))
    ld = PanelLoader(PanelManager(), window_transform, AssetManager())
    ld.scale = 0.5
    ld.authored_size = (2000, 1000)

    obj_def = {"position": [-25, -25], "anchor": "bottom-right"}
    ld._scale_def(obj_def, window_parented=True)

    assert obj_def["position"] == [
        -12,
        -12,
    ]  # round(-25 * 0.5) == -12 (banker's rounding) -- plain magnitude scale


def test_scale_def_still_centre_remaps_the_default_top_left_anchor():
    """Sanity check that the fix above doesn't regress the common case: no
    explicit `anchor` key (defaults to top-left) still uses the centre-remap."""
    window_transform = Transform(position=(0, 0), size=(1000, 500))
    ld = PanelLoader(PanelManager(), window_transform, AssetManager())
    ld.scale = 1.0
    ld.authored_size = (2000, 1000)

    obj_def = {"position": [1200, 700]}  # no "anchor" key at all
    ld._scale_def(obj_def, window_parented=True)

    assert obj_def["position"] == [700, 450]


def test_scale_def_keeps_a_window_sized_overlay_at_the_window_origin():
    """A full-screen overlay (size: WINDOW, position [0, 0]) must cover the
    actual window. Centre-remapping its position for a canvas with a
    different aspect ratio than the authored one (here 16:10 vs 16:9)
    pushed it 60px down, leaving an uncovered strip along the top."""
    window_transform = Transform(position=(0, 0), size=(1920, 1200))
    ld = PanelLoader(PanelManager(), window_transform, AssetManager())
    ld.scale = 1.0
    ld.authored_size = (1920, 1080)

    obj_def = {"position": [0, 0], "size": "WINDOW"}
    ld._scale_def(obj_def, window_parented=True)

    assert obj_def["position"] == [0, 0]
    assert obj_def["size"] == "WINDOW"


# ── _scale_lengths / _scale_position ─────────────────────────────────────


def test_scale_lengths_scales_size_fonts_and_speed():
    obj_def = {"size": [10, 20], "font_size": 10, "text_size": 1, "speed": 3.0}
    PanelLoader._scale_lengths(obj_def, 1.5)
    assert obj_def == {"size": [15, 30], "font_size": 15, "text_size": 2, "speed": 4.5}


def test_scale_lengths_leaves_non_numeric_size_alone():
    obj_def = {"size": "WINDOW"}
    PanelLoader._scale_lengths(obj_def, 2.0)
    assert obj_def == {"size": "WINDOW"}


def test_scale_position_ignores_missing_position(loader):
    obj_def = {"size": [1, 1]}
    loader._scale_position(obj_def, 1.0, True, (100, 100))
    assert obj_def == {"size": [1, 1]}


def test_scale_position_scales_directly_when_not_window_parented(loader):
    obj_def = {"position": [10, "CENTER"]}
    loader._scale_position(obj_def, 2.0, False, (100, 100))
    assert obj_def["position"] == [20, "CENTER"]


# ── GameObject parent link ─────────────────────────────────────────────────


class _Drawn(GameObject):
    """A real GameObject that counts how often it is drawn."""

    def __init__(self, obj_def, parent):
        super().__init__()
        self.rect.set_parent(parent)
        self.draws = 0

    def draw(self, surface) -> None:
        if self.active:
            self.draws += 1


_PARENT_YAML = (
    "panels:\n  menu:\n    objects:\n      panel: {}\n      play: {parent: panel}\n"
)


@pytest.fixture
def game_object_loader(window_transform, assets) -> PanelLoader:
    ld = PanelLoader(PanelManager(), window_transform, assets)
    ld.register("object", _Drawn, default=True)
    return ld


def test_parent_links_the_game_object_parent(game_object_loader, tmp_path):
    game_object_loader.load(_write(tmp_path, _PARENT_YAML))
    menu = game_object_loader.panel_manager["menu"]
    assert menu["play"]._parent is menu["panel"]
    assert menu["play"] in menu["panel"]._children
    assert menu["panel"]._parent is None


def test_child_of_inactive_yaml_parent_is_inactive_and_not_drawn(
    game_object_loader, tmp_path
):
    game_object_loader.load(_write(tmp_path, _PARENT_YAML))
    menu = game_object_loader.panel_manager["menu"]
    menu["panel"].active = False

    assert not menu["play"].active
    dispatch_draw(menu.values(), pygame.Surface((1, 1)))
    assert menu["play"].draws == 0 == menu["panel"].draws

    menu["panel"].active = True
    dispatch_draw(menu.values(), pygame.Surface((1, 1)))
    assert menu["play"].draws == 1


# ── empty / null YAML entries ──────────────────────────────────────────────


def test_empty_object_entry_raises_naming_panel_and_object(loader, tmp_path):
    path = _write(tmp_path, "panels:\n  menu:\n    objects:\n      play:\n")
    with pytest.raises(ValueError, match="Object 'play' in panel 'menu'"):
        loader.load(path)


def test_empty_group_raises_naming_the_group(loader, tmp_path):
    path = _write(
        tmp_path,
        "groups:\n  shared:\npanels:\n  menu:\n    extends: [shared]\n",
    )
    with pytest.raises(ValueError, match="Group 'shared'"):
        loader.load(path)


def test_empty_states_raises_naming_panel_and_object(loader, tmp_path):
    path = _write(
        tmp_path,
        "panels:\n  menu:\n    objects:\n      play:\n        states:\n",
    )
    with pytest.raises(ValueError, match="Object 'play' in panel 'menu': 'states'"):
        loader.load(path)


@pytest.mark.parametrize("value", ["[]", "on"])
def test_non_mapping_states_raises(loader, tmp_path, value):
    path = _write(
        tmp_path,
        f"panels:\n  menu:\n    objects:\n      play: {{states: {value}}}\n",
    )
    with pytest.raises(ValueError, match="Object 'play' in panel 'menu': 'states'"):
        loader.load(path)


def test_empty_panel_raises_naming_the_panel(loader, tmp_path):
    path = _write(tmp_path, "panels:\n  menu:\n")
    with pytest.raises(ValueError, match="Panel 'menu'"):
        loader.load(path)


def test_empty_panel_objects_is_still_fine(loader, tmp_path):
    loader.load(_write(tmp_path, "panels:\n  menu:\n    objects:\n"))


def test_preprocess_that_rebinds_groups_is_honored(window_transform, assets, tmp_path):
    class Rebinding(PanelLoader):
        def _preprocess(self, data: dict) -> None:
            data["groups"] = {"shared": {"back": {}}}

    ld = Rebinding(PanelManager(), window_transform, assets)
    ld.register("object", _factory, default=True)
    ld.load(_write(tmp_path, "panels:\n  menu:\n    extends: [shared]\n"))
    assert "back" in ld.panel_manager["menu"]


def test_parent_that_is_not_a_game_object_raises(window_transform, assets, tmp_path):
    class Plain:
        rect = Transform()

    def plain_factory(obj_def, parent):
        return Plain()

    ld = PanelLoader(PanelManager(), window_transform, assets)
    ld.register("object", plain_factory, default=True)
    path = _write(
        tmp_path,
        "panels:\n  menu:\n    objects:\n      panel: {}\n      play: {parent: panel}\n",
    )
    with pytest.raises(TypeError, match="parent 'panel'"):
        ld.load(path)


def test_child_that_is_not_a_game_object_raises(window_transform, assets, tmp_path):
    def factory(obj_def, parent):
        if "marker" in obj_def:
            return object()
        return _Built(obj_def, parent)

    ld = PanelLoader(PanelManager(), window_transform, assets)
    ld.register("object", factory, default=True)
    path = _write(
        tmp_path,
        "panels:\n  menu:\n    objects:\n      panel: {}\n"
        "      play: {parent: panel, marker: 1}\n",
    )
    with pytest.raises(TypeError, match="Object 'play' in panel 'menu'"):
        ld.load(path)
    assert "play" not in ld.panel_manager["menu"]


def test_replaced_object_is_unlinked_from_its_parent(game_object_loader, tmp_path):
    # `play` comes from the group first, then the panel object replaces it.
    yaml_text = (
        "groups:\n  shared:\n    panel: {}\n    play: {parent: panel}\n"
        "panels:\n  menu:\n    extends: [shared]\n    objects:\n"
        "      play: {parent: panel}\n"
    )
    game_object_loader.load(_write(tmp_path, yaml_text))
    menu = game_object_loader.panel_manager["menu"]
    assert menu["panel"]._children == [menu["play"]]


@pytest.mark.parametrize("key", ["asset", "hover"])
def test_null_asset_key_raises_naming_panel_object_and_key(loader, tmp_path, key):
    path = _write(
        tmp_path,
        f"panels:\n  menu:\n    objects:\n      play: {{{key}: null}}\n",
    )
    with pytest.raises(ValueError, match=f"Object 'play' in panel 'menu'.*'{key}'"):
        loader.load(path)


def test_factory_value_error_names_panel_object_and_state(
    window_transform, assets, tmp_path
):
    from pygamine.panels.panel_factory import make_factory

    ld = PanelLoader(PanelManager(), window_transform, assets)
    ld.register("object", make_factory(assets), default=True)
    path = _write(
        tmp_path,
        "panels:\n  menu:\n    objects:\n      play:\n"
        "        position: [0, 0]\n        size: [10, 10]\n"
        "        states: {bought: }\n",
    )
    with pytest.raises(
        ValueError, match="Object 'play' in panel 'menu': State 'bought'"
    ):
        ld.load(path)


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
    from pygamine.panels.panel_loader import _parse_layout

    assert _parse_layout("g", {"start": [10, 20]}) == (True, 20, 10, 0)


def test_parse_layout_horizontal_returns_axes():
    from pygamine.panels.panel_loader import _parse_layout

    assert _parse_layout(
        "g", {"direction": "horizontal", "start": [10, 20], "spacing": 4}
    ) == (
        False,
        10,
        20,
        4,
    )


def test_parse_layout_rejects_bad_direction_start_and_non_numeric_main_axis():
    from pygamine.panels.panel_loader import _parse_layout

    with pytest.raises(ValueError, match="direction"):
        _parse_layout("g", {"direction": "diagonal", "start": [0, 0]})
    with pytest.raises(ValueError, match="start must be"):
        _parse_layout("g", {"start": [0]})
    with pytest.raises(ValueError, match="numeric"):
        _parse_layout("g", {"start": [0, "CENTER"]})


def test_place_children_offsets_along_main_axis_and_inherits_parent():
    from pygamine.panels.panel_loader import _Layout, _place_children

    out: dict = {}
    obj_def = {"parent": "p", "objects": {"a": {}, "b": {}}}
    _place_children("g", obj_def, _Layout(True, 100, 5, 50), out)
    assert out["a"] == {"position": [5, 100], "parent": "p"}
    assert out["b"] == {"position": [5, 150], "parent": "p"}


def test_place_children_rejects_duplicate_names():
    from pygamine.panels.panel_loader import _Layout, _place_children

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
