"""The browser side of the web build (pygbag, `sys.platform == "emscripten"`).

Everything that touches the browser lives here, so a game asks `is_web()` and
calls these functions, and tests replace them (or pygbag's `platform.window`)
with fakes. On desktop only `is_web()` is ever meant to be called.

`Application` already uses this module: on the web, F11 toggles the browser's
fullscreen (`toggle_fullscreen()`) instead of cycling window modes.
"""

from __future__ import annotations

import sys
from typing import Any


def is_web() -> bool:
    """True in the browser build. Read at call time (not import time) so a test
    can pretend to be the browser by patching `sys.platform`."""
    return sys.platform == "emscripten"


def _window() -> Any:
    """pygbag's `platform.window`: the browser's JavaScript `window`."""
    import platform

    # pygbag's platform module adds `window`; the standard library's has none.
    return platform.window  # type: ignore[attr-defined]


def open_in_new_tab(url: str) -> None:
    """Opens `url` in a new browser tab. Needs a click or key press (a button
    press is one), or the browser's pop-up blocker refuses."""
    _window().open(url, "_blank")


def is_fullscreen() -> bool:
    """True while the page is in the browser's fullscreen mode."""
    return _window().document.fullscreenElement is not None


def toggle_fullscreen() -> None:
    """Enters the browser's fullscreen mode, or leaves it. The browser only
    allows this from a click or key press (F11 or a button press is one)."""
    window = _window()
    if window.document.fullscreenElement is not None:
        window.document.exitFullscreen()
    else:
        window.document.documentElement.requestFullscreen()


# The page script that watches the browser's focus. It runs in the page (via
# `eval`) instead of handing pygbag a Python callback: a page script keeps
# working while the game isn't running frames (a hidden tab gets none), so the
# loss is still recorded when the player comes back, and it needs no
# proxy-object lifetime handling. The game polls the latch once per frame.
# `visibilitychange` covers tab switches, `blur` covers other windows; the
# browser's own fullscreen (F11) fires neither.
_FOCUS_WATCHER_JS = """
if (!window.pygamineFocus) {
  window.pygamineFocus = {lost: false};
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) { window.pygamineFocus.lost = true; }
  });
  window.addEventListener("blur", function () {
    window.pygamineFocus.lost = true;
  });
}
"""


def watch_focus() -> None:
    """Starts recording focus losses (once; repeated calls change nothing)."""
    _window().eval(_FOCUS_WATCHER_JS)


def take_focus_loss() -> bool:
    """True if the page lost focus (tab hidden or window blurred) since the
    last call, even if it has the focus again by now; clears that record.
    `watch_focus()` must have run."""
    state = getattr(_window(), "pygamineFocus", None)
    assert state is not None, "watch_focus() must run before take_focus_loss()"
    lost = bool(state.lost)
    state.lost = False
    return lost


def is_page_focused() -> bool:
    """True while the page is visible and its window has the focus."""
    document = _window().document
    return not document.hidden and bool(document.hasFocus())
