"""Unit tests for SplashScreen, ImageMedia and ImageSequenceMedia:
- ImageMedia handles individual image fade-in/hold/fade-out sequences.
- ImageSequenceMedia plays a folder of frames in sync with elapsed time.
- SplashScreen manages sequences of SplashMedia items (images/videos),
  advancing via elapsed time, clicks, or Space/Enter/Escape; with
  skip_completely, a skip ends the whole splash instead.
"""

from __future__ import annotations

from pathlib import Path
import time

import pygame
import pytest

from pygamine.app.splash_screen import (
    BRANDING_DIR,
    DEFAULT_SEQUENCE_FPS,
    ImageMedia,
    ImageSequenceMedia,
    SplashScreen,
    _fit_size,
    _FrameLoader,
    standard_splash_media,
)
from pygamine.ecs.game_audio import GameAudio
from pygamine.assets.asset_path import SequencePath


def _save_png(path, size, color):
    surf = pygame.Surface(size, pygame.SRCALPHA)
    surf.fill(color)
    pygame.image.save(surf, str(path))


@pytest.fixture
def image_paths(tmp_path) -> list[Path]:
    pygame.display.set_mode((1, 1))  # convert_alpha() needs a display mode set
    paths = []
    for i, color in enumerate([(255, 0, 0), (0, 255, 0), (0, 0, 255)]):
        path = tmp_path / f"img{i}.png"
        _save_png(path, (20, 10), color)
        paths.append(path)
    return paths


@pytest.fixture
def media_items(image_paths) -> list[ImageMedia]:
    return [ImageMedia(p, fade_in_ms=100, hold_ms=100) for p in image_paths]


# ── ImageMedia Tests ───────────────────────────────────────────────────


def test_image_media_construction(image_paths):
    media = ImageMedia(image_paths[0], fade_in_ms=200, hold_ms=100)
    assert media._fade_in_ms == 200
    assert media._fade_out_ms == 0
    assert media._hold_ms == 100
    assert media._finished is False
    assert media._start_time is None


def test_image_media_fit(image_paths):
    media = ImageMedia(image_paths[0])
    media.fit((100, 100))
    assert media._image.get_size() == (100, 50)
    assert media._start_time is not None


def test_image_media_update_fade_and_hold(image_paths, fake_ticks):
    media = ImageMedia(image_paths[0], fade_in_ms=100, hold_ms=100)
    fake_ticks["t"] = 0
    media.fit((20, 10))

    # Halfway through fade
    fake_ticks["t"] = 50
    media.update()
    assert media._current_alpha == 127
    assert media.is_finished() is False

    # Within hold
    fake_ticks["t"] = 150
    media.update()
    assert media._current_alpha == 255
    assert media.is_finished() is False

    # Past fade + hold
    fake_ticks["t"] = 250
    media.update()
    assert media.is_finished() is True


def test_image_media_fades_out_after_the_hold(image_paths, fake_ticks):
    media = ImageMedia(image_paths[0], fade_in_ms=100, hold_ms=100, fade_out_ms=100)
    fake_ticks["t"] = 0
    media.fit((20, 10))

    fake_ticks["t"] = 150  # holding
    media.update()
    assert media._current_alpha == 255

    fake_ticks["t"] = 250  # halfway through the fade-out
    media.update()
    assert media._current_alpha == 127
    assert media.is_finished() is False

    fake_ticks["t"] = 300  # fade-in + hold + fade-out
    media.update()
    assert media.is_finished() is True


def test_image_media_without_a_fade_in_shows_at_full_opacity(image_paths, fake_ticks):
    media = ImageMedia(image_paths[0], fade_in_ms=0, hold_ms=100)
    fake_ticks["t"] = 0
    media.fit((20, 10))
    media.update()
    assert media._current_alpha == 255


@pytest.mark.parametrize("fades", [{"fade_in_ms": -1}, {"fade_out_ms": -1}])
def test_negative_fades_are_rejected(image_paths, frames_dir, fades):
    with pytest.raises(ValueError, match="negative"):
        ImageMedia(image_paths[0], **fades)
    with pytest.raises(ValueError, match="negative"):
        ImageSequenceMedia(frames_dir, **fades)


