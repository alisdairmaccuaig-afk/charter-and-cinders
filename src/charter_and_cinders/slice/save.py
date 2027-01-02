"""One autosave slot for a slice house, stored as JSON.

Permadeath is per character: a dead life is written as an obituary, and
the next load continues as the heir or starts a new house. The house
itself (legacy, family tree, stored gear) persists.
"""

import json
from pathlib import Path

SAVE_NAME = "slice_autosave.json"
LAST_LOAD_WARNING = None

# Every field SliceGame.to_dict writes for a PR #10 save. The viewer and
# game read these on Continue, so a missing or wrong-typed value is treated
# like corrupt JSON.
HOUSE_FIELDS = (
    "house_name",
    "settlement",
    "world_seed",
    "rng_state",
    "local_map",
    "generation",
    "legacy",
    "family",
    "stored_gear",
    "house_coin",
    "player",
    "screen",
    "log",
    "hours",
    "season",
    "actions",
    "line_ended",
    "obituary",
    "pending_heir",
    "seen_enemies",
    "home_menu_armed",
    "gathered_count",
    "kills",
    "house_reputation",
    "first_sales",
    "hints_shown",
    "starving_logged",
    "court_candidates",
    "children",
)
PLAYER_FIELDS = (
    "name",
    "gender",
    "age",
    "born_age",
    "hp",
    "max_hp",
    "hunger",
    "coin",
    "gathering",
    "fighting",
    "gathering_xp",
    "fighting_xp",
    "reputation",
    "trait",
    "x",
    "y",
    "inventory",
    "food",
    "weapon_damage",
    "tool_bonus",
    "bandages",
    "has_tool",
    "has_weapon",
    "married",
    "spouse",
    "spouse_trait",
    "has_child",
    "child_name",
    "deeds",
    "sold",
    "alive",
)
MAP_FIELDS = (
    "width",
    "height",
    "terrain",
    "river",
    "resources",
    "enemies",
    "home_x",
    "home_y",
)
FAMILY_FIELDS = ("name", "generation", "age")
SETTLEMENT_FIELDS = ("id", "name", "x", "y")
ENEMY_FIELDS = ("id", "kind", "x", "y", "hp")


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

    A corrupt file, or valid JSON that is missing a required field, is
    renamed to .bak so the next launch can start a new house instead of
    crashing.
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
    if not save_looks_complete(data):
        _quarantine_save(path)
        return None
    return data


def save_looks_complete(data):
    """True when every required slice field is present and the right type."""
    if not isinstance(data, dict):
        return False
    if any(key not in data for key in HOUSE_FIELDS):
        return False
    if not isinstance(data["house_name"], str) or not data["house_name"]:
        return False
    if not _is_int(data["world_seed"]):
        return False
    if not _rng_looks_complete(data["rng_state"]):
        return False
    if not _settlement_looks_complete(data["settlement"]):
        return False
    if not _map_looks_complete(data["local_map"]):
        return False
    if not _player_looks_complete(data["player"]):
        return False
    if not _family_looks_complete(data["family"]):
        return False
    if not _string_list(data["hints_shown"]):
        return False
    if not _string_list(data["first_sales"]):
        return False
    if not _string_list(data["log"]):
        return False
    if not _string_list(data["stored_gear"]):
        return False
    if not isinstance(data["seen_enemies"], list):
        return False
    if not isinstance(data["court_candidates"], list):
        return False
    if not isinstance(data["children"], list):
        return False
    if not isinstance(data["screen"], str):
        return False
    for key in (
        "generation",
        "legacy",
        "house_coin",
        "hours",
        "season",
        "actions",
        "gathered_count",
        "kills",
        "house_reputation",
    ):
        if not _is_int(data[key]):
            return False
    for key in ("line_ended", "home_menu_armed", "starving_logged"):
        if not isinstance(data[key], bool):
            return False
    if data["obituary"] is not None and not isinstance(data["obituary"], dict):
        return False
    if data["pending_heir"] is not None and not isinstance(data["pending_heir"], dict):
        return False
    for child in data["children"]:
        if not isinstance(child, dict) or not isinstance(child.get("name"), str):
            return False
        if "alive" in child and not isinstance(child["alive"], bool):
            return False
    for candidate in data["court_candidates"]:
        if not isinstance(candidate, dict) or not isinstance(candidate.get("name"), str):
            return False
    return True


