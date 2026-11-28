from __future__ import annotations

from typing import Any, NamedTuple, override

from pygamine.panels.panel_loader import PanelLoader, require_mapping


def _resolve_extends(data: dict, templates: dict) -> None:
    resolved: dict[str, dict] = {}
    for group_name, group_def in (data.get("groups", {}) or {}).items():
        _apply_templates(f"group '{group_name}'", group_def, templates, resolved)

    for tab, panel_def in (data.get("panels", {}) or {}).items():
        _apply_templates(
            f"panel '{tab}'", panel_def.get("objects") or {}, templates, resolved
        )


def _expand_layouts(data: dict) -> None:
    for group_def in (data.get("groups", {}) or {}).values():
        _expand_in(group_def)

    for panel_def in (data.get("panels", {}) or {}).values():
        objects = panel_def.get("objects")
        if objects:
            _expand_in(objects)


class _Layout(NamedTuple):
    """A validated layout block."""

    main_axis_is_y: bool
    main_val: int | float
    cross_val: Any  # may be a non-numeric value such as "CENTER"
    spacing: int | float


def _parse_layout(name: str, layout: dict) -> _Layout:
    """Validates one layout block and resolves its axes."""
    direction = layout.get("direction", "vertical")
    if direction not in ("vertical", "horizontal"):
        raise ValueError(
            f"layout group '{name}': direction must be 'vertical' or "
            f"'horizontal', got {direction!r}"
        )
    start = layout.get("start")
    if not isinstance(start, list) or len(start) != 2:
        raise ValueError(f"layout group '{name}': layout.start must be [x, y]")

    sx, sy = start
    main_axis_is_y = direction == "vertical"
    main_val = sy if main_axis_is_y else sx
    cross_val = sx if main_axis_is_y else sy
    if not isinstance(main_val, (int, float)):
        raise ValueError(
            f"layout group '{name}': main-axis start "
            f"({'y' if main_axis_is_y else 'x'}) must be numeric for "
            f"{direction} layout, got {main_val!r}"
        )
    return _Layout(main_axis_is_y, main_val, cross_val, layout.get("spacing", 0))


def _place_children(
    name: str,
    obj_def: dict,
    layout: _Layout,
    new_entries: dict,
) -> None:
    """Validates the children of a layout group and adds them, positioned, to
    `new_entries`."""
    children = obj_def.get("objects") or {}
    group_parent = obj_def.get("parent")
    for i, (child_name, child_def) in enumerate(children.items()):
        if not isinstance(child_def, dict):
            raise ValueError(
                f"layout group '{name}' child '{child_name}' must be a mapping"
            )
        if "layout" in child_def:
            raise ValueError(
                f"layout group '{name}' child '{child_name}' may not "
                f"itself be a layout group (nesting not supported)"
            )
        child = dict(child_def)
        offset = i * layout.spacing
        main = layout.main_val + offset
        if layout.main_axis_is_y:
            child["position"] = [layout.cross_val, main]
        else:
            child["position"] = [main, layout.cross_val]
        if group_parent is not None:
            child["parent"] = group_parent
        if child_name in new_entries:
            raise KeyError(
                f"duplicate object name '{child_name}' produced by "
                f"layout group '{name}'"
            )
        new_entries[child_name] = child


def _expand_in(objects: dict) -> None:
    new_entries: dict = {}
    for name, obj_def in objects.items():
        if not isinstance(obj_def, dict) or "layout" not in obj_def:
            new_entries[name] = obj_def
            continue

        parsed = _parse_layout(name, obj_def["layout"] or {})
        _place_children(name, obj_def, parsed, new_entries)

    objects.clear()
    objects.update(new_entries)


def _resolve_chain(
    name: str, base_name: str, templates: dict, resolved: dict[str, dict]
) -> dict:
    """Return template `base_name` with its own ``extends`` chain merged in.

    Merges grandparent -> parent, each level's keys winning over the one below
    (a shallow merge per level, like an object over its template). `name` is
    the object that started the lookup, for error messages. Results are cached
    in `resolved`.
    """
    if not isinstance(base_name, str):
        raise TypeError(f"Object '{name}' has a non-string 'extends': {base_name!r}")
    chain: list[str] = []
    current = base_name
    while current not in resolved:
        if current in chain:
            raise ValueError(
                f"Template cycle for object '{name}': "
                f"{' -> '.join([*chain[chain.index(current) :], current])}"
            )
        if current not in templates:
            via = " -> ".join(chain) if chain else "(object)"
            raise KeyError(
                f"Object '{name}' extends unknown template '{current}' "
                f"(chain: {via} -> {current}). Available: {list(templates)}"
            )
        chain.append(current)
        parent = templates[current].get("extends")
        if parent is None:
            break
        if not isinstance(parent, str):
            raise TypeError(
                f"Template '{current}' has a non-string 'extends': {parent!r}"
            )
        current = parent
    # Merge from the root of the chain down to the template itself.
    merged: dict = resolved[current] if current in resolved else {}
    for template_name in reversed(chain):
        merged = {**merged, **templates[template_name]}
        merged.pop("extends", None)
        resolved[template_name] = merged
    return resolved[base_name]


def _apply_templates(
    owner: str, objects: dict, templates: dict, resolved: dict[str, dict]
) -> None:
    """`owner` names the group or panel for error messages."""
    for name, obj_def in objects.items():
        require_mapping(f"Object '{name}' in {owner}", obj_def)
        base_name = obj_def.get("extends")
        if base_name is None:
            continue
        base = _resolve_chain(name, base_name, templates, resolved)
        merged = {**base, **obj_def}
        del merged["extends"]
        objects[name] = merged


class PanelLoaderExt(PanelLoader):
    """PanelLoader extended with object-level template inheritance.

    Adds an ``object_templates`` top-level section to the YAML.  Any object
    (in groups or panels) can write ``extends: <template_name>`` and its
    properties will be merged on top of the template — object keys always win.
    A template may itself ``extends`` another template (any depth): the chain is
    merged grandparent -> parent -> object, each level's keys winning, one level
    at a time (a key such as ``hover`` is replaced whole, not merged deeper).
    A cycle raises ``ValueError``; an unknown template name raises ``KeyError``; a non-string ``extends`` raises ``TypeError``.

    Example YAML
    ------------
    object_templates:
      menu_btn:
        size: [960, 96]
        nine_slice: 8
      menu_btn_red:
        extends: menu_btn        # chained: also inherits size + nine_slice
        asset: red_button

    panels:
      main_menu:
        objects:
          play:
            extends: menu_btn        # inherits size + nine_slice
            position: [CENTER, 300]  # own keys override / extend the template
            asset: btn_play
            hover: btn_play_hover
    """

    @override
    def _preprocess(self, data: dict) -> None:
        templates = data.pop("object_templates", {}) or {}
        for template_name, template in templates.items():
            require_mapping(f"Template '{template_name}'", template)
        _expand_layouts(data)
        if templates:
            _resolve_extends(data, templates)