def test_image_media_skip(image_paths):
    media = ImageMedia(image_paths[0])
    media.fit((20, 10))
    assert media.is_finished() is False
    media.skip()
    assert media.is_finished() is True


def test_image_media_draw(image_paths):
    media = ImageMedia(image_paths[0])
    media.fit((20, 10))
    media._current_alpha = 255

    surface = pygame.Surface((20, 10))
    media.draw(surface)
    assert surface.get_at((10, 5)) == (255, 0, 0, 255)


# ── ImageSequenceMedia Tests ───────────────────────────────────────────


class FakeAudio:
    def __init__(self):
        self.played = []
        self.stopped = False

    def play_music(self, path, loops=-1):
        self.played.append((path, loops))
        self.stopped = False

    def stop_music(self):
        self.stopped = True


@pytest.fixture
def frames_dir(tmp_path) -> Path:
    pygame.display.set_mode((1, 1))  # convert_alpha() needs a display mode set
    folder = tmp_path / "frames"
    folder.mkdir()
    # Frame i is filled with red value i, so a drawn pixel identifies its frame
    for i in range(10):
        surf = pygame.Surface((20, 10))
        surf.fill((i * 20, 0, 0))
        pygame.image.save(surf, str(folder / f"{i + 1:04d}.jpg"))
    return folder


def _wait_for_buffer(media, count, timeout_s=2.0):
    """Waits until the loader thread has buffered `count` frames."""
    deadline = time.monotonic() + timeout_s
    while media._loader.buffered() < count:
        assert time.monotonic() < deadline, "loader thread never buffered the frames"
        time.sleep(0.005)


def _shown_red(media) -> int:
    surface = pygame.Surface((20, 10))
    media.draw(surface)
    return surface.get_at((10, 5)).r


def test_image_sequence_finds_jpg_frames_in_order(frames_dir):
    media = ImageSequenceMedia(frames_dir)
    assert [p.name for p in media._frame_paths][:2] == ["0001.jpg", "0002.jpg"]
    assert media._total_frames == 10
    assert media.is_finished() is False


def test_image_sequence_empty_folder_is_finished(tmp_path):
    assert ImageSequenceMedia(tmp_path).is_finished() is True


def test_image_sequence_fps_defaults_without_meta(frames_dir):
    assert ImageSequenceMedia(frames_dir)._fps == DEFAULT_SEQUENCE_FPS


def test_image_sequence_fps_comes_from_meta_yaml(frames_dir):
    (frames_dir / "meta.yaml").write_text("fps: 24\nframe_count: 10\n")
    media = ImageSequenceMedia(frames_dir)
    assert media._fps == 24
    assert media._total_frames == 10  # meta.yaml isn't mistaken for a frame


def test_image_sequence_fps_argument_overrides_meta_yaml(frames_dir):
    (frames_dir / "meta.yaml").write_text("fps: 24\n")
    assert ImageSequenceMedia(frames_dir, fps=12)._fps == 12


def test_image_sequence_takes_frames_from_a_sequence_path(frames_dir, monkeypatch):
    monkeypatch.chdir(frames_dir.parent)
    png_folder = frames_dir.parent / "assets" / "images" / "intro"
    png_folder.mkdir(parents=True)
    for i in range(3):
        pygame.image.save(pygame.Surface((4, 4)), str(png_folder / f"{i + 1:04d}.png"))
    (png_folder / "meta.yaml").write_text("fps: 15\n")

    media = ImageSequenceMedia(SequencePath("intro", extension="png"))

    assert [p.name for p in media._frame_paths] == ["0001.png", "0002.png", "0003.png"]
    assert media._fps == 15


def test_image_sequence_frame_follows_elapsed_time(frames_dir, fake_ticks):
    media = ImageSequenceMedia(frames_dir, fps=10)  # one frame per 100 ms
    fake_ticks["t"] = 1000
    media.fit((20, 10))
    _wait_for_buffer(media, 10)

    fake_ticks["t"] = 1000
    media.update()
    assert media._shown_frame_idx == 0

    # Updates far apart must not slow playback: 350 ms in is frame 3,
    # even though update() only ran once since frame 0
    fake_ticks["t"] = 1350
    media.update()
    assert media._shown_frame_idx == 3
    assert abs(_shown_red(media) - 60) <= 8  # jpg is lossy
    media.skip()


