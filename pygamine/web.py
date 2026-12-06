"""The browser side of the web build (pygbag, `sys.platform == "emscripten"`).

Everything that touches the browser lives here, so a game asks `is_web()` and
calls these functions, and tests replace them (or pygbag's `platform.window`)
with fakes. On desktop only `is_web()` is ever meant to be called.

`Application` already uses this module: on the web, F11 asks the browser for
fullscreen (`set_fullscreen()`) instead of cycling window modes.

Fullscreen is asynchronous in a browser: `set_fullscreen()` only *requests* it,
and `is_fullscreen()` turns true (or never does, if the browser refuses) a
frame or more later. `Application` keeps the requested state until
`is_fullscreen()` confirms it, `take_fullscreen_change()` reports that the browser
changed state, or `take_fullscreen_failure()` reports a refusal. Call
`watch_fullscreen()` once at startup (`Application` does) before any of these.
"""

from __future__ import annotations

import sys
from typing import Any


def is_web() -> bool:
    """True in the browser build. Read at call time (not import time) so a test
    can pretend to be the browser by patching `sys.platform`."""
    return sys.platform == "emscripten"


# Whether the page's private-window notice was shown already: one per page
# load, however many Applications are created in it.
_private_window_notice_shown = False


def private_window_notice_shown() -> bool:
    """True once `mark_private_window_notice_shown()` ran in this page load."""
    return _private_window_notice_shown


def mark_private_window_notice_shown() -> None:
    """Records that the private-window notice was shown (once per page load)."""
    global _private_window_notice_shown
    _private_window_notice_shown = True


# The localStorage key `storage_available()` writes and removes again.
_PROBE_KEY = "pygamine-probe"


def _window() -> Any:
    """pygbag's `platform.window`: the browser's JavaScript `window`."""
    import platform

    # pygbag's platform module adds `window`; the standard library's has none.
    return platform.window  # type: ignore[attr-defined]


def storage_available() -> bool:
    """True when the browser lets the page keep data in localStorage. In a blocked
    (private or sandboxed) frame `SaveStore` quietly falls back to memory, so
    nothing it saves survives a reload; this is the one probe that tells.
    False outside the browser (there is no `platform.window` to ask)."""
    try:
        storage = _window().localStorage
        storage.setItem(_PROBE_KEY, "1")
        storage.removeItem(_PROBE_KEY)
    except Exception:  # JS errors surface as arbitrary exception types
        return False
    return True


# The page flag and console line `announce_running()` sets: the "game is up" signal
# that `pygamine.devtools.web_smoke` waits for (ADR 0012).
RUNNING_FLAG = "pygamineRunning"
RUNNING_LINE = "pygamine: running"


def announce_running() -> None:
    """Tells the page the game ran its first frame: sets `window.pygamineRunning`
    to true and prints `pygamine: running` to the console. `Application` calls it
    once, after the first frame of `run_async()`; the browser smoke test
    (`pygamine.devtools.web_smoke`) waits for that flag."""
    setattr(_window(), RUNNING_FLAG, True)
    print(RUNNING_LINE)


def open_in_new_tab(url: str) -> None:
    """Opens `url` in a new browser tab. Needs a click or key press (a button
    press is one), or the browser's pop-up blocker refuses."""
    _window().open(url, "_blank")


def is_fullscreen() -> bool:
    """True while the page is in the browser's fullscreen mode."""
    return _window().document.fullscreenElement is not None


