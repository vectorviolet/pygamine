from __future__ import annotations

import os
import queue
import threading
from pathlib import Path
from typing import Protocol, Union

import pygame

from pygamine.assets.asset_path import BRANDING_DIR, SequencePath
from pygamine.ecs.game_audio import GameAudio
from pygamine.util.math_utils import clamp01

PathArg = Union[str, "os.PathLike[str]"]

DEFAULT_SEQUENCE_FPS = 30.0

# The shared splash assets every game opens with live under BRANDING_DIR
# (imported above): resolved next to the package rather than a game's
# cwd-relative assets/, so one copy serves every consumer; a frozen build
# must bundle that folder as "pygamine/branding" (see standard_splash_media()).


def _fade_alpha(
    elapsed_ms: float, duration_ms: float, fade_in_ms: int, fade_out_ms: int
) -> int:
    """Opacity (0-255) `elapsed_ms` into an item lasting `duration_ms`: rising
    over the first `fade_in_ms`, falling over the last `fade_out_ms`. The
    splash clears to black each frame, so this fades to and from black."""
    opacity = 1.0
    if fade_in_ms > 0:
        opacity = min(opacity, elapsed_ms / fade_in_ms)
    if fade_out_ms > 0:
        opacity = min(opacity, (duration_ms - elapsed_ms) / fade_out_ms)
    return int(255 * clamp01(opacity))


def _fit_size(src: tuple[int, int], target: tuple[int, int]) -> tuple[int, int]:
    """`src` scaled, aspect ratio kept, to the largest size inside `target`
    (truncated to whole pixels)."""
    scale = min(target[0] / src[0], target[1] / src[1])
    return int(src[0] * scale), int(src[1] * scale)


def _check_fades(fade_in_ms: int, fade_out_ms: int) -> None:
    if fade_in_ms < 0 or fade_out_ms < 0:
        raise ValueError(
            f"fade durations can't be negative (got {fade_in_ms}, {fade_out_ms})"
        )


class SplashMedia(Protocol):
    """One item of a SplashScreen sequence. `fit()` is called once, right
    before the item is shown, with the screen size; it starts the item's
    clock (and audio, if any)."""

    def fit(self, target_size: tuple[int, int]) -> None: ...

    def update(self) -> None: ...

    def draw(self, surface: pygame.Surface) -> None: ...

    def is_finished(self) -> bool: ...

    def skip(self) -> None: ...


class ImageMedia:
    """A single image, scaled to fit the screen: faded in over `fade_in_ms`,
    held for `hold_ms`, then faded out over `fade_out_ms`."""

    def __init__(
        self,
        image_path: PathArg,
        fade_in_ms: int = 1500,
        hold_ms: int = 1000,
        fade_out_ms: int = 0,
    ) -> None:
        _check_fades(fade_in_ms, fade_out_ms)
        self._original_image = pygame.image.load(image_path).convert_alpha()
        self._image = self._original_image
        self._fade_in_ms = fade_in_ms
        self._hold_ms = hold_ms
        self._fade_out_ms = fade_out_ms
        self._start_time: int | None = None
        self._current_alpha = 0
        self._finished = False

    def fit(self, target_size: tuple[int, int]) -> None:
        new_size = _fit_size(self._original_image.get_size(), target_size)
        self._image = pygame.transform.smoothscale(self._original_image, new_size)
        self._start_time = pygame.time.get_ticks()

    def update(self) -> None:
        if self._finished or self._start_time is None:
            return

        elapsed = pygame.time.get_ticks() - self._start_time
        duration = self._fade_in_ms + self._hold_ms + self._fade_out_ms

        if elapsed >= duration:
            self._finished = True
            return

        self._current_alpha = _fade_alpha(
            elapsed, duration, self._fade_in_ms, self._fade_out_ms
        )

    def draw(self, surface: pygame.Surface) -> None:
        if self._finished:
            return
        frame = self._image.copy()
        frame.fill(
            (255, 255, 255, self._current_alpha), special_flags=pygame.BLEND_RGBA_MULT
        )
        rect = frame.get_rect(center=surface.get_rect().center)
        surface.blit(frame, rect)

    def is_finished(self) -> bool:
        return self._finished

    def skip(self) -> None:
        self._finished = True


