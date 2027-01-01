"""Optional sound for Charter & Cinders.

tcod has no audio of its own, so this module uses pygame-ce's mixer when
that package is installed. If pygame-ce is missing, or the computer has no
sound device (as in CI), every call quietly does nothing.

The audio team drops files into assets/audio/:
  title.ogg         looping title theme (also title_theme.ogg)
  war.ogg           looping war theme (also war_theme.ogg)
  industry.ogg      looping industry waltz (also industry_theme.ogg)
  sfx/<name>.ogg    one-shot sound effects, played by name

Call play_music("title"), play_music("war") or play_music("industry").
Nothing in the game starts war or industry yet; those names are ready
for later steps.
"""

import os
from pathlib import Path

# Theme names the rest of the game can ask for.
TRACKS = {
    "title": ("title.ogg", "title_theme.ogg"),
    "war": ("war.ogg", "war_theme.ogg"),
    "industry": ("industry.ogg", "industry_theme.ogg"),
}

# Short fade when swapping themes. pygame's music channel can fade out,
# then fade the next track in. A true overlap is not available there.
CROSSFADE_MS = 400

_mixer = None
_ready = False
_muted = False
_current_track = None
_sounds = {}
_extra_dirs = []


def _repo_root():
    """Folder that holds assets/, walking up from this file."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "assets").is_dir() or (parent / "pyproject.toml").is_file():
            return parent
    return Path.cwd()


def audio_dirs():
    """Folders searched for music and sound effects."""
    root = _repo_root()
    folders = [
        root / "assets" / "audio",
        Path.cwd() / "assets" / "audio",
    ]
    for folder in _extra_dirs:
        if folder not in folders:
            folders.append(folder)
    return folders


def add_audio_dir(folder):
    """Search one more folder for music. The browser build uses this after a download."""
    path = Path(folder)
    if path not in _extra_dirs:
        _extra_dirs.append(path)


def track_names():
    """Registered looping themes: title, war and industry."""
    return tuple(TRACKS)


def current_track():
    """Name of the theme last requested, or None."""
    return _current_track


def _find_track(name):
    """Return the first existing file for a theme name, or None."""
    filenames = TRACKS.get(name, (f"{name}.ogg", f"{name}_theme.ogg"))
    for folder in audio_dirs():
        for filename in filenames:
            path = folder / filename
            if path.is_file():
                return path
    return None


def _find_sfx(name):
    """Return the first existing sound-effect file for `name`, or None."""
    for folder in audio_dirs():
        for suffix in (".ogg", ".wav"):
            path = folder / "sfx" / f"{name}{suffix}"
            if path.is_file():
                return path
    return None


def init_audio():
    """Start the mixer if we can. Safe to call more than once."""
    global _mixer, _ready
    if _ready:
        return True
    if _mixer is False:
        return False
    try:
        import pygame
    except ImportError:
        _mixer = False
        return False
    try:
        # Dummy video is already used by the tests; dummy audio keeps CI quiet.
        if os.environ.get("SDL_VIDEODRIVER") == "dummy":
            os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        pygame.mixer.init()
        _mixer = pygame.mixer
        _ready = True
        return True
    except Exception:
        # No device, dummy driver refused, or mixer libraries missing.
        _mixer = False
        _ready = False
        return False


def is_ready():
    """True when music and sound effects can actually play."""
    return bool(_ready)


def is_muted():
    return _muted


def set_muted(muted):
    """Turn sound off or on. Remembered even if the mixer never started."""
    global _muted
    _muted = bool(muted)
    if not init_audio():
        return
    try:
        if _muted:
            _mixer.music.pause()
        else:
            _mixer.music.unpause()
    except Exception:
        pass


def toggle_mute():
    """Flip mute and return the new state."""
    set_muted(not _muted)
    return _muted


def play_music(name="title", loops=-1, fade_ms=CROSSFADE_MS):
    """Switch to a looping theme by name: 'title', 'war' or 'industry'.

    If another theme is already playing, it fades out and the new one
    fades in. Missing files, mute, or a silent fallback all do nothing.
    """
    global _current_track
    if name not in TRACKS:
        return False
    previous = _current_track
    _current_track = name
    if _muted or not init_audio():
        return False
    path = _find_track(name)
    if path is None:
        return False
    try:
        playing = False
        try:
            playing = bool(_mixer.music.get_busy())
        except Exception:
            playing = previous is not None
        if playing and previous != name and fade_ms > 0:
            try:
                _mixer.music.fadeout(int(fade_ms))
            except Exception:
                _mixer.music.stop()
        _mixer.music.load(str(path))
        if fade_ms > 0:
            _mixer.music.play(loops, fade_ms=int(fade_ms))
        else:
            _mixer.music.play(loops)
        return True
    except Exception:
        return False


def stop_music():
    if not _ready:
        return
    try:
        _mixer.music.stop()
    except Exception:
        pass


def play_sfx(name):
    """Play a one-shot sound effect by name, for example play_sfx('click')."""
    if _muted or not init_audio():
        return False
    path = _find_sfx(name)
    if path is None:
        return False
    try:
        sound = _sounds.get(name)
        if sound is None:
            sound = _mixer.Sound(str(path))
            _sounds[name] = sound
        sound.play()
        return True
    except Exception:
        return False


def shutdown_audio():
    """Stop playback and close the mixer."""
    global _ready, _mixer, _sounds, _current_track
    stop_music()
    if _ready and _mixer:
        try:
            _mixer.quit()
        except Exception:
            pass
    _ready = False
    _sounds = {}
    _current_track = None