# The page script for fullscreen. A page script (not Python calling the DOM
# directly) so that a refused request, which the browser reports as a rejected
# Promise, is caught in the page (no unhandled rejection) and recorded for
# `take_fullscreen_failure()`, and so that `fullscreenchange` is latched even in
# frames the game does not run (a hidden tab). It also stops the browser's own F11
# handling (`preventDefault` on the keydown, in the capture phase; the game still
# sees the key): without it F11 would toggle the browser's native fullscreen
# behind the game's back, and the game's idea of the state would go out of sync.
# F1 (the debug panel) gets the same treatment: the browser would open its own
# help page over the game.
# It must be installed before the first F11, hence `watch_fullscreen()` at startup.
_FULLSCREEN_JS = """
if (!window.pygamineFullscreen) {
  window.pygamineFullscreen = {failed: false, changed: false};
  document.addEventListener("fullscreenchange", function () {
    window.pygamineFullscreen.changed = true;
  });
  window.pygamineSetFullscreen = function (on) {
    var failed = function () { window.pygamineFullscreen.failed = true; };
    window.pygamineFullscreen.failed = false;
    window.pygamineFullscreen.changed = false;
    try {
      var result = null;
      if (on && !document.fullscreenElement) {
        result = document.documentElement.requestFullscreen();
      } else if (!on && document.fullscreenElement) {
        result = document.exitFullscreen();
      }
      if (result && result.catch) { result.catch(failed); }
    } catch (error) { failed(); }
  };
  window.addEventListener("keydown", function (event) {
    if (event.key === "F11" || event.key === "F1") { event.preventDefault(); }
  }, true);
}
"""


def watch_fullscreen() -> None:
    """Installs the fullscreen page script (once; repeated calls change
    nothing): it blocks the browser's own F11 and F1 (help) handling, catches refused
    requests and latches fullscreen changes. Run it at startup, before the
    first key press, or the first F11 would reach the browser too."""
    _window().eval(_FULLSCREEN_JS)


def set_fullscreen(on: bool) -> None:
    """Asks the browser to enter (`on`) or leave fullscreen. It is a request:
    the state changes later, so poll `is_fullscreen()`,
    `take_fullscreen_change()` and `take_fullscreen_failure()`. Each request
    starts with both of those cleared. The browser only allows it from a click
    or key press (F11 or a button press is one). Asking for the state the page
    is already in does nothing. `watch_fullscreen()` must have run."""
    window = _window()
    assert hasattr(window, "pygamineSetFullscreen"), (
        "watch_fullscreen() must run before set_fullscreen()"
    )
    window.pygamineSetFullscreen(on)


def toggle_fullscreen() -> None:
    """Requests the opposite of the current fullscreen state; see
    `set_fullscreen()`."""
    set_fullscreen(not is_fullscreen())


def take_fullscreen_failure() -> bool:
    """True if the browser refused a fullscreen request since the last call
    (a rejected Promise, or an exception); clears that record."""
    state = getattr(_window(), "pygamineFullscreen", None)
    assert state is not None, (
        "watch_fullscreen() must run before take_fullscreen_failure()"
    )
    failed = bool(state.failed)
    state.failed = False
    return failed


def take_fullscreen_change() -> bool:
    """True if the browser's fullscreen state changed (entered or left, for
    any reason: our request, the Esc key, a tab switch) since the last request
    or call; clears that record."""
    state = getattr(_window(), "pygamineFullscreen", None)
    assert state is not None, (
        "watch_fullscreen() must run before take_fullscreen_change()"
    )
    changed = bool(state.changed)
    state.changed = False
    return changed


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


def canvas_display_ratio() -> float:
    """How large the game canvas is drawn in the page, relative to its own
    pixel size: displayed CSS size / canvas size. 1.0 when the page shows it
    at its internal size, 0.5 for a 1920 px canvas in a 960 px wide embed, 1.0
    again in fullscreen on a 1920 px wide screen. A hardware cursor image is in
    CSS pixels, so `Mouse` multiplies its scale by this to keep the cursor the
    same size relative to the game. Width and height ratios are both read and
    the smaller one is returned, so a cursor is never stretched when the page
    scales the canvas unevenly or letterboxes it. 1.0 when the canvas or its
    size can't be read (a hidden canvas has a zero size)."""
    try:
        canvas = _window().canvas
        rect = canvas.getBoundingClientRect()
        ratio_x = float(rect.width) / float(canvas.width)
        ratio_y = float(rect.height) / float(canvas.height)
    except Exception:  # JS errors surface as arbitrary exception types
        return 1.0
    ratio = min(ratio_x, ratio_y)
    return ratio if ratio > 0 else 1.0
