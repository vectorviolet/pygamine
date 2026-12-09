from __future__ import annotations

from typing import Any

import pygame


class MouseInteractive:
    """Adds is_mouse_over and is_clicked behavior.

    `self.rect` is expected to already be in absolute coordinates -- a
    Transform's `set_position()` bakes its parent's offset in at
    position-set time, so no separate parent-relative adjustment is needed
    here (or possible: pygame.Rect doesn't support Rect + Rect anyway).
    """

    # `rect` may be a plain pygame.Rect or a Transform (which subclasses pygame.Rect
    # but adds extra methods). Declared as Any to allow either in subclasses.
    rect: Any
    visible: bool = True

    # Press-tracking instance state
    _pressed: bool = False

    def is_mouse_over(self, mouse_pos) -> bool:
        return (
            mouse_pos is not None and self.rect.collidepoint(mouse_pos) and self.visible
        )

    def is_clicked(self, event, mouse_pos) -> bool:
        """Returns True: mouse was pressed AND released over this object."""
        if not self.visible:
            self._pressed = False
            return False

        if event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 1 and self.is_mouse_over(mouse_pos):
                self._pressed = True
            return False

        if event.type == pygame.MOUSEBUTTONUP:
            was_pressed = self._pressed
            self._pressed = False  # always reset
            return was_pressed and event.button == 1 and self.is_mouse_over(mouse_pos)

        return False
