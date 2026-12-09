from __future__ import annotations


def resolve_size(size, window_size) -> tuple:
    if size == "WINDOW":
        return tuple(window_size)
    if isinstance(size, list) and len(size) == 2:
        return tuple(size)
    raise ValueError(f"Invalid size: {size!r}")


# Normalized (x, y) reference point within parent and child rects.
# anchor_xy * size gives the pixel offset for both ends of the anchor relation.
ANCHORS = {
    "top-left": (0.0, 0.0),
    "top": (0.5, 0.0),
    "top-right": (1.0, 0.0),
    "left": (0.0, 0.5),
    "center": (0.5, 0.5),
    "right": (1.0, 0.5),
    "bottom-left": (0.0, 1.0),
    "bottom": (0.5, 1.0),
    "bottom-right": (1.0, 1.0),
}


class Anchorable:
    """Resolves a position spec relative to a named anchor point.

    With the default anchor ('top-left') the 'CENTER' token is supported in
    either coordinate of the position spec and centers the child on that
    axis within the parent.
    When a non-default anchor is given, position is treated as a pixel
    offset from the parent's anchor point applied to the child's matching
    anchor point — e.g. anchor='bottom-right', position=[-25, -25] insets
    the child's bottom-right corner by 25px from the parent's bottom-right.
    """

    @staticmethod
    def resolve_pos(pos, parent_size, obj_size, anchor: str = "top-left") -> tuple:
        x, y = pos
        if anchor == "top-left":
            if x == "CENTER":
                x = (parent_size[0] - obj_size[0]) / 2
            if y == "CENTER":
                y = (parent_size[1] - obj_size[1]) / 2
            return (x, y)
        if anchor not in ANCHORS:
            raise ValueError(
                f"Unknown anchor {anchor!r}; expected one of {sorted(ANCHORS)}"
            )
        ax, ay = ANCHORS[anchor]
        return (
            x + parent_size[0] * ax - obj_size[0] * ax,
            y + parent_size[1] * ay - obj_size[1] * ay,
        )
