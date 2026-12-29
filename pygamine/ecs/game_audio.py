"""Music streamed through pygame.mixer.music (looped); SFX on a pool of free
channels.

An opinionated convenience layer on top of pygame.mixer and
pygame.mixer.music: named music/SFX APIs plus music pause/resume/toggle
state the mixer has no opinion on.

Music streams from the file through pygame.mixer.music instead of being
decoded into a mixer.Sound: no startup stall and no decoded copy of the track
in memory. It is the mixer's one music stream, separate from the channels, so
mixer.stop(), mixer.pause() and mixer.fadeout() don't touch it.

Channel layout:

- 0 (MUSIC_CHANNEL): no longer used by the music. Still reserved, so no SFX
  ever lands on it and games' channel numbers (1, 2) stay as they were.
- 1 and 2: reserved too and left alone by play_sfx(). 1 is the old shared
  SFX_CHANNEL; both stay free for a game's own SoundManager use (e.g. a
  dedicated alert channel). They're outside the SFX pool, so set_sfx_volume()
  only keeps channel 1 in step for backward compatibility.
- RESERVED_CHANNELS onwards: the SFX pool. Each play_sfx() takes a free
  channel from it, so sounds play side by side instead of cutting each other
  off. When every pool channel is busy, the new sound is dropped (or, with
  configure_sfx(steal_oldest=True), replaces the oldest SFX). The SFX volume is applied to every pool channel, including ones already
  playing.

Volumes: a master volume scales both the music and the SFX. What you hear is
master_volume() * music_volume() for the music and master_volume() *
sfx_volume() for every SFX (pool channels and channel 1), applied live,
including sounds already playing. music_volume() and sfx_volume() return the
values the game set, not multiplied by master, so settings sliders can show
them as they are. A game that plays on a reserved channel of its own (2, say)
sets that channel's volume itself: use effective_sfx_volume() for it so the
master volume applies there too.

A one-shot clip too long to decode up front (the splash's sound) is a sound
effect that streams: play_clip() puts it on the music stream at
effective_sfx_volume(), and SFX volume changes reach it while it's there. It
takes the place of any music; play_music() and stop_music() put the stream
back on the music volume.

The mixer is process-global, so the volumes and the SFX settings (pool size,
what happens when the pool is full) are class-level too, shared by every
GameAudio.
"""

from __future__ import annotations

import errno
import os
from typing import ClassVar, Union

from pygame import mixer

from pygamine import web
from pygamine.util.math_utils import clamp01

# Music no longer plays on a channel; kept so the channel stays reserved and
# existing imports keep working.
MUSIC_CHANNEL = 0
# The old shared SFX channel. play_sfx() no longer uses it; kept reserved
# (and at the SFX volume) so code that played on it directly still works.
SFX_CHANNEL = 1
# Channels 0..RESERVED_CHANNELS-1 are kept out of the SFX pool.
RESERVED_CHANNELS = 3
DEFAULT_SFX_CHANNELS = 16

PathArg = Union[str, "os.PathLike[str]"]


