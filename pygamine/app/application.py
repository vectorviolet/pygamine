from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Generic, TypeVar, overload
import sys
import pygame
from pygame import mixer
from pygamine.app.display import (
    COMMON_RESOLUTIONS as COMMON_RESOLUTIONS,
    WINDOW_MARGIN as WINDOW_MARGIN,
    WINDOW_MODES,
    Display,
    WindowMode as WindowMode,
    center_window,
    fit_rect as fit_rect,
)
from pygamine.app import logs
from pygamine.app.debug import Debug, DebugObject, DebugPanel, FrameStats
from pygamine.app.pacing import FramePacer, validate_fps_limit
from pygamine.app.mouse import Mouse
from pygamine.app.splash_screen import SplashScreen
from pygamine import web
from pygamine.assets.version import game_version, pygamine_version
from pygamine.panels.panel_manager import PanelManager
from pygamine.app.mode_label import ModeLabel
from pygamine.app.version_label import VersionLabel
from pygamine.app.notice import (
    CRASH_NOTICE_KEY,
    CRASH_NOTICE_NO_BUTTON_KEY,
    CRASH_NOTICE_NO_BUTTON_TEXT,
    CRASH_NOTICE_TEXT,
    PRIVATE_WINDOW_KEY,
    PRIVATE_WINDOW_TEXT,
    BottomSlot,
    Notice,
)

_T = TypeVar("_T")

logger = logging.getLogger(__name__)

# How long a web fullscreen request may stay pending without the browser
# reporting anything, in ms.
WEB_REQUEST_TIMEOUT_MS = 2000


class _Forward(Generic[_T]):
    """Attribute of Application that lives on its Display. Keeps the
    attributes games read and write (display_surface, window, render_scale,
    ...) available on Application unchanged."""

    def __init__(self, name: str) -> None:
        self._name = name

    @overload
    def __get__(self, obj: None, owner: type) -> _Forward[_T]: ...
    @overload
    def __get__(self, obj: Application, owner: type) -> _T: ...
    def __get__(self, obj: Application | None, owner: type) -> _Forward[_T] | _T:
        if obj is None:
            return self
        return getattr(obj.display, self._name)

    def __set__(self, obj: Application, value: _T) -> None:
        setattr(obj.display, self._name, value)


