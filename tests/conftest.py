"""Shared pytest setup and fixtures for the test suite."""

from __future__ import annotations

import os
import platform
import socket
import sys
import types

# Several modules call pygame.init() (e.g. SpatialGrid's Rect-based tests
# construct pygame objects); the dummy SDL video driver lets that run headless
# (e.g. in CI) without opening a real window. Must be set before pygame is
# imported anywhere.
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
# Application.init_pygame() also calls mixer.init(); dummy audio avoids
# probing for a real sound device on headless CI runners.
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

# Make the helper module in this directory importable as `import _util`.
sys.path.insert(0, os.path.dirname(__file__))

import pygame
import pytest

# GameObject.invoke/_tick_scheduled and Animator both call pygame.time.get_ticks(),
# which works pre-init (returns 0) but only actually advances once pygame is
# initialized. Tests that need controlled timing monkeypatch get_ticks anyway,
# but this keeps ticks meaningful in any test that reads real time.
pygame.init()


@pytest.fixture
def fake_ticks(monkeypatch) -> dict[str, int]:
    """A controllable stand-in for pygame.time.get_ticks().

    Returns a dict; set fake_ticks["t"] = <ms> to move the clock without
    real sleeps, for deterministic tests of invoke/invoke_repeating/Animator.
    """
    state = {"t": 0}
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: state["t"])
    return state


@pytest.fixture
def free_port() -> int:
    """A currently-free TCP port on loopback.

    We bind to port 0 (OS picks a free one), read it back, then release it so
    the test's server can bind it. Using ephemeral ports means tests never
    collide and there is no hardcoded port to clash with a running game.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class FakeDocument:
    """The page's `document`: fullscreen, visibility and focus."""

    def __init__(self) -> None:
        self.fullscreenElement: object | None = None
        self.enter_calls = 0
        self.exit_calls = 0
        self.documentElement = self
        self.hidden = False
        self.focused = True

    def hasFocus(self) -> bool:  # noqa: N802
        return self.focused

    def requestFullscreen(self) -> None:  # noqa: N802
        self.enter_calls += 1
        self.fullscreenElement = object()

    def exitFullscreen(self) -> None:  # noqa: N802
        self.exit_calls += 1
        self.fullscreenElement = None


class FakeStorage:
    """The page's `localStorage`; `blocked` makes it throw like a sandboxed frame."""

    def __init__(self) -> None:
        self.items: dict[str, str] = {}
        self.blocked = False

    def setItem(self, key: str, value: str) -> None:
        if self.blocked:
            raise RuntimeError("SecurityError")
        self.items[key] = value

    def removeItem(self, key: str) -> None:
        self.items.pop(key, None)


class FakeWindow:
    """pygbag's `platform.window`, recording what the game asks of the page."""

    def __init__(self) -> None:
        self.document = FakeDocument()
        self.localStorage = FakeStorage()
        self.opened: list[tuple[str, str]] = []
        self.evals: list[str] = []
        # Fullscreen requests (True = enter) the game made, and the ones the
        # browser has accepted but not applied yet (a real browser answers
        # later); see settle() and reject().
        self.fullscreen_requests: list[bool] = []
        self._queued: list[bool] = []

    def eval(self, script: str) -> None:
        # Stands in for the page scripts: they create the state the game polls,
        # once (the real scripts are guarded the same way).
        self.evals.append(script)
        if "pygamineFocus" in script and not hasattr(self, "pygamineFocus"):
            self.pygamineFocus = types.SimpleNamespace(lost=False)
        if "pygamineFullscreen" in script and not hasattr(self, "pygamineFullscreen"):
            self.pygamineFullscreen = types.SimpleNamespace(failed=False, changed=False)
            self.pygamineSetFullscreen = self._set_fullscreen

    def _set_fullscreen(self, on: bool) -> None:
        """The page script's function: starts a clean request; the browser
        applies it later."""
        self.pygamineFullscreen.failed = False
        self.pygamineFullscreen.changed = False
        self.fullscreen_requests.append(on)
        if on != (self.document.fullscreenElement is not None):
            self._queued.append(on)

    def settle(self) -> None:
        """The browser answers: every accepted request takes effect."""
        for on in self._queued:
            if on:
                self.document.requestFullscreen()
            else:
                self.document.exitFullscreen()
            self.pygamineFullscreen.changed = True  # the fullscreenchange event
        self._queued.clear()

    def leave_fullscreen(self) -> None:
        """The browser leaves fullscreen on its own (Esc, a tab switch)."""
        self.document.exitFullscreen()
        self.pygamineFullscreen.changed = True

    def reject(self) -> None:
        """The browser refuses the pending request (a rejected Promise)."""
        self._queued.clear()
        self.pygamineFullscreen.failed = True

    def lose_focus(self, *, back: bool = False) -> None:
        """What the page script records when the tab hides or the window blurs."""
        self.pygamineFocus.lost = True
        self.document.focused = back

    def open(self, url: str, target: str) -> None:
        self.opened.append((url, target))


@pytest.fixture
def browser(monkeypatch: pytest.MonkeyPatch) -> FakeWindow:
    """The page, with the process pretending to run in it."""
    window = FakeWindow()
    monkeypatch.setattr(platform, "window", window, raising=False)
    monkeypatch.setattr(sys, "platform", "emscripten")
    return window