def test_image_sequence_never_consumes_frames_ahead_of_time(frames_dir, fake_ticks):
    media = ImageSequenceMedia(frames_dir, fps=10)
    fake_ticks["t"] = 0
    media.fit((20, 10))
    _wait_for_buffer(media, 10)

    fake_ticks["t"] = 250
    media.update()
    assert media._shown_frame_idx == 2
    assert media._loader.buffered() == 7  # frames 3..9 still buffered
    media.skip()


def test_image_sequence_finishes_on_time_and_stops_audio(frames_dir, fake_ticks):
    audio = FakeAudio()
    media = ImageSequenceMedia(
        frames_dir, fps=10, audio_path="intro.ogg", audio_manager=audio
    )
    fake_ticks["t"] = 0
    media.fit((20, 10))
    assert audio.played == [("intro.ogg", 0)]

    fake_ticks["t"] = 999
    media.update()
    assert media.is_finished() is False

    fake_ticks["t"] = 1000  # 10 frames at 10 fps
    media.update()
    assert media.is_finished() is True
    assert audio.stopped is True
    media._loader.join(timeout=1)
    assert not media._loader.is_alive()


def test_image_sequence_plays_at_full_opacity_without_fades(frames_dir, fake_ticks):
    media = ImageSequenceMedia(frames_dir, fps=10)
    fake_ticks["t"] = 0
    media.fit((20, 10))
    _wait_for_buffer(media, 10)

    fake_ticks["t"] = 0
    media.update()
    assert media._alpha == 255
    fake_ticks["t"] = 950
    media.update()
    assert media._alpha == 255
    media.skip()


def test_image_sequence_fades_in_from_and_out_to_black(frames_dir, fake_ticks):
    # 10 frames at 10 fps = 1000 ms; 200 ms fades at each end
    media = ImageSequenceMedia(frames_dir, fps=10, fade_in_ms=200, fade_out_ms=200)
    fake_ticks["t"] = 0
    media.fit((20, 10))
    _wait_for_buffer(media, 10)

    fake_ticks["t"] = 100  # halfway into the fade-in
    media.update()
    assert media._alpha == 127

    fake_ticks["t"] = 500  # between the fades
    media.update()
    assert media._alpha == 255
    assert abs(_shown_red(media) - 100) <= 8  # frame 5, full brightness

    fake_ticks["t"] = 900  # halfway into the fade-out
    media.update()
    assert media._alpha == 127
    # drawn over black at half opacity: frame 9 (red 180) comes out at ~90
    assert abs(_shown_red(media) - 90) <= 8

    fake_ticks["t"] = 1000
    media.update()
    assert media.is_finished() is True


def test_image_sequence_skip_stops_loader_blocked_on_full_buffer(
    frames_dir, fake_ticks, monkeypatch
):
    monkeypatch.setattr(ImageSequenceMedia, "_BUFFER_FRAMES", 2)
    audio = FakeAudio()
    media = ImageSequenceMedia(frames_dir, audio_path="intro.ogg", audio_manager=audio)
    fake_ticks["t"] = 0
    media.fit((20, 10))
    _wait_for_buffer(media, 2)  # buffer full: the loader is now waiting to put

    media.skip()

    media._loader.join(timeout=1)
    assert not media._loader.is_alive()
    assert media._loader.buffered() == 0
    assert media.is_finished() is True
    assert audio.stopped is True


# ── _fit_size ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("src", "target", "expected"),
    [
        ((20, 10), (40, 40), (40, 20)),  # width-bound upscale
        ((10, 20), (40, 40), (20, 40)),  # height-bound upscale
        ((100, 50), (20, 20), (20, 10)),  # downscale
        ((30, 30), (30, 30), (30, 30)),  # already fits
        ((3, 2), (10, 10), (10, 6)),  # truncated, not rounded (6.67)
    ],
)
def test_fit_size_keeps_aspect_inside_target(src, target, expected):
    assert _fit_size(src, target) == expected


# ── _FrameLoader ────────────────────────────────────────────────────────


def _wait_until(predicate, timeout_s=2.0):
    deadline = time.monotonic() + timeout_s
    while not predicate():
        assert time.monotonic() < deadline, "condition never became true"
        time.sleep(0.005)