class _FrameLoader:
    """Loads (and scales to fit) numbered frames on a background thread into a
    small bounded queue, so the consumer never waits on disk and memory stays
    flat. Owns the thread, the queue and the stop event; the consumer polls
    with get_nowait() and ends loading with stop()."""

    def __init__(
        self,
        frame_paths: list[Path],
        buffer_frames: int,
        put_timeout_s: float,
    ) -> None:
        self._frame_paths = frame_paths
        self._put_timeout_s = put_timeout_s
        self._queue: queue.Queue[tuple[int, pygame.Surface]] = queue.Queue(
            maxsize=buffer_frames
        )
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._target_size: tuple[int, int] | None = None

    @property
    def started(self) -> bool:
        return self._thread is not None

    def start(self, target_size: tuple[int, int]) -> None:
        assert self._thread is None, "_FrameLoader.start() called twice"
        self._target_size = target_size
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def get_nowait(self) -> tuple[int, pygame.Surface]:
        """The next buffered (index, frame); raises queue.Empty if none."""
        return self._queue.get_nowait()

    def buffered(self) -> int:
        return self._queue.qsize()

    def stop(self) -> None:
        """Ask the thread to exit (within the put timeout) and release the
        buffered surfaces."""
        self._stop_event.set()
        self._drain()

    def join(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _run(self) -> None:
        # Runs on the loader thread. A load error isn't caught: it surfaces
        # through threading's excepthook, and playback still ends on time.
        target = self._target_size
        assert target is not None  # start() sets it before the thread exists
        try:
            for idx, path in enumerate(self._frame_paths):
                if self._stop_event.is_set():
                    return
                img = pygame.image.load(str(path))
                new_size = _fit_size(img.get_size(), target)
                if new_size != img.get_size():
                    img = pygame.transform.smoothscale(img, new_size)
                if not self._put(idx, img):
                    return
        finally:
            # stop()'s drain frees buffer space, which can let a put() already
            # in flight land afterwards -- so drain again on the way out
            if self._stop_event.is_set():
                self._drain()

    def _put(self, idx: int, img: pygame.Surface) -> bool:
        """Blocks while the buffer is full, but never past a stop request --
        a plain blocking put() would hang this thread forever once playback
        stops consuming. Returns False if stopped."""
        while not self._stop_event.is_set():
            try:
                self._queue.put((idx, img), timeout=self._put_timeout_s)
                return True
            except queue.Full:
                continue
        return False

    def _drain(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break


class ImageSequenceMedia:
    """Plays a folder of numbered frames as a video, with optional audio.

    `folder_path` is a SequencePath (frames of its `extension`) or a plain
    folder of .jpg frames. The frame rate is, in order: the `fps` argument,
    the `fps` key of a `meta.yaml` in the folder (written by the mp4
    converter), else DEFAULT_SEQUENCE_FPS. It must match the source video,
    or the picture drifts from the audio and ends early or late.

    `fade_in_ms` / `fade_out_ms` fade the picture in from black at the start
    and out to black at the end (0, the default, cuts straight in or out);
    the audio doesn't fade.

    The audio is a one-shot sound, so it follows the SFX volume: it goes to
    `audio_manager.play_clip(path, loops=0)` (GameAudio has one). An audio
    manager of a game's own without play_clip() gets
    play_music(path, loops=0) and decides the volume itself. Either way
    stop_music() ends it.

    Frames are loaded and scaled on a background thread into a small bounded
    queue, so playback starts at once and memory stays flat. The frame shown
    is derived from the time elapsed since fit(), not counted per update(),
    so playback stays in sync with the audio: a frame the loader hasn't
    delivered in time is dropped rather than delaying everything after it.
    """

    _BUFFER_FRAMES = 30
    _PUT_TIMEOUT_S = 0.05

    def __init__(
        self,
        folder_path,
        fps: float | None = None,
        audio_path=None,
        audio_manager=None,
        fade_in_ms: int = 0,
        fade_out_ms: int = 0,
    ) -> None:
        _check_fades(fade_in_ms, fade_out_ms)
        self._fade_in_ms = fade_in_ms
        self._fade_out_ms = fade_out_ms
        self._alpha = 255
        self._folder = Path(str(folder_path))
        self._fps = (
            fps
            if fps is not None
            else self._read_meta_fps(self._folder) or DEFAULT_SEQUENCE_FPS
        )
        self._audio_path = str(audio_path) if audio_path else None
        self._audio_manager = audio_manager

        if isinstance(folder_path, SequencePath):
            self._frame_paths = folder_path.frame_paths()
        else:
            self._frame_paths = sorted(self._folder.glob("*.jpg"))
        self._total_frames = len(self._frame_paths)
        self._duration_ms = self._total_frames * 1000 / self._fps

        self._loader = _FrameLoader(
            self._frame_paths, self._BUFFER_FRAMES, self._PUT_TIMEOUT_S
        )

        self._start_time: int | None = None
        self._shown_frame_idx = -1
        self._finished = self._total_frames == 0
        self._current_surface: pygame.Surface | None = None

    @staticmethod
    def _read_meta_fps(folder: Path) -> float | None:
        meta_path = folder / "meta.yaml"
        if not meta_path.is_file():
            return None
        import yaml  # deferred like the package's other optional-subsystem imports

        meta = yaml.safe_load(meta_path.read_text(encoding="utf-8")) or {}
        fps = meta.get("fps")
        return float(fps) if fps else None

    def fit(self, target_size: tuple[int, int]) -> None:
        if self._finished or self._loader.started:
            return
        self._start_time = pygame.time.get_ticks()
        self._loader.start(target_size)

        if self._audio_manager and self._audio_path:
            play = getattr(self._audio_manager, "play_clip", None)
            if play is None:
                play = self._audio_manager.play_music
            play(self._audio_path, loops=0)

    def update(self) -> None:
        if self._finished or self._start_time is None:
            return

        elapsed = pygame.time.get_ticks() - self._start_time
        due_idx = int(elapsed * self._fps / 1000)
        if due_idx >= self._total_frames:
            self._stop()
            return
        self._alpha = _fade_alpha(
            elapsed, self._duration_ms, self._fade_in_ms, self._fade_out_ms
        )

        # Pull frames up to the one that's due, keeping only the newest; late
        # frames are dropped. Frames arrive in order, so this never consumes
        # one that isn't due yet.
        newest = None
        while self._shown_frame_idx < due_idx:
            try:
                self._shown_frame_idx, newest = self._loader.get_nowait()
            except queue.Empty:
                break
        if newest is not None:
            # convert_alpha() needs the display, so it stays on the main thread
            self._current_surface = newest.convert_alpha()

    def draw(self, surface: pygame.Surface) -> None:
        if self._finished or self._current_surface is None:
            return
        # Surface-level alpha on top of the frame's own: cheap, no per-frame copy
        self._current_surface.set_alpha(self._alpha)
        rect = self._current_surface.get_rect(center=surface.get_rect().center)
        surface.blit(self._current_surface, rect)

    def is_finished(self) -> bool:
        return self._finished

    def skip(self) -> None:
        self._stop()

    def _stop(self) -> None:
        if self._finished:
            return
        self._finished = True
        # Releases buffered surfaces; the loader exits within _PUT_TIMEOUT_S
        self._loader.stop()
        self._stop_audio()
        self._current_surface = None

    def _stop_audio(self) -> None:
        # Stop, not pause: a paused clip stays loaded as the current music,
        # and nothing would ever resume it.
        if self._audio_manager and self._audio_path:
            self._audio_manager.stop_music()


def standard_splash_media(
    audio_manager: GameAudio | None = None,
    fade_in_ms: int | None = None,
    fade_out_ms: int | None = None,
) -> list[SplashMedia]:
    """The splash every game opens with: the publisher clip (with its
    audio), then the pygame-ce logo -- so it stays identical across projects
    and changes in one place. Append a game's own items after it, e.g.
    `SplashScreen([*standard_splash_media(self.audio), title_card])`.

    The clip's sound plays at the SFX volume (master x SFX), not the music
    volume, also while the music is paused. Pass the game's GameAudio; without
    one it plays through a GameAudio of its own (volumes are shared by every
    GameAudio). Either way the clip stops its audio when it ends, so start a
    game's music after the splash.

    `fade_in_ms` / `fade_out_ms` apply to both items; left as None, each keeps
    its own default (the clip cuts in and out, the logo fades in over 1.5 s
    and cuts out).

    A frozen (PyInstaller) build must bundle BRANDING_DIR as data, e.g.
    `(str(ROOT / "src/pygamine/pygamine/branding"), "pygamine/branding")`.
    """
    fades = {
        name: ms
        for name, ms in (("fade_in_ms", fade_in_ms), ("fade_out_ms", fade_out_ms))
        if ms is not None
    }
    return [
        ImageSequenceMedia(
            BRANDING_DIR / "vectorviolet" / "splash",
            audio_path=BRANDING_DIR / "vectorviolet" / "splash.ogg",
            audio_manager=audio_manager if audio_manager is not None else GameAudio(),
            **fades,
        ),
        ImageMedia(BRANDING_DIR / "pygame" / "pygame_logo.png", **fades),
    ]


class SplashScreen:
    """Plays a sequence of SplashMedia items (images, image sequences, ...).

    Advances to the next item when the current one finishes, or skips it on
    any mouse click or Space/Enter/Escape. With `skip_completely`, a skip
    ends the whole splash instead of just the current item. When the last
    item is done, is_done = True.

    A skip press is consumed whole: the splash remembers each skip key or
    mouse button pressed while it ran whose release it hasn't seen yet, and
    swallow_held_input() -- called by Application for every event once the
    splash is over -- drops that release (and the key repeats before it), so
    the game never sees half of a press it didn't get. Otherwise a menu that
    acts on KEYUP / MOUSEBUTTONUP would fire on the press that skipped the
    splash, whether released before or after the splash returns or held
    across its end.
    """

    SKIP_KEYS = [pygame.K_SPACE, pygame.K_RETURN, pygame.K_ESCAPE]

    def __init__(
        self, media_items: list[SplashMedia], skip_completely: bool = False
    ) -> None:
        self._media_items = media_items
        self._index = 0
        self.is_done = False
        self.skip_completely = skip_completely
        # (release event type, key or button) of skip presses whose release
        # hasn't been seen yet -- see swallow_held_input()
        self._held_inputs: set[tuple[int, int]] = set()

    def run(self, surface: pygame.Surface, clock: pygame.time.Clock, fps: int) -> None:
        # Re-running a finished splash is a no-op: a game may show it itself
        # and then reach Application.run(), which shows it again.
        if self.is_done:
            return
        if not self._media_items:
            self.is_done = True
            return

        self._media_items[self._index].fit(surface.get_size())

        while not self.is_done:
            clock.tick(fps)

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    raise SystemExit

                self.handle_event(event)

            self.update(surface.get_size())
            surface.fill((0, 0, 0))
            self.draw(surface)
            pygame.display.update()

    def handle_event(self, event: pygame.event.Event) -> None:
        # Tracked even once is_done: later events of the same frame are still
        # handled here, so the game never sees them either
        self._track_held_input(event)
        if self.should_skip(event):
            self.skip()

    @staticmethod
    def _release_of(event: pygame.event.Event) -> tuple[int, int] | None:
        """The (type, key or button) of the event that ends this press."""
        if event.type == pygame.KEYDOWN:
            return pygame.KEYUP, event.key
        if event.type == pygame.MOUSEBUTTONDOWN:
            return pygame.MOUSEBUTTONUP, event.button
        return None

    def _track_held_input(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYUP:
            self._held_inputs.discard((pygame.KEYUP, event.key))
        elif event.type == pygame.MOUSEBUTTONUP:
            self._held_inputs.discard((pygame.MOUSEBUTTONUP, event.button))
        elif self.should_skip(event):
            release = self._release_of(event)
            if release is not None:
                self._held_inputs.add(release)

    def swallow_held_input(self, event: pygame.event.Event) -> bool:
        """True if `event` belongs to a skip press the splash consumed and
        should be dropped instead of reaching the game: the release (KEYUP /
        MOUSEBUTTONUP) of a key or button pressed during the splash, or a
        key repeat (KEYDOWN) of that key while it's still held. Each release
        is swallowed once; after it, that key or button behaves normally.

        Application calls this for every event; a game with an event loop
        of its own should do the same after running the splash."""
        if not self._held_inputs:
            return False
        if event.type in (pygame.KEYUP, pygame.MOUSEBUTTONUP):
            code = event.key if event.type == pygame.KEYUP else event.button
            if (event.type, code) in self._held_inputs:
                self._held_inputs.discard((event.type, code))
                return True
            return False
        if event.type == pygame.KEYDOWN:
            return (pygame.KEYUP, event.key) in self._held_inputs
        if event.type == pygame.MOUSEBUTTONDOWN:
            # A new press of a held button means its release was lost
            # (mouse buttons don't repeat): let this press through as usual
            self._held_inputs.discard((pygame.MOUSEBUTTONUP, event.button))
        return False

    def should_skip(self, event: pygame.event.Event) -> bool:
        return event.type == pygame.MOUSEBUTTONDOWN or (
            event.type == pygame.KEYDOWN and event.key in self.SKIP_KEYS
        )

    def skip(self) -> None:
        if self.is_done:
            return

        # Always stop the current media, so its audio and loader thread
        # don't outlive the splash when skipping it completely
        self._current_media.skip()
        if self.skip_completely:
            self.is_done = True

    @property
    def _current_media(self) -> SplashMedia:
        return self._media_items[self._index]

    def update(self, surface_size: tuple[int, int]) -> None:
        if self.is_done:
            return

        current = self._current_media
        current.update()

        if current.is_finished():
            self._index += 1
            if self._index < len(self._media_items):
                self._media_items[self._index].fit(surface_size)
            else:
                self.is_done = True

    def draw(self, surface: pygame.Surface) -> None:
        if self.is_done:
            return

        self._current_media.draw(surface)
