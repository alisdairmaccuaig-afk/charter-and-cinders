"""One autosave slot for a slice house, stored as JSON.

Permadeath is per character: a dead life is written as an obituary, and
the next load continues as the heir or starts a new house. The house
itself (legacy, family tree, stored gear) persists.
"""

import json
from pathlib import Path

SAVE_NAME = "slice_autosave.json"
LAST_LOAD_WARNING = None


def default_save_path():
    """Autosave beside the current working folder, so a frozen exe can write it."""
    return Path.cwd() / SAVE_NAME


def save_game(state, path=None):
    """Write the whole slice state to the autosave slot."""
    path = Path(path) if path is not None else default_save_path()
    path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    return path


def load_game(path=None):
    """Read the autosave slot, or return None if there is no usable save.

    A corrupt or unreadable file is renamed to .bak so the next launch
    can start a new house instead of crashing.
    """
    global LAST_LOAD_WARNING
    LAST_LOAD_WARNING = None
    path = Path(path) if path is not None else default_save_path()
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        _quarantine_save(path)
        return None
    needed = ("player", "local_map", "rng_state", "house_name")
    if not isinstance(data, dict) or any(key not in data for key in needed):
        _quarantine_save(path)
        return None
    player = data.get("player")
    player_needed = (
        "name", "alive", "x", "y", "hp", "max_hp", "hunger", "coin", "inventory",
        "age", "gathering", "fighting", "reputation", "trait", "food", "bandages",
        "has_tool", "has_weapon", "spouse", "has_child",
    )
    if not isinstance(player, dict) or any(key not in player for key in player_needed):
        _quarantine_save(path)
        return None
    local_map = data.get("local_map")
    map_needed = ("width", "height", "terrain", "river", "resources", "enemies", "home_x", "home_y")
    if not isinstance(local_map, dict) or any(key not in local_map for key in map_needed):
        _quarantine_save(path)
        return None
    return data


def _quarantine_save(path):
    """Move a bad autosave aside and leave a warning for the start screen."""
    backup = path.with_suffix(path.suffix + ".bak")
    try:
        if backup.exists():
            backup.unlink()
        path.replace(backup)
    except OSError:
        pass
    global LAST_LOAD_WARNING
    LAST_LOAD_WARNING = f"Warning: the slice autosave was unreadable and was renamed to {backup.name}."
    print(LAST_LOAD_WARNING)


def clear_save(path=None):
    """Delete the autosave slot if it exists."""
    path = Path(path) if path is not None else default_save_path()
    if path.is_file():
        path.unlink()
