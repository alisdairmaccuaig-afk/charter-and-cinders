"""Find optional browser assets such as the title picture and title theme.

The Audio Engineer can drop a theme at assets/audio/title.ogg.
The Lead Artist can drop a title picture at assets/images/title.jpg.
If a file is missing, the game still runs: silent, with a plain title screen.
"""

import sys
from pathlib import Path

TITLE_AUDIO_NAMES = ("title.ogg",)
TITLE_IMAGE_NAMES = ("title.jpg", "title.jpeg", "title.png")


def candidate_roots(extra_roots=None, include_defaults=True):
    """Folders that may contain the assets/ directory."""
    roots = []
    if extra_roots:
        roots.extend(Path(root) for root in extra_roots)
    if not include_defaults:
        return roots
    here = Path(__file__).resolve()
    # Package lives in src/charter_and_cinders, so the repo root is two levels up.
    roots.append(here.parents[2])
    roots.append(Path.cwd())
    # pygbag unpacks the app next to main.py, which is the working folder.
    roots.append(here.parent)
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            roots.append(Path(meipass))
        roots.append(Path(sys.executable).resolve().parent)
    unique = []
    for root in roots:
        if root not in unique:
            unique.append(root)
    return unique


def find_asset(relative_parts, extra_roots=None, include_defaults=True):
    """Return the first existing path for an asset, or None."""
    relative = Path(*relative_parts)
    for root in candidate_roots(extra_roots, include_defaults):
        path = root / relative
        if path.is_file():
            return path
        # Also allow the file to sit directly in an assets folder that was
        # copied next to the web entry point.
        nested = root / "assets" / Path(*relative_parts[1:]) if relative_parts[0] == "assets" else None
        if nested is not None and nested.is_file():
            return nested
    return None


def find_title_audio(extra_roots=None, include_defaults=True):
    """Path to the title theme, or None if the file is missing."""
    for name in TITLE_AUDIO_NAMES:
        found = find_asset(("assets", "audio", name), extra_roots, include_defaults)
        if found is not None:
            return found
    return None


def find_title_image(extra_roots=None, include_defaults=True):
    """Path to the title picture, or None if the file is missing."""
    for name in TITLE_IMAGE_NAMES:
        found = find_asset(("assets", "images", name), extra_roots, include_defaults)
        if found is not None:
            return found
    return None
