"""Small player settings saved beside the working folder.

The frozen Windows exe and the source checkout both write here, the same
way the slice autosave does. A missing or broken file falls back to the
defaults, so the game still starts.
"""

import json
import os
from pathlib import Path

SETTINGS_NAME = "charter_settings.json"
DEFAULTS = {
    # Pixel-art tiles on the local and region maps. Text glyphs stay
    # available as a fallback and as a player choice.
    "use_tiles": True,
}


def default_settings_path():
    """Settings file in the current working folder, or CHARTER_SETTINGS_PATH."""
    override = os.environ.get("CHARTER_SETTINGS_PATH")
    if override:
        return Path(override)
    return Path.cwd() / SETTINGS_NAME


def load_settings(path=None):
    """Read settings, filling in any missing keys from DEFAULTS."""
    path = Path(path) if path is not None else default_settings_path()
    data = dict(DEFAULTS)
    if not path.is_file():
        return data
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return data
    if not isinstance(loaded, dict):
        return data
    if "use_tiles" in loaded:
        data["use_tiles"] = bool(loaded["use_tiles"])
    return data


def save_settings(data, path=None):
    """Write the known settings keys. Extra keys are ignored."""
    path = Path(path) if path is not None else default_settings_path()
    payload = dict(DEFAULTS)
    payload["use_tiles"] = bool(data.get("use_tiles", DEFAULTS["use_tiles"]))
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def tiles_chosen(path=None):
    """True when the player asked for tiles, even if the sheet later fails."""
    return bool(load_settings(path).get("use_tiles", True))


def set_tiles_chosen(enabled, path=None):
    """Save the tiles/text choice and return the new value."""
    data = load_settings(path)
    data["use_tiles"] = bool(enabled)
    save_settings(data, path)
    return data["use_tiles"]