def test_frame_loader_delivers_scaled_frames_in_order(frames_dir):
    paths = sorted(frames_dir.glob("*.jpg"))
    loader = _FrameLoader(paths, buffer_frames=20, put_timeout_s=0.05)
    assert loader.started is False
    loader.start((40, 40))
    _wait_until(lambda: loader.buffered() == 10)

    indices = []
    for _ in range(10):
        idx, surface = loader.get_nowait()
        indices.append(idx)
        assert surface.get_size() == (40, 20)
    assert indices == list(range(10))
    loader.stop()
    loader.join(timeout=1)
    assert not loader.is_alive()


def test_frame_loader_stop_unblocks_a_full_buffer_and_empties_it(frames_dir):
    paths = sorted(frames_dir.glob("*.jpg"))
    loader = _FrameLoader(paths, buffer_frames=2, put_timeout_s=0.05)
    loader.start((20, 10))
    _wait_until(lambda: loader.buffered() == 2)

    loader.stop()

    loader.join(timeout=1)
    assert not loader.is_alive()
    assert loader.buffered() == 0


def test_frame_loader_start_twice_is_rejected(frames_dir):
    loader = _FrameLoader(sorted(frames_dir.glob("*.jpg")), 2, 0.05)
    loader.start((20, 10))
    try:
        with pytest.raises(AssertionError):
            loader.start((20, 10))
    finally:
        loader.stop()
        loader.join(timeout=1)


# ── standard_splash_media ──────────────────────────────────────────────


@pytest.fixture
def display():
    pygame.display.set_mode(
        (1, 1)
    )  # ImageMedia's convert_alpha() needs a display mode set


def test_standard_splash_is_the_publisher_clip_then_the_pygame_logo(display):
    clip, logo = standard_splash_media(FakeAudio())
    assert isinstance(clip, ImageSequenceMedia)
    assert isinstance(logo, ImageMedia)


def test_standard_splash_uses_the_bundled_branding_assets(display):
    """The real shipped assets: all frames found, the frame rate read from
    meta.yaml (the clip is 24 fps, not the 30 fps default), audio present."""
    clip, _logo = standard_splash_media(FakeAudio())

    assert clip._total_frames == 240
    assert clip._fps == 24
    assert (
        clip._audio_path is not None
        and (BRANDING_DIR / "vectorviolet" / "splash.ogg").is_file()
    )
    assert (BRANDING_DIR / "pygame" / "pygame_logo.png").is_file()


def test_standard_splash_plays_through_the_given_audio_manager(display):
    audio = FakeAudio()
    clip, _logo = standard_splash_media(audio)
    clip.fit((32, 18))
    clip.skip()

    assert audio.played == [(str(BRANDING_DIR / "vectorviolet" / "splash.ogg"), 0)]
    assert audio.stopped is True


class MixerMusic:
    """Stands in for pygame.mixer.music, keeping the stream's volume."""

    def __init__(self):
        self.volume = 1.0
        self.playing = False

    def load(self, path):
        pass

    def play(self, loops):
        self.playing = True

    def stop(self):
        self.playing = False

    def pause(self):
        self.playing = False

    def unload(self):
        pass

    def set_volume(self, volume):
        self.volume = volume


@pytest.fixture
def stream(monkeypatch):
    """A fake music stream, with GameAudio's class-wide volumes restored
    after the test."""
    for name in ("_master_volume", "_music_volume", "_sfx_volume"):
        monkeypatch.setattr(GameAudio, name, 1.0)
    monkeypatch.setattr(GameAudio, "_stream_is_clip", False)
    if not pygame.mixer.get_init():
        pygame.mixer.init()
    fake = MixerMusic()
    monkeypatch.setattr(pygame.mixer, "music", fake)
    return fake


@pytest.mark.parametrize(
    ("master", "music", "sfx", "paused", "heard"),
    [
        (0.0, 1.0, 1.0, False, 0.0),
        (1.0, 1.0, 0.0, False, 0.0),
        (1.0, 0.0, 1.0, False, 1.0),
        (1.0, 1.0, 1.0, True, 1.0),
        (0.5, 0.2, 0.8, False, 0.4),
    ],
    ids=["master-0", "sfx-0", "music-0", "music-paused", "master-x-sfx"],
)
def test_standard_splash_clip_follows_the_sfx_volume(
    display, stream, master, music, sfx, paused, heard
):
    audio = GameAudio()
    audio.set_master_volume(master)
    audio.set_music_volume(music)
    audio.set_sfx_volume(sfx)
    if paused:
        audio.pause_music()
    clip, _logo = standard_splash_media(audio)

    clip.fit((32, 18))

    assert stream.playing is True
    assert stream.volume == pytest.approx(heard)
    clip.skip()


