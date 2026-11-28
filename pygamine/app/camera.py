from __future__ import annotations

import math
from typing import Protocol, runtime_checkable

import pygame
from pygame.math import Vector2

from pygamine.assets.image import scale_by
from pygamine.util.blend import ALPHA_BLIT

EDGE_SCROLL_ZONE = 30
CAMERA_SPEED = 10
DRAG_THRESHOLD = 6
DRAG_SENSITIVITY = 1.0
ZOOM_STEP = 0.10
ZOOM_MIN = 0.5
ZOOM_MAX = 2.0


@runtime_checkable
class Drawable(Protocol):
    """What Camera.draw() needs from an entity -- deliberately just this,
    so Camera never has to know about ECS components, rotation state, or
    any other entity-specific concept. GameObject already satisfies this
    via its own `.image` property (see ecs/game_object.py, which resolves
    to the attached SpriteRenderer2D's image by default); an entity that
    switches between multiple images (e.g. a rotated variant of its base
    sprite) overrides that property itself instead of Camera guessing via
    getattr(entity, 'is_rotated', False) the way this used to work."""

    rect: pygame.Rect
    image: pygame.Surface


class Camera:
    def __init__(
        self,
        rect,
        map_width=None,
        map_height=None,
        scroll_rect=None,
        *,
        edge_scroll_zone: int = EDGE_SCROLL_ZONE,
        speed: int = CAMERA_SPEED,
        zoom_step: float = ZOOM_STEP,
        zoom_min: float = ZOOM_MIN,
        zoom_max: float = ZOOM_MAX,
    ) -> None:
        self.rect = rect
        self.scroll_rect = scroll_rect or rect
        self._offset = Vector2(0.0, 0.0)
        self.scale = 1.0
        self._map_width = map_width or rect.width
        self._map_height = map_height or rect.height

        self._edge_scroll_zone = edge_scroll_zone
        self._speed = 0.0
        self.speed = speed
        self._zoom_step = zoom_step
        self._zoom_min = zoom_min
        self._zoom_max = zoom_max

        self._edge_scroll_enabled = True
        self._drag_pan_enabled = False
        self._drag_sensitivity = DRAG_SENSITIVITY
        self._right_press_pos: tuple[float, float] | None = None
        self._drag_last_pos: tuple[float, float] | None = None
        self._last_release_was_drag = False

    # ── pan settings ──────────────────────────────────────────────────────────

    @property
    def edge_scroll_enabled(self) -> bool:
        """Whether the mouse near the scroll_rect edges scrolls the map
        (default True)."""
        return self._edge_scroll_enabled

    @edge_scroll_enabled.setter
    def edge_scroll_enabled(self, value: bool) -> None:
        self._edge_scroll_enabled = bool(value)

    @property
    def speed(self) -> float:
        """Edge-scroll speed in px per frame (constructor `speed`, default
        CAMERA_SPEED). Must not be negative."""
        return self._speed

    @speed.setter
    def speed(self, value: float) -> None:
        if not value >= 0:
            raise ValueError(f"speed must not be negative, got {value}")
        self._speed = value

    @property
    def drag_pan_enabled(self) -> bool:
        """Whether holding the right button and dragging pans the map
        (default False; games turn it on). Turning it off ends a drag in
        progress."""
        return self._drag_pan_enabled

    @drag_pan_enabled.setter
    def drag_pan_enabled(self, value: bool) -> None:
        self._drag_pan_enabled = bool(value)
        if not self._drag_pan_enabled:
            self._end_drag()

    @property
    def drag_pan_sensitivity(self) -> float:
        """Drag pan factor (default DRAG_SENSITIVITY, 1.0): the map moves
        this many screen px per px the cursor moves, so at 1.0 the world
        point grabbed stays under the cursor at any zoom. Must be positive."""
        return self._drag_sensitivity

    @drag_pan_sensitivity.setter
    def drag_pan_sensitivity(self, value: float) -> None:
        if not value > 0:
            raise ValueError(f"drag_pan_sensitivity must be positive, got {value}")
        self._drag_sensitivity = value

    @property
    def is_dragging(self) -> bool:
        """True while a right-button drag is panning the map (the button
        is held and the cursor has moved past DRAG_THRESHOLD)."""
        return self._drag_last_pos is not None

    @property
    def last_right_release_was_drag(self) -> bool:
        """Whether the most recent right-button release ended a drag. Read
        it when handling that release, so a plain right-click (False) can
        keep its own meaning in the game."""
        return self._last_release_was_drag

    # ── transforms ────────────────────────────────────────────────────────────

    def world_to_screen(self, world_pos) -> Vector2:
        return Vector2(
            self.rect.left + self._offset.x + world_pos[0] * self.scale,
            self.rect.top + self._offset.y + world_pos[1] * self.scale,
        )

    def screen_to_world(self, screen_pos) -> Vector2:
        return Vector2(
            (screen_pos[0] - self.rect.left - self._offset.x) / self.scale,
            (screen_pos[1] - self.rect.top - self._offset.y) / self.scale,
        )

    def scale_image(self, image: pygame.Surface) -> pygame.Surface:
        return image if abs(self.scale - 1.0) < 1e-6 else scale_by(image, self.scale)

    def scaled(self, world_length: float) -> float:
        return world_length * self.scale

    # ── drawing ───────────────────────────────────────────────────────────────

    def draw(self, surface: pygame.Surface, entity: Drawable) -> None:
        scaled = self.scale_image(entity.image)
        center = self.world_to_screen(entity.rect.center)
        rect = scaled.get_rect(center=(int(center.x), int(center.y)))
        surface.blit(scaled, rect, special_flags=ALPHA_BLIT)

    # ── input ─────────────────────────────────────────────────────────────────

    def handle_event(self, event, mouse_pos) -> None:
        """Zoom on the mouse wheel over the viewport; with drag panning on,
        pan while the right button is held and dragged. `mouse_pos` is the
        cursor in screen coordinates. A drag starts once the cursor is
        DRAG_THRESHOLD px (straight-line) or more from where the button went
        down (inside the viewport) and follows the cursor from that press
        point.

        If the right-button release never reaches this method (a panel
        swallowed it, the cursor was released outside the window, focus was
        lost), the press or drag ends on the next mouse motion that reports
        the button up, or on window focus loss. Such an implicit end leaves
        `last_right_release_was_drag` unchanged."""
        if event.type == pygame.MOUSEWHEEL and self._inside_viewport(mouse_pos):
            self._zoom_at(mouse_pos, self.scale * (1.0 + self._zoom_step * event.y))
        else:
            self._handle_drag_event(event, mouse_pos)

    def center_on(self, world_pos) -> None:
        """Scroll so `world_pos` sits at the viewport centre, as far as the
        map edges allow (the offset is clamped like any other scroll)."""
        self._offset.x = self.rect.width / 2 - world_pos[0] * self.scale
        self._offset.y = self.rect.height / 2 - world_pos[1] * self.scale
        self._clamp_offset()

    def update_with_mouse(self, mouse_pos, frames: float = 1.0) -> None:
        """Edge-scroll by `speed` px per frame. `frames` is how many frames'
        worth of motion this call covers -- pass elapsed_ms / frame_ms to
        keep the scroll rate independent of the actual frame rate."""
        if not self._edge_scroll_enabled or self.is_dragging:
            return
        if not self.scroll_rect.collidepoint(mouse_pos):
            return
        dx, dy = self._edge_scroll_delta(mouse_pos, self._speed * frames)
        if dx or dy:
            self._offset.x += dx
            self._offset.y += dy
            self._clamp_offset()

    # ── internals ─────────────────────────────────────────────────────────────

    def _handle_drag_event(self, event, mouse_pos) -> None:
        if event.type == pygame.MOUSEBUTTONUP and event.button == 3:
            self._last_release_was_drag = self.is_dragging
            self._end_drag()
        elif event.type == pygame.WINDOWFOCUSLOST:
            self._end_drag()
        elif not self._drag_pan_enabled:
            return
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 3:
            self._end_drag()
            if self._inside_viewport(mouse_pos):
                self._right_press_pos = (mouse_pos[0], mouse_pos[1])
        elif event.type == pygame.MOUSEMOTION:
            if not self._right_button_held(event):
                self._end_drag()
            self._drag_to(mouse_pos)

    @staticmethod
    def _right_button_held(event) -> bool:
        buttons = getattr(event, "buttons", None)
        if buttons is None:
            buttons = pygame.mouse.get_pressed()
        return bool(buttons[2])

    def _end_drag(self) -> None:
        self._right_press_pos = None
        self._drag_last_pos = None

    def _drag_to(self, pos) -> None:
        if self._drag_last_pos is None:
            press = self._right_press_pos
            if press is None:
                return
            if math.hypot(pos[0] - press[0], pos[1] - press[1]) < DRAG_THRESHOLD:
                return
            self._drag_last_pos = press
        last = self._drag_last_pos
        self._offset.x += (pos[0] - last[0]) * self._drag_sensitivity
        self._offset.y += (pos[1] - last[1]) * self._drag_sensitivity
        self._drag_last_pos = (pos[0], pos[1])
        self._clamp_offset()

    def _edge_scroll_delta(self, pos, step: float) -> tuple[float, float]:
        """The offset change for the mouse at `pos`: `step` px away from
        each scroll_rect edge it is within the edge zone of (0 on an axis
        it isn't near either edge of)."""
        mx, my = pos
        zone = self._edge_scroll_zone
        dx = dy = 0.0
        if mx > self.scroll_rect.right - zone:
            dx = -step
        if mx < self.scroll_rect.left + zone:
            dx = +step
        if my > self.scroll_rect.bottom - zone:
            dy = -step
        if my < self.scroll_rect.top + zone:
            dy = +step
        return dx, dy

    def _inside_viewport(self, screen_pos) -> bool:
        return self.rect.collidepoint(screen_pos)

    def _zoom_at(self, screen_pos, target_scale: float) -> None:
        fit_floor = max(
            self.rect.width / self._map_width, self.rect.height / self._map_height
        )
        floor = max(self._zoom_min, fit_floor)
        new_scale = max(floor, min(self._zoom_max, target_scale))
        if new_scale == self.scale:
            return
        world_under_cursor = self.screen_to_world(screen_pos)
        self.scale = new_scale
        self._offset.x = (
            screen_pos[0] - self.rect.left - world_under_cursor.x * new_scale
        )
        self._offset.y = (
            screen_pos[1] - self.rect.top - world_under_cursor.y * new_scale
        )
        self._clamp_offset()

    def _clamp_offset(self) -> None:
        scaled_w = self._map_width * self.scale
        scaled_h = self._map_height * self.scale
        min_x = min(0, self.rect.width - scaled_w)
        min_y = min(0, self.rect.height - scaled_h)
        self._offset.x = max(min_x, min(0, self._offset.x))
        self._offset.y = max(min_y, min(0, self._offset.y))

    def info(self) -> tuple[str, dict]:
        return "Camera Info:", {
            "offset": (round(self._offset.x, 1), round(self._offset.y, 1)),
            "scale": round(self.scale, 2),
        }