def _player_looks_complete(player):
    """The living (or just-dead) character the panel and map will draw."""
    if not isinstance(player, dict):
        return False
    if any(key not in player for key in PLAYER_FIELDS):
        return False
    if not isinstance(player["name"], str) or not player["name"]:
        return False
    if not isinstance(player["gender"], str):
        return False
    if player["trait"] is not None and not isinstance(player["trait"], str):
        return False
    if player["spouse"] is not None and not isinstance(player["spouse"], str):
        return False
    if player["spouse_trait"] is not None and not isinstance(player["spouse_trait"], str):
        return False
    if player["child_name"] is not None and not isinstance(player["child_name"], str):
        return False
    for key in (
        "age",
        "born_age",
        "hp",
        "max_hp",
        "coin",
        "gathering",
        "fighting",
        "gathering_xp",
        "fighting_xp",
        "reputation",
        "x",
        "y",
        "food",
        "weapon_damage",
        "tool_bonus",
        "bandages",
    ):
        if not _is_int(player[key]):
            return False
    if not _is_number(player["hunger"]):
        return False
    if not isinstance(player["inventory"], dict) or not isinstance(player["sold"], dict):
        return False
    if not _string_list(player["deeds"]):
        return False
    for key in ("alive", "married", "has_child", "has_tool", "has_weapon"):
        if not isinstance(player[key], bool):
            return False
    for count in player["inventory"].values():
        if not _is_int(count):
            return False
    return True


def _map_looks_complete(local_map):
    """The local map grids the viewer walks and draws."""
    if not isinstance(local_map, dict):
        return False
    if any(key not in local_map for key in MAP_FIELDS):
        return False
    for key in ("width", "height", "home_x", "home_y"):
        if not _is_int(local_map[key]):
            return False
    width = local_map["width"]
    height = local_map["height"]
    if width < 1 or height < 1:
        return False
    if not _grid_looks_complete(local_map["terrain"], width, height):
        return False
    if not _grid_looks_complete(local_map["river"], width, height):
        return False
    if not _grid_looks_complete(local_map["resources"], width, height):
        return False
    if not isinstance(local_map["enemies"], list):
        return False
    for enemy in local_map["enemies"]:
        if not isinstance(enemy, dict) or any(key not in enemy for key in ENEMY_FIELDS):
            return False
        if not isinstance(enemy["kind"], str):
            return False
        for key in ("id", "x", "y", "hp"):
            if not _is_int(enemy[key]):
                return False
    return True


def _grid_looks_complete(grid, width, height):
    if not isinstance(grid, list) or len(grid) != height:
        return False
    for row in grid:
        if not isinstance(row, list) or len(row) != width:
            return False
    return True


def _family_looks_complete(family):
    """The family tree is a list of people the obituary and Family screen draw."""
    if not isinstance(family, list):
        return False
    for person in family:
        if not isinstance(person, dict):
            return False
        if any(key not in person for key in FAMILY_FIELDS):
            return False
        if not isinstance(person["name"], str):
            return False
        if not _is_int(person["generation"]) or not _is_int(person["age"]):
            return False
    return True


def _settlement_looks_complete(settlement):
    if not isinstance(settlement, dict):
        return False
    if any(key not in settlement for key in SETTLEMENT_FIELDS):
        return False
    if not isinstance(settlement["name"], str):
        return False
    for key in ("id", "x", "y"):
        if not _is_int(settlement[key]):
            return False
    return True


def _rng_looks_complete(rng_state):
    """random.Random.getstate() stored as JSON: version, internals, gauss."""
    if not isinstance(rng_state, list) or len(rng_state) != 3:
        return False
    version, internal, _gauss = rng_state
    if not _is_int(version) or not isinstance(internal, list):
        return False
    return True


def _string_list(value):
    if not isinstance(value, list):
        return False
    return all(isinstance(item, str) for item in value)


def _is_int(value):
    """JSON whole numbers. True and False are not treated as 1 and 0."""
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value):
    """Whole numbers or fractions, such as hunger after a Hardy drain."""
    if isinstance(value, bool):
        return False
    return isinstance(value, (int, float))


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