@pytest.mark.parametrize("end", ["finish", "skip"])
def test_after_the_clip_music_is_at_the_music_volume_again(
    display, stream, fake_ticks, end
):
    GameAudio.set_music_volume(0.3)
    audio = GameAudio()
    clip, _logo = standard_splash_media(audio)
    fake_ticks["t"] = 0
    clip.fit((32, 18))
    audio.set_sfx_volume(0.6)  # while it plays
    assert stream.volume == pytest.approx(0.6)

    if end == "finish":
        fake_ticks["t"] = 10_000  # 240 frames at 24 fps
        clip.update()
    else:
        clip.skip()

    assert clip.is_finished() is True
    assert stream.playing is False
    assert stream.volume == pytest.approx(0.3)
    audio.set_sfx_volume(0.9)
    assert stream.volume == pytest.approx(0.3)


def test_an_audio_manager_with_play_clip_gets_the_clip(display):
    class ClipAudio(FakeAudio):
        def play_clip(self, path, loops=0):
            self.clips = [(path, loops)]

    audio = ClipAudio()
    clip, _logo = standard_splash_media(audio)
    clip.fit((32, 18))
    clip.skip()

    assert audio.clips == [(str(BRANDING_DIR / "vectorviolet" / "splash.ogg"), 0)]
    assert audio.played == []
    assert audio.stopped is True


def test_standard_splash_keeps_each_items_own_fades_by_default(display):
    clip, logo = standard_splash_media(FakeAudio())
    assert (clip._fade_in_ms, clip._fade_out_ms) == (0, 0)
    assert (logo._fade_in_ms, logo._fade_out_ms) == (1500, 0)


def test_standard_splash_applies_given_fades_to_both_items(display):
    clip, logo = standard_splash_media(FakeAudio(), fade_in_ms=400, fade_out_ms=600)
    assert (clip._fade_in_ms, clip._fade_out_ms) == (400, 600)
    assert (logo._fade_in_ms, logo._fade_out_ms) == (400, 600)


def test_standard_splash_brings_its_own_audio_without_one(display):
    clip, _logo = standard_splash_media()
    assert isinstance(clip._audio_manager, GameAudio)


# ── SplashScreen Tests ─────────────────────────────────────────────────


def test_splash_screen_construction(media_items):
    splash = SplashScreen(media_items)
    assert len(splash._media_items) == 3
    assert splash._index == 0
    assert splash.is_done is False


def test_splash_screen_empty():
    splash = SplashScreen([])
    surface = pygame.Surface((20, 10))
    clock = pygame.time.Clock()
    splash.run(surface, clock, fps=0)
    assert splash.is_done is True


def test_splash_screen_handle_event_skips_current(media_items):
    splash = SplashScreen(media_items)
    splash._media_items[0].fit((20, 10))

    splash.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1))
    assert splash._media_items[0].is_finished() is True


def test_splash_screen_update_advances_sequence(media_items, fake_ticks):
    splash = SplashScreen(media_items)
    surface_size = (20, 10)

    # Start first media
    splash._media_items[0].fit(surface_size)
    fake_ticks["t"] = 0

    # Finish first media
    fake_ticks["t"] = 300
    splash.update(surface_size)

    assert splash._index == 1
    assert splash.is_done is False


def test_splash_screen_completes_all(media_items, fake_ticks):
    splash = SplashScreen(media_items)
    surface_size = (20, 10)

    splash._media_items[0].fit(surface_size)

    for i in range(3):
        fake_ticks["t"] = (i + 1) * 300
        splash.update(surface_size)

    assert splash.is_done is True


def test_escape_skips_only_the_current_media(media_items):
    splash = SplashScreen(media_items)
    splash._media_items[0].fit((20, 10))

    splash.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
    splash.update((20, 10))

    assert splash._media_items[0].is_finished() is True
    assert splash._index == 1
    assert splash.is_done is False