class GameAudio:
    # Volumes, shared by every instance: the mixer is global. Each is the
    # value set (0-1); the channels play at master * music / master * SFX.
    _master_volume: ClassVar[float] = 1.0
    _music_volume: ClassVar[float] = 1.0
    # True while the music stream holds a play_clip() clip, which plays at the
    # SFX volume. Class-wide like the stream itself: one instance may play it
    # and another change a volume or stop it.
    _stream_is_clip: ClassVar[bool] = False
    # SFX state, shared by every instance too.
    _sfx_volume: ClassVar[float] = 1.0
    _sfx_channels: ClassVar[int] = DEFAULT_SFX_CHANNELS
    _steal_oldest: ClassVar[bool] = False
    _max_copies_per_sound: ClassVar[int | None] = None
    # Decoded sounds by path, and the mixer settings they were decoded for.
    _sounds: ClassVar[dict[str, mixer.Sound]] = {}
    _sounds_mixer_init: ClassVar[tuple | None] = None
    # Pool channel index -> play order, to find the oldest playing SFX.
    _play_order: ClassVar[dict[int, int]] = {}
    _play_count: ClassVar[int] = 0

    def __init__(
        self,
        music_path: PathArg | None = None,
        autoplay: bool = True,
        *,
        sfx_channels: int | None = None,
        steal_oldest: bool | None = None,
        max_copies_per_sound: int | None = None,
    ) -> None:
        """The SFX keyword arguments are passed to configure_sfx(); left as
        None, each keeps its current (class-wide) setting."""
        self._music_paused = False
        GameAudio.configure_sfx(
            channels=sfx_channels,
            steal_oldest=steal_oldest,
            max_copies_per_sound=max_copies_per_sound,
        )
        if music_path is not None and autoplay:
            self.play_music(music_path)

    # ── music ─────────────────────────────────────────────────────────────────

    def play_music(self, path: PathArg, loops: int = -1) -> None:
        """Streams the file through pygame.mixer.music at the effective music
        volume, replacing any music playing. loops is how many extra times it
        repeats after the first play; -1 loops forever. If the file can't be
        loaded this raises and the music already playing (and its paused
        state) is left as it was."""
        self._stream(path, loops, is_clip=False)

    def play_clip(self, path: PathArg, loops: int = 0) -> None:
        """Like play_music(), for a sound effect that has to stream: it plays
        at the effective SFX volume instead, once by default. It uses the music
        stream, so it replaces the music and stop_music() ends it. Pausing the
        music beforehand doesn't silence it."""
        self._stream(path, loops, is_clip=True)

    def _stream(self, path: PathArg, loops: int, *, is_clip: bool) -> None:
        file = os.fspath(path)
        # Checked here, not left to mixer.music.load(): in the browser pygbag's
        # load() stops the current track first and treats a path that is not a
        # file as a URL to fetch, so a missing file would silence the music
        # without raising.
        if not os.path.isfile(file):
            raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), file)
        mixer.music.load(file)
        GameAudio._stream_is_clip = is_clip  # only once the load has succeeded
        GameAudio._apply_music_volume()
        # Desktop pygame's mixer.music.play(n) counts total plays for n >= 1
        # (Channel.play counts extra repeats). In the browser pygbag replaces
        # mixer.music with its own player, which counts extra repeats, so loops
        # passes through unchanged there.
        mixer.music.play(loops if web.is_web() or loops <= 0 else loops + 1)
        self._music_paused = False

    def pause_music(self) -> None:
        if self._music_paused:
            return
        mixer.music.pause()
        self._music_paused = True

    def resume_music(self) -> None:
        if not self._music_paused:
            return
        mixer.music.unpause()
        self._music_paused = False

    def stop_music(self) -> None:
        """Stops the music outright and unloads the file -- unlike
        pause_music(), there's nothing left to resume."""
        mixer.music.stop()
        mixer.music.unload()
        self._music_paused = False
        if GameAudio._stream_is_clip:
            # Don't leave the SFX volume on the stream for whoever uses
            # mixer.music next.
            GameAudio._stream_is_clip = False
            GameAudio._apply_music_volume()

    def toggle_music(self) -> None:
        if self._music_paused:
            self.resume_music()
        else:
            self.pause_music()

    @property
    def is_music_paused(self) -> bool:
        return self._music_paused

    # ── sfx ───────────────────────────────────────────────────────────────────

    @classmethod
    def configure_sfx(
        cls,
        *,
        channels: int | None = None,
        steal_oldest: bool | None = None,
        max_copies_per_sound: int | None = None,
    ) -> None:
        """Sets up the SFX pool. Arguments left as None keep their setting.

        channels: how many SFX can play at once (default 16).
        steal_oldest: when every pool channel is busy, False (the default)
            drops the new sound; True stops the SFX that has played longest
            and plays the new one in its place.
        max_copies_per_sound: at most this many copies of one sound file play
            at once (off by default; pass 0 to turn it off again). At the
            limit, steal_oldest decides again: drop the new one (default),
            or restart the oldest copy.
        """
        if channels is not None:
            if channels < 1:
                raise ValueError(f"channels must be at least 1, got {channels}")
            cls._sfx_channels = channels
        if steal_oldest is not None:
            cls._steal_oldest = steal_oldest
        if max_copies_per_sound is not None:
            if max_copies_per_sound < 0:
                raise ValueError(
                    f"max_copies_per_sound can't be negative, got {max_copies_per_sound}"
                )
            cls._max_copies_per_sound = max_copies_per_sound or None
        if channels is not None and mixer.get_init():
            mixer.set_num_channels(RESERVED_CHANNELS + cls._sfx_channels)
            mixer.set_reserved(RESERVED_CHANNELS)
            cls._apply_sfx_volume()

    @classmethod
    def play_sfx(cls, path: PathArg) -> mixer.Channel | None:
        """Plays a sound effect on a free pool channel, at the SFX volume.

        Returns the channel it plays on, or None if it was dropped (every
        channel busy, or the per-sound limit reached, with steal_oldest off).
        Callable on the class or an instance.
        """
        cls._ensure_pool()
        sound = cls._load(path)
        index = cls._pick_channel(sound)
        if index is None:
            return None
        channel = mixer.Channel(index)
        channel.set_volume(cls.effective_sfx_volume())
        channel.play(sound)
        cls._play_count += 1
        cls._play_order[index] = cls._play_count
        return channel

    @classmethod
    def _pool(cls) -> range:
        return range(RESERVED_CHANNELS, mixer.get_num_channels())

    @classmethod
    def _ensure_pool(cls) -> None:
        """The mixer resets to 8 channels and no reservations on (re)init."""
        if mixer.get_num_channels() < RESERVED_CHANNELS + cls._sfx_channels:
            mixer.set_num_channels(RESERVED_CHANNELS + cls._sfx_channels)
        mixer.set_reserved(RESERVED_CHANNELS)

    @classmethod
    def _load(cls, path: PathArg) -> mixer.Sound:
        """Each file is decoded once; the cache is dropped if the mixer is
        reinitialised with other settings."""
        init = mixer.get_init()
        if init != cls._sounds_mixer_init:
            cls._sounds = {}
            cls._sounds_mixer_init = init
        key = os.fspath(path)
        sound = cls._sounds.get(key)
        if sound is None:
            sound = cls._sounds[key] = mixer.Sound(key)
        return sound

    @classmethod
    def _play_order_of(cls, index: int) -> int:
        # Channels play_sfx() didn't start count as the oldest.
        return cls._play_order.get(index, 0)

    @classmethod
    def _pick_channel(cls, sound: mixer.Sound) -> int | None:
        busy = [i for i in cls._pool() if mixer.Channel(i).get_busy()]
        if cls._max_copies_per_sound is not None:
            copies = [i for i in busy if mixer.Channel(i).get_sound() is sound]
            if len(copies) >= cls._max_copies_per_sound:
                return (
                    min(copies, key=cls._play_order_of) if cls._steal_oldest else None
                )
        busy_set = set(busy)
        for i in cls._pool():
            if i not in busy_set:
                return i
        if not cls._steal_oldest:
            return None
        return min(busy, key=cls._play_order_of)

    # ── volume ──────────────────────────────────────────────────────────────

    @classmethod
    def master_volume(cls) -> float:
        """The master volume set (0-1, default 1.0)."""
        return cls._master_volume

    @classmethod
    def music_volume(cls) -> float:
        """The music volume set (0-1, default 1.0), not multiplied by the
        master volume. It's the value set, not read back from the mixer, so
        a volume set on mixer.music directly isn't reflected here."""
        return cls._music_volume

    @classmethod
    def sfx_volume(cls) -> float:
        """The SFX volume set (0-1, default 1.0), not multiplied by the
        master volume."""
        return cls._sfx_volume

    @classmethod
    def effective_music_volume(cls) -> float:
        """What the music plays at: master_volume() * music_volume()."""
        return cls._master_volume * cls._music_volume

    @classmethod
    def effective_sfx_volume(cls) -> float:
        """What SFX play at: master_volume() * sfx_volume(). A game that plays
        on a reserved channel of its own sets that channel to this, so the
        master volume applies there too."""
        return cls._master_volume * cls._sfx_volume

    @staticmethod
    def set_master_volume(volume: float) -> None:
        """Scales the music and every SFX, including ones already playing.
        Clamped to 0-1."""
        GameAudio._master_volume = clamp01(volume)
        GameAudio._apply_music_volume()
        GameAudio._apply_sfx_volume()

    @staticmethod
    def set_music_volume(volume: float) -> None:
        """Applies to the music at once. Clamped to 0-1."""
        GameAudio._music_volume = clamp01(volume)
        GameAudio._apply_music_volume()

    @staticmethod
    def set_sfx_volume(volume: float) -> None:
        """Applies to every SFX, including ones already playing and a
        play_clip() clip. Clamped to 0-1."""
        GameAudio._sfx_volume = clamp01(volume)
        GameAudio._apply_sfx_volume()
        if GameAudio._stream_is_clip:
            GameAudio._apply_music_volume()

    @classmethod
    def _apply_music_volume(cls) -> None:
        if not mixer.get_init():
            return
        mixer.music.set_volume(
            cls.effective_sfx_volume()
            if cls._stream_is_clip
            else cls.effective_music_volume()
        )

    @classmethod
    def _apply_sfx_volume(cls) -> None:
        if not mixer.get_init():
            return
        volume = cls.effective_sfx_volume()
        for i in (SFX_CHANNEL, *cls._pool()):
            mixer.Channel(i).set_volume(volume)
