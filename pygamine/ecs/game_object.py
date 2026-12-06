from __future__ import annotations
from dataclasses import dataclass
from typing import Callable, TypeVar, cast
from pygamine.ecs.components.component import (
    DEFAULT_GAME_OBJECT_NAME,
    Behaviour,
    Component,
    describe,
)
from pygamine.ecs.components.transform import Transform
from pygamine.ecs.components.sprite_renderer2d import SpriteRenderer2D
import pygame

C = TypeVar("C", bound=Component)


@dataclass
class _ScheduledCall:
    callback: Callable
    fire_at: int  # pygame ms
    interval: int | None  # None = one-shot; else repeat interval in ms


class GameObject:
    def __init__(self, name: str = DEFAULT_GAME_OBJECT_NAME) -> None:
        self.name = name
        self._active: bool = True
        self._parent: GameObject | None = None
        self._children: list[GameObject] = []
        self._scheduled: list[_ScheduledCall] = []
        self.rect: Transform = Transform()
        self.rect.game_object = self
        self._components: dict[str, Component] = {"Transform": self.rect}
        self._image: pygame.Surface | None = None
        # Per method name: (behaviour or None, component) pairs for the
        # components that define it, built on first use and dropped whenever
        # the component set changes (see _invoke_component_method).
        self._dispatch_cache: dict[
            str, tuple[tuple[Behaviour | None, Component], ...]
        ] = {}

    # ── active / hierarchy ───────────────────────────────────────────────────

    @property
    def active(self) -> bool:
        if not self._active:
            return False
        return self._parent is None or self._parent.active

    @active.setter
    def active(self, value: bool) -> None:
        if self._active == value:
            return
        old_effective = self.active
        self._active = value
        new_effective = self.active
        if old_effective != new_effective:
            self._on_active_changed(new_effective)

    @property
    def children(self) -> tuple[GameObject, ...]:
        """The objects parented to this one (a snapshot; `set_parent()` changes it)."""
        return tuple(self._children)

    def set_parent(self, parent: GameObject | None) -> None:
        """Re-parents this object. If that changes whether it is effectively
        active (linked under an inactive parent, or out of one), its
        `on_enable`/`on_disable` and its children's fire, as for `active`."""
        old_effective = self.active
        if self._parent is not None:
            self._parent._children.remove(self)
        self._parent = parent
        if parent is not None:
            parent._children.append(self)
        new_effective = self.active
        if old_effective != new_effective:
            self._on_active_changed(new_effective)

    def on_enable(self) -> None: ...
    def on_disable(self) -> None: ...

    def _on_active_changed(self, is_active: bool) -> None:
        if is_active:
            self.on_enable()
        else:
            self.on_disable()
        self._invoke_component_method("on_enable" if is_active else "on_disable")
        for child in self._children:
            if child._active:  # self-disabled children are already inactive; skip
                child._on_active_changed(is_active)

    # ── invoke / invoke_repeating ─────────────────────────────────────────────

    def invoke(self, callback: Callable, delay: float) -> None:
        fire_at = pygame.time.get_ticks() + int(delay * 1000)
        self._scheduled.append(_ScheduledCall(callback, fire_at, None))

    def invoke_repeating(
        self, callback: Callable, delay: float, interval: float
    ) -> None:
        fire_at = pygame.time.get_ticks() + int(delay * 1000)
        self._scheduled.append(_ScheduledCall(callback, fire_at, int(interval * 1000)))

    def cancel_invoke(self, callback: Callable | None = None) -> None:
        if callback is None:
            self._scheduled.clear()
        else:
            self._scheduled = [s for s in self._scheduled if s.callback is not callback]

    def _tick_scheduled(self) -> None:
        if not self._scheduled:
            return
        now = pygame.time.get_ticks()
        remaining = []
        for call in self._scheduled:
            if now >= call.fire_at:
                call.callback()
                if call.interval is not None:
                    call.fire_at += call.interval
                    remaining.append(call)
            else:
                remaining.append(call)
        self._scheduled = remaining

    # ── component system ──────────────────────────────────────────────────────

    @property
    def game_object(self) -> GameObject:
        return self

    @game_object.setter
    def game_object(self, value) -> None: ...

    def add_component(self, component_type: Callable[..., C], **kwargs) -> C:
        component = component_type(**kwargs)
        component.game_object = self
        self._components[component_type.__name__] = component
        self._dispatch_cache.clear()
        if hasattr(component, "awake"):
            component.awake()
        return component

    def get_component(self, component_type: type[C]) -> C | None:
        return cast("C | None", self._components.get(component_type.__name__))

    def require_component(self, component_type: type[C]) -> C:
        """Like get_component(), but for a component this object must have:
        returns it typed as non-Optional, or raises LookupError naming this
        object and the missing component type."""
        component = self.get_component(component_type)
        if component is None:
            raise LookupError(
                f"{describe(self)} has no {component_type.__name__} component"
            )
        return component

    @property
    def image(self) -> pygame.Surface | None:
        """Default `Drawable.image` (see camera.py). Settable, backed by
        `_image` -- some entities manage their own image directly (e.g. one
        rendered straight from text, with no SpriteRenderer2D involved at
        all) and expect a plain `self.image = ...` assignment to just work,
        the way it always has; setting it here takes priority over the
        component. Falls back to whatever the attached SpriteRenderer2D is
        currently showing if `_image` was never explicitly set, or None
        with neither. Exists so Camera.draw() never has to know about
        components or rotation -- override this property (not Camera) for
        an entity that switches between multiple images, e.g. a rotated
        variant of its base sprite."""
        if self._image is not None:
            return self._image
        renderer = self.get_component(SpriteRenderer2D)
        return renderer.image if renderer is not None else None

    @image.setter
    def image(self, value: pygame.Surface | None) -> None:
        self._image = value

    def require_image(self) -> pygame.Surface:
        """`image`, typed as non-Optional: raises LookupError naming this
        object if it has no image yet (neither set directly nor through a
        SpriteRenderer2D)."""
        image = self.image
        if image is None:
            raise LookupError(f"{describe(self)} has no image yet")
        return image

    def handle_event(self, event: pygame.event.Event, mouse_position) -> None:
        if not self.active:
            return
        self._invoke_component_method("handle_event", event, mouse_position)

    def update(self) -> None:
        if not self.active:
            return
        self._tick_scheduled()
        self._invoke_component_method("update")

    def draw(self, surface: pygame.Surface) -> None:
        if not self.active:
            return
        self._invoke_component_method("draw", surface)

    def _invoke_component_method(self, method_name: str, *args, **kwargs) -> None:
        """Calls `method_name` on every component that has it, in the order the
        components were added, skipping disabled `Behaviour`s (`enabled` is read
        on every call).

        Which components have the method (and which are `Behaviour`s) is
        resolved once per method name and reused until `add_component()` changes
        the set, so a frame does no `isinstance` work and no lookups on
        components without the method. The method itself is looked up on every
        call, so replacing it later (on the class or the instance) is seen. A
        method added to a component that did not have it is seen only after the
        next `add_component()`. The list is a snapshot: a component added by a
        call takes part from the next dispatch on."""
        entries = self._dispatch_cache.get(method_name)
        if entries is None:
            entries = self._dispatch_cache[method_name] = tuple(
                (component if isinstance(component, Behaviour) else None, component)
                for component in self._components.values()
                if callable(getattr(component, method_name, None))
            )
        for behaviour, component in entries:
            if behaviour is None or behaviour.enabled:
                getattr(component, method_name)(*args, **kwargs)