def test_escape_with_skip_completely_ends_the_splash(media_items):
    splash = SplashScreen(media_items, skip_completely=True)
    splash._media_items[0].fit((20, 10))

    splash.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))

    assert splash.is_done is True


def test_run_raises_systemexit_on_quit_event(media_items, monkeypatch):
    splash = SplashScreen(media_items)
    monkeypatch.setattr(pygame.event, "get", lambda: [pygame.event.Event(pygame.QUIT)])
    surface = pygame.Surface((20, 10))

    with pytest.raises(SystemExit):
        splash.run(surface, pygame.time.Clock(), fps=0)


def test_run_advances_through_all_media_via_click(media_items, monkeypatch):
    splash = SplashScreen(media_items)
    monkeypatch.setattr(
        pygame.event,
        "get",
        lambda: [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1)],
    )
    surface = pygame.Surface((20, 10))

    splash.run(surface, pygame.time.Clock(), fps=0)

    assert splash.is_done is True


def test_skip_completely_stops_the_current_media(frames_dir, image_paths, fake_ticks):
    audio = FakeAudio()
    sequence = ImageSequenceMedia(
        frames_dir, audio_path="intro.ogg", audio_manager=audio
    )
    splash = SplashScreen([sequence, ImageMedia(image_paths[0])], skip_completely=True)
    sequence.fit((20, 10))

    splash.skip()

    assert splash.is_done is True
    assert sequence.is_finished() is True
    assert audio.stopped is True
    sequence._loader.join(timeout=1)
    assert not sequence._loader.is_alive()


def test_running_a_finished_splash_again_is_a_no_op(media_items, monkeypatch):
    """A game can show the splash itself and then reach Application.run(),
    which shows it again -- the second run must not index past the end."""
    splash = SplashScreen(media_items)
    monkeypatch.setattr(
        pygame.event,
        "get",
        lambda: [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1)],
    )
    surface = pygame.Surface((20, 10))
    splash.run(surface, pygame.time.Clock(), fps=0)
    assert splash.is_done is True

    splash.run(surface, pygame.time.Clock(), fps=0)  # must not raise

    assert splash.is_done is True


# ── swallow_held_input(): the skip press is consumed whole (#7) ──────────


def test_swallows_the_release_of_a_skip_key_once(media_items):
    splash = SplashScreen(media_items, skip_completely=True)
    splash._media_items[0].fit((20, 10))
    splash.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
    up = pygame.event.Event(pygame.KEYUP, key=pygame.K_SPACE)

    assert splash.swallow_held_input(up) is True
    assert splash.swallow_held_input(up) is False


def test_a_release_seen_by_the_splash_is_not_swallowed_again(media_items):
    splash = SplashScreen(media_items, skip_completely=True)
    splash._media_items[0].fit((20, 10))
    splash.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=3))
    splash.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=3))

    up = pygame.event.Event(pygame.MOUSEBUTTONUP, button=3)
    assert splash.swallow_held_input(up) is False


def test_non_skip_keys_are_not_tracked(media_items):
    splash = SplashScreen(media_items)
    splash.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_a))

    up = pygame.event.Event(pygame.KEYUP, key=pygame.K_a)
    assert splash.swallow_held_input(up) is False


def test_a_new_press_of_a_held_button_ends_its_tracking(media_items):
    """Mouse buttons don't repeat: a second press means the release was
    lost, so that press and its release reach the game."""
    splash = SplashScreen(media_items, skip_completely=True)
    splash._media_items[0].fit((20, 10))
    splash.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1))

    down = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1)
    up = pygame.event.Event(pygame.MOUSEBUTTONUP, button=1)
    assert splash.swallow_held_input(down) is False
    assert splash.swallow_held_input(up) is False


def test_skip_presses_later_in_the_frame_that_ended_the_splash_are_tracked(
    media_items,
):
    splash = SplashScreen(media_items, skip_completely=True)
    splash._media_items[0].fit((20, 10))
    splash.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
    assert splash.is_done
    splash.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))

    up = pygame.event.Event(pygame.KEYUP, key=pygame.K_RETURN)
    assert splash.swallow_held_input(up) is True