class Application:
    """Game loop, input and events. The display stack (window modes,
    resolution, render scale, fixed aspect, present, mouse scaling) lives in
    `self.display` (a Display); every display method and attribute below
    forwards to it, so subclasses and games keep using Application directly."""

    # Web only: set once the first frame told the page the game runs.
    _running_announced = False

    # Cycle order for F11 / cycle_window_mode(); see display.WINDOW_MODES.
    WINDOW_MODES: tuple[WindowMode, ...] = WINDOW_MODES

    # The real OS window/screen surface, replaced on every mode switch.
    display_surface = _Forward[pygame.Surface]("display_surface")
    # The logical render target the game draws on, rebuilt on every resize.
    window = _Forward[pygame.Surface]("window")
    # Render density relative to the real display; see set_render_scale().
    render_scale = _Forward[float]("render_scale")
    # Lock the canvas to the constructor `size` and letterbox it; see Display.
    fixed_aspect = _Forward[bool]("fixed_aspect")
    mouse = _Forward[Mouse]("mouse")
    # The constructor's `size`: the default windowed size, and the fixed
    # design resolution under fixed_aspect.
    windowed_size = _Forward[tuple[int, int]]("windowed_size")
    windowed_width = _Forward[int]("windowed_width")
    windowed_height = _Forward[int]("windowed_height")
    # The desktop size, queried once at startup.
    fullscreen_size = _Forward[tuple[int, int]]("fullscreen_size")
    fullscreen_width = _Forward[int]("fullscreen_width")
    fullscreen_height = _Forward[int]("fullscreen_height")

    # F2: the object borders.
    _show_debug_borders = False
    # Created at the first F1 frame and the first panel text: nothing is built
    # or measured while F1 is off.
    _debug_panel: DebugPanel | None = None
    _debug_versions: str | None = None

    def __init__(
        self,
        size: tuple[int, int],
        title: str,
        fps: int,
        mouse=None,
        render_scale: float = 1.0,
        fixed_aspect: bool = False,
        private_window_notice: bool = True,
        window_icon: str | Path | None = None,
    ) -> None:
        """`window_icon`: an image file for the window and taskbar icon, set before the
        first window exists. A relative path resolves against the current working
        directory, so pass an absolute one, e.g. built with
        `pygamine.resource_path(...)`."""
        self._is_running = False
        # The frame cap in fps, 0 = no cap (set_fps_limit() changes it). Checked
        # like set_fps_limit() does, so fps_limit never reports a value the setter
        # would reject.
        self._fps = 0 if fps == 0 else validate_fps_limit(fps) or 0
        self._is_in_debug_mode = False  # F1: the info panels
        # The logical canvas size: starts as the constructor `size` and is
        # kept equal to the canvas by _on_canvas_resized() (the canvas is
        # dynamic, rebuilt to match whatever window size is actually chosen).
        self.size: tuple[int, int] = size
        # Set this (typically in a subclass's own __init__, once a display
        # surface exists for SplashScreen's own image loading) to have
        # run() show it automatically before the main loop starts. None
        # (the default) skips straight to the loop -- see show_splash().
        self.splash: SplashScreen | None = None

        self.init_pygame()
        # After the DPI call in init_pygame() and before the first set_mode()
        # (X11 and macOS only apply an icon set before then).
        if window_icon is not None and not web.is_web():
            self._set_window_icon(window_icon)
        # Pressed state of every key, refreshed each frame by _listen_inputs();
        # read here once so it exists before the first frame (e.g. during the
        # splash).
        self.keys = pygame.key.get_pressed()
        self.set_title(title)
        self._create_notices()
        # Web only, `private_window_notice=False` turns it off: the first frame
        # shows it (the game's language files are loaded by then), once per
        # page load even if a second Application is created.
        self._private_window_notice_due = private_window_notice and web.is_web()
        # Web only: the fullscreen state asked for and not yet settled by the
        # browser (None while nothing is pending), when it was asked (ms), and
        # whether the F11 handler wants the label when it settles.
        self._web_fullscreen_request: bool | None = None
        self._web_request_ms = 0
        self._label_on_settle = False
        if web.is_web():
            web.watch_fullscreen()  # before the first F11 reaches the browser
        # Before the Display: its first set_mode() fires on_canvas_resized(), where
        # a subclass may already read `fps` or `clock`.
        self._start_frame_clock()
        # Must run after pygame.init() and before the first set_mode() below
        # (Display queries the desktop size).
        self.display = Display(
            size,
            mouse if mouse is not None else Mouse(),
            self._on_canvas_resized,
            render_scale,
            fixed_aspect,
            self.WINDOW_MODES,
            # Looked up at call time, so a subclass override of a setter is
            # still what set_window_mode()/F11/cycle_resolution() run.
            {
                "fullscreen": lambda: self.set_fullscreen(),
                "borderless": lambda: self.set_borderless_fullscreen(),
                "windowed": lambda: self.set_windowed(),
            },
            lambda size: self.set_resolution(size),
            lambda mode: self.set_window_mode(mode),
        )
        # Sets display_surface and rebuilds self.window to match it (scaled by
        # render_scale). On the web straight on the Display: the browser only
        # goes fullscreen from a key press, so this is not a request.
        if web.is_web():
            self.display.set_fullscreen()
        else:
            self.set_fullscreen()
        self.center_window()

    def _start_frame_clock(self) -> None:
        # Not the pacing (FramePacer does that): games read clock.get_time().
        self.clock = pygame.time.Clock()
        self._pacer = FramePacer()
        # Frame times over the last second, for the F1 overlay.
        self.frame_stats = FrameStats()

    @staticmethod
    def init_pygame() -> None:
        Application._set_windows_dpi_aware()
        pygame.init()
        mixer.init()

    def _create_notices(self) -> None:
        # Set before the Display exists: the first set_fullscreen() below fires
        # on_canvas_resized(), where a subclass may already read window_mode.
        # Names the new window mode after F11; see ModeLabel for turning it off
        # (`mode_label.enabled = False`) or restyling it (`mode_label.style`).
        # Both show in one bottom-center slot (the newest wins); restyle the
        # pill for both with `notice_slot.style`. See pygamine.app.notice.
        self.notice_slot = BottomSlot()
        self.mode_label = ModeLabel(slot=self.notice_slot)
        # `notice.show(key, fallback)` shows a short localized message.
        self.notice = Notice(self.notice_slot)
        # The bottom-right version label: off until a game enables it, and it
        # draws only where the game calls `version_label.draw()` (its menus).
        self.version_label = VersionLabel()

    @staticmethod
    def _set_window_icon(path: str | Path) -> None:
        """Set the window and taskbar icon. A missing or unreadable file only costs the
        icon, so it is logged and the default one stays."""
        try:
            pygame.display.set_icon(pygame.image.load(path))
        except (OSError, pygame.error) as error:
            logger.warning("Could not set the window icon %s: %s", path, error)

    @staticmethod
    def _set_windows_dpi_aware() -> None:
        # Without this, Windows treats the process as DPI-unaware and reports
        # a scaled-down virtual desktop size (e.g. 1536x864 on a 1920x1080
        # screen at 125% scaling). Exclusive FULLSCREEN still renders at the
        # real resolution, but windowed mode gets bitmap-stretched by the
        # OS to match -- the window ends up larger than the physical screen
        # and only its (stretched, zoomed-looking) center is visible.
        if sys.platform != "win32":
            return
        import ctypes

        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
            return
        except (AttributeError, OSError):
            pass
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
            return
        except (AttributeError, OSError):
            pass
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass

    @staticmethod
    def center_window() -> None:
        center_window()

    @staticmethod
    def get_title() -> str:
        return pygame.display.get_caption()[0]

    @staticmethod
    def set_title(title: str) -> None:
        pygame.display.set_caption(title)

    def _on_canvas_resized(self, new_size: tuple[int, int]) -> None:
        """Display's callback: record the new canvas size, then run the
        subclass hook (so an overridden set_size() is still honored)."""
        self.set_size(new_size)
        self.on_canvas_resized(new_size)

    def on_canvas_resized(self, new_size: tuple[int, int]) -> None:
        """Override in a subclass to react to the logical canvas changing
        size (window mode toggled via F11, a new windowed resolution
        picked, render_scale changed, ...) -- e.g. resize a camera viewport
        or re-anchor UI chrome to the new edges. No-op by default."""
        pass

    # region Frame rate

    @property
    def fps_limit(self) -> int | None:
        """The frame cap in frames per second, None for no cap."""
        return self._fps or None

    def set_fps_limit(self, fps: int | None) -> None:
        """Change the frame cap while the game runs: a positive number of
        frames per second, or None for no cap. Raises TypeError for a value
        that is not an int and ValueError for 0 or a negative number (the
        cap stays as it was). The constructor's `fps` is the starting cap.
        Careful: a game that moves things a fixed step per frame (instead of
        by elapsed time) runs faster or slower with the cap. The cap is exact
        now (165 means 165 frames a second, where `Clock.tick(165)` gave
        about 152).
        On the web it does nothing besides checking the value: the browser
        paces the frames, and `fps_limit` keeps the starting cap."""
        limit = validate_fps_limit(fps)
        if web.is_web():
            return
        self._fps = limit or 0

    @property
    def fps(self) -> float | None:
        """Measured frames per second over the last second, None before two
        frames have run. Works with the F1 overlay off; it is the same
        `frame_stats` the overlay reads. Includes the wait for the cap, so it
        is the rate the player actually gets."""
        return self.frame_stats.fps

    def refresh_rate(self) -> int | None:
        """Refresh rate in Hz of the display the window is on, None when
        unknown (and always on the web, where the browser owns the screen).
        Read fresh on each call, so it follows window mode changes and
        monitor moves."""
        if web.is_web():
            return None
        return self.display.refresh_rate()

    def set_vsync(self, enabled: bool) -> bool:  # noqa: PLR6301 (stub, see doc)
        """Ask for VSync; returns whether VSync is active afterwards.

        Always False for now, so a game falls back to a plain cap at
        `refresh_rate()`. pygame-ce's `vsync` flag only takes effect on the
        first window it creates: after any later `set_mode()` (every window
        mode change) `pygame.display.is_vsync()` still says True while
        frames run unlocked. Making it work means recreating the video
        system on each mode change (see docs/decisions/0013-fps-limit-and-vsync.md)
        or moving to SCALED/OPENGL, which changes how the game is drawn and
        is the owner's call. On the web the browser always syncs frames, and
        this is False too."""
        assert isinstance(enabled, bool), "enabled must be a bool"
        return False

    # endregion

    # region Display delegates (see Display for the behavior)

    def set_windowed(self) -> None:
        """Windowed mode. On the web: asks the browser to leave fullscreen
        (see `cycle_window_mode()` for the request semantics)."""
        if web.is_web():
            self._request_web_fullscreen(False)
        else:
            self.display.set_windowed()

    def set_fullscreen(self) -> None:
        """Exclusive fullscreen. On the web: asks the browser for fullscreen
        (see `cycle_window_mode()` for the request semantics)."""
        if web.is_web():
            self._request_web_fullscreen(True)
        else:
            self.display.set_fullscreen()

    def set_borderless_fullscreen(self) -> None:
        """Borderless fullscreen. Not available on the web (ValueError): a
        browser has only fullscreen and windowed."""
        if web.is_web():
            raise ValueError("borderless is not available in the browser")
        self.display.set_borderless_fullscreen()

    @property
    def window_mode(self) -> WindowMode:
        """Current window mode, one of WINDOW_MODES (read-only). On the web
        the browser has only two, "fullscreen" and "windowed" (the Display's
        own mode means nothing there): the one F11 asked for right away, and
        the browser's real state once that settles (see `_web_fullscreen()`)."""
        if web.is_web():
            return "fullscreen" if self._web_fullscreen() else "windowed"
        return self.display.window_mode

    def _web_fullscreen(self) -> bool:
        """The page's fullscreen state: what was requested while the browser
        has not answered yet, else what the browser reports. A browser applies
        (or refuses) a request a frame or more later, so reading only the
        browser would show the old mode right after F11."""
        if self._web_fullscreen_request is not None:
            return self._web_fullscreen_request
        return web.is_fullscreen()

    def _request_web_fullscreen(self, on: bool) -> None:
        """Asks the browser for fullscreen (`on`) or windowed. One request at a
        time (a call while one is pending is ignored), and none when the page
        is already in that state."""
        if self._web_fullscreen_request is not None or web.is_fullscreen() == on:
            return
        self._web_fullscreen_request = on
        self._web_request_ms = pygame.time.get_ticks()
        web.set_fullscreen(on)

    def _poll_web_fullscreen(self) -> None:
        """Once per frame: settles a pending fullscreen request, so it can
        never stick. It ends when the browser reports a fullscreen change
        (whatever its cause: a hidden tab can leave fullscreen again before the
        game runs a frame), refuses it, reaches the requested state, or after
        WEB_REQUEST_TIMEOUT_MS; from then on `window_mode` is the browser's real
        state. The label shows only if the F11 handler asked for it and the
        browser really is in the requested state now."""
        request = self._web_fullscreen_request
        if request is None:
            return
        changed = web.take_fullscreen_change()
        failed = web.take_fullscreen_failure()
        now = pygame.time.get_ticks()
        reached = web.is_fullscreen() == request
        if not (
            changed
            or failed
            or reached
            or now - self._web_request_ms >= WEB_REQUEST_TIMEOUT_MS
        ):
            return
        self._web_fullscreen_request = None
        show, self._label_on_settle = self._label_on_settle, False
        if show and not failed and reached:
            self.mode_label.show(self.window_mode)

    def set_window_mode(self, mode: WindowMode) -> None:
        """Apply one of WINDOW_MODES; raises ValueError for anything else. On
        the web only "fullscreen" and "windowed" exist (requests, see
        `cycle_window_mode()`); "borderless" raises ValueError."""
        if web.is_web():
            if mode == "fullscreen":
                self.set_fullscreen()
            elif mode == "windowed":
                self.set_windowed()
            else:
                raise ValueError(
                    f"Window mode {mode!r} is not available in the browser"
                )
            return
        self.display.set_window_mode(mode)

    def cycle_window_mode(self, step: int = 1) -> None:
        """Advance through WINDOW_MODES by `step` (wraps around) and apply
        the result. F11 calls this with the default step. The browser has no
        window modes, so on the web this toggles the page's fullscreen instead
        and `step` is ignored. The request is not applied at once: until the
        browser answers, `window_mode` already reports the requested mode, and
        another call is ignored (so a quick second F11 sends no second
        request). The mode label is the F11 handler's job, not this method's.
        On the web, a game that overrides this without calling `super()` gets
        no pending state and no label."""
        if web.is_web():
            self._request_web_fullscreen(not self._web_fullscreen())
            return
        self.display.cycle_window_mode(step)

    def set_render_scale(self, scale: float) -> None:
        """Change the internal render resolution relative to the real
        display; see Display.set_render_scale()."""
        self.display.set_render_scale(scale)

    def available_resolutions(self) -> list[tuple[int, int]]:
        """Common resolutions that fit this screen, plus the size really in use.
        A saved pick that doesn't fit this screen isn't listed."""
        return self.display.available_resolutions()

    @property
    def resolution(self) -> tuple[int, int]:
        """The physical size set_windowed() will use right now: the explicit pick
        if it fits this screen, otherwise the automatic size."""
        return self.display.resolution

    def set_resolution(self, size: tuple[int, int]) -> None:
        """Explicitly choose the physical window size set_windowed() uses."""
        self.display.set_resolution(size)

    def clear_resolution_override(self) -> None:
        """Drop any explicit pick, reverting to the automatic best-fit size."""
        self.display.clear_resolution_override()

    def cycle_resolution(self, step: int = 1) -> tuple[int, int]:
        """Advance through available_resolutions() by `step` and apply it.
        Returns the newly selected size."""
        return self.display.cycle_resolution(step)

    def restore_window_settings(self, saved_settings: dict) -> None:
        """Applies a saved window mode/size on top of the default
        (always exclusive fullscreen). On the web it does nothing: the browser
        only goes fullscreen from a key press, so a saved mode can't be applied
        at startup (and a saved size means nothing there)."""
        if web.is_web():
            return
        self.display.restore_window_settings(saved_settings)

    def window_settings(self) -> dict:
        """The window-mode/resolution portion of a settings dict, for
        SaveStore-style persistence. On the web `window_mode` is the page's
        fullscreen state."""
        settings = self.display.window_settings()
        settings["window_mode"] = self.window_mode
        return settings

    def reset_window_settings(self) -> None:
        """Restores window mode/resolution to the defaults (exclusive
        fullscreen, no resolution override). On the web it does nothing (see
        `restore_window_settings()`)."""
        if web.is_web():
            return
        self.display.reset_window_settings()

    # endregion

    def set_size(self, size: tuple[int, int]) -> None:
        self.size = size

    @property
    def width(self) -> int:
        return self.size[0]

    @property
    def height(self) -> int:
        return self.size[1]

    def show_splash(self) -> None:
        """Runs self.splash's own blocking loop (if one was set), then
        returns once it's done -- a no-op if self.splash is still None.

        SplashScreen.run() calls pygame.display.update() itself each frame
        against display_surface directly, bypassing _present()'s scale
        step entirely -- drawing it onto the offscreen logical canvas
        (self.window) instead would never actually reach the screen, since
        nothing would blit that canvas until the main loop below starts."""
        if self.splash is not None:
            # The splash paces itself with `clock.tick(fps)`: 0 means no cap.
            self.splash.run(self.display_surface, self.clock, self._fps)

    def _start(self) -> None:
        """Setup shared by `run()` and `run_async()`."""
        # For the session log, whose header is usually written before there
        # is a window.
        logger.info(
            "Window: %s %dx%d, screen %dx%d",
            self.window_mode,
            *self.display_surface.get_size(),
            *self.fullscreen_size,
        )
        self.show_splash()
        self._is_running = True
        # After the splash, so the notice's time isn't spent behind it.
        if logs.previous_session_crashed():
            self._show_crash_notice()

    def _show_crash_notice(self) -> None:
        if logs.can_open_logs_folder():
            self.notice.show(CRASH_NOTICE_KEY, CRASH_NOTICE_TEXT)
        else:
            self.notice.show(CRASH_NOTICE_NO_BUTTON_KEY, CRASH_NOTICE_NO_BUTTON_TEXT)

    def run(self) -> None:
        self._start()

        while self._is_running:
            self._frame()
        logs.end_session()

    async def run_async(self) -> None:
        """Same loop as `run()`, but yields to the asyncio event loop after
        every frame. The browser (pygbag) build needs this: its single
        thread only gets to draw and handle input between awaits."""
        self._start()

        while self._is_running:
            self._frame()
            await asyncio.sleep(0)
        logs.end_session()

    def _frame(self) -> None:
        """One iteration of the main loop, shared by `run()` and `run_async()`."""
        self._wait_for_next_frame()
        self.frame_stats.tick()
        self.frame_stats.begin_work()
        if self._private_window_notice_due:
            self._private_window_notice_due = False
            self._show_private_window_notice()
        self._listen_inputs()
        self._handle_events()
        self.update()
        self.draw()
        if self._show_debug_borders or self._is_in_debug_mode:
            self._draw_debug_overlays()
        self.draw_mouse()
        self._poll_web_fullscreen()
        self.notice_slot.draw(self.window)  # last: on top of everything
        self._present()
        self.frame_stats.end_work()
        if not self._running_announced:
            self._running_announced = True
            if web.is_web():
                web.announce_running()  # the browser smoke test waits for this

    def _draw_debug_overlays(self) -> None:
        """F2's borders, then F1's panels (on top of them)."""
        panel_manager = getattr(self, "panel_manager", None)
        objects: list[DebugObject] = []
        panel = "-"
        # Games keep their PanelManager in `self.panel_manager`; one without it
        # just gets no panel line and no UI outlines.
        if isinstance(panel_manager, PanelManager):
            objects = Debug.collect_objects(panel_manager.current_objects())
            panel = panel_manager.current_panel
        hovered = Debug.object_at(objects, self.mouse.position) if self.mouse else None
        if self._show_debug_borders:
            Debug.draw_borders(self.window, objects, hovered)
            self.draw_debug_borders()
        if self._is_in_debug_mode:
            self.draw_debug()
            if self._debug_panel is None:
                self._debug_panel = DebugPanel()
            self._debug_panel.draw(
                self.window, self.frame_stats, self._debug_panel_lines(panel, hovered)
            )

    def _debug_panel_lines(self, panel: str, hovered: DebugObject | None) -> list[str]:
        """The F1 panel below the timing lines: frame cap, window, panel, the
        object under the mouse, versions, then the game's `debug_lines()`."""
        if web.is_web():
            limit = "browser"  # the browser paces the frames
        else:
            limit = str(self._fps) if self._fps else "none"
        refresh = self.refresh_rate()
        window_width, window_height = self.display_surface.get_size()
        canvas_width, canvas_height = self.window.get_size()
        if self._debug_versions is None:
            try:
                game = game_version()
            except RuntimeError as error:
                logger.warning("No game version for the debug panel: %s", error)
                game = "unknown"
            self._debug_versions = f"{game}, pygamine {pygamine_version()}"
        return [
            f"FPS limit: {limit}, screen: {f'{refresh} Hz' if refresh else '?'}",
            f"Window: {self.window_mode} {window_width}x{window_height}",
            f"Canvas: {canvas_width}x{canvas_height}",
            f"Panel: {panel}",
            f"Under mouse: {hovered.name if hovered else '-'}",
            f"Version: {self._debug_versions}",
            *self.debug_lines(),
        ]

    def _wait_for_next_frame(self) -> None:
        if web.is_web():
            # The browser paces frames; keep the old call as it was.
            self.clock.tick(self._fps)
            return
        self._pacer.tick(self._fps)
        self.clock.tick()  # no cap: only records the frame time

    def _show_private_window_notice(self) -> None:
        if web.private_window_notice_shown():
            return
        web.mark_private_window_notice_shown()
        self.notice.show(PRIVATE_WINDOW_KEY, PRIVATE_WINDOW_TEXT)

    def _present(self) -> None:
        self.display.present()

    def _listen_inputs(self) -> None:
        if self.mouse:
            self.mouse.update()
        self.keys = pygame.key.get_pressed()

    def _handle_events(self) -> None:
        for event in pygame.event.get():
            # Drops the release of the press that skipped the splash (see
            # SplashScreen.swallow_held_input()), so it can't fire the menu
            if self.splash is not None and self.splash.swallow_held_input(event):
                continue
            self._handle_core_event(event)
            self.handle_event(event)

    def _handle_core_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.on_exit_request()
            elif event.key == pygame.K_F1:
                self._is_in_debug_mode = not self._is_in_debug_mode
            elif event.key == pygame.K_F2:
                self._show_debug_borders = not self._show_debug_borders
            elif event.key == pygame.K_F11:
                self._handle_f11()
        elif event.type == pygame.QUIT:
            self.on_exit_request()

    def _handle_f11(self) -> None:
        """F11: cycle the window mode and name the new one on the label. On
        desktop the label shows when the mode really changed (an override that
        skips `super()` may change nothing); on the web it shows once the
        browser has switched, and only for a request F11 itself made."""
        before = self.window_mode
        was_pending = self._web_fullscreen_request is not None
        self.cycle_window_mode()
        if web.is_web():
            if not was_pending and self._web_fullscreen_request is not None:
                self._label_on_settle = True  # _poll_web_fullscreen() shows it
        elif self.window_mode != before:
            self.mode_label.show(self.window_mode)

    # region Override these methods in subclasses (Abstract Methods)

    def handle_event(self, event: pygame.event.Event) -> None:
        """Override this method in subclasses to handle events. This method is called once per event."""

        pass

    def update(self) -> None:
        """Override this method in subclasses to update the game state. This method is called once per frame."""

        pass

    def draw(self) -> None:
        """Override this method in subclasses to draw the game state. This method is called once per frame."""

        pass

    def draw_mouse(self) -> None:
        if self.mouse:
            self.mouse.draw(self.window)

    def draw_debug(self) -> None:
        """Override this method in subclasses to draw debug information. This method is called once per frame when debug mode (F1) is enabled. The engine draws its own panel (timing, window, panel and version info) itself, top-right, after this method."""

        pass

    def debug_lines(self) -> list[str]:  # noqa: PLR6301 (hook, see doc)
        """Override this method to add lines to the engine's F1 panel, e.g.
        object counts. Called once per frame while the panel is on; keep it
        cheap. The panel is only redrawn when its text changes."""
        return []

    def draw_debug_borders(self) -> None:
        """Override this method to outline the game's own world sprites, which
        the engine can't find because games draw them through a camera. Called
        once per frame while the borders (F2) are on, after the engine has
        outlined the current panel's UI objects and before the F1 panel, with
        `Debug.draw_rect()`, `draw_circle()` and `draw_label()`. Draw on
        `self.window`; world coordinates need the camera's offset applied."""
        pass

    # endregion

    def on_exit_request(self) -> None:
        self.exit()

    def exit(self) -> None:
        self._is_running = False
        pygame.quit()
        logs.end_session()  # after quit(): a native crash in it is still a crash
        sys.exit()
