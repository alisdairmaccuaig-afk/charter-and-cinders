"""One autosave slot for a slice house, stored as JSON.

Permadeath is per character: a dead life is written as an obituary, and
the next load continues as the heir or starts a new house. The house
itself (legacy, family tree, stored gear) persists.
"""

import json
from pathlib import Path

SAVE_NAME = "slice_autosave.json"
LAST_LOAD_WARNING = None
# PR #10 saves do not have these two fields. Later houses still load.
OPTIONAL_TOP_LEVEL = ("house_seed", "houses_started")
# PR #10 player records did not store child_gender.
OPTIONAL_PLAYER = ("child_gender",)
_SCHEMA = None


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
    """True when the save matches a fresh game's nested shape and types."""
    if not isinstance(data, dict):
        return False
    if not _matches(data, save_schema()):
        return False
    return _map_grids_match_size(data.get("local_map"))


def save_schema():
    """Schema built from real slice saves, including heir and family records."""
    global _SCHEMA
    if _SCHEMA is None:
        schema = None
        for sample in _sample_saves():
            schema = _merge_schema(schema, _schema_of(sample))
        # house_seed and houses_started arrived after PR #10.
        fields = schema[1]
        for key in OPTIONAL_TOP_LEVEL:
            if key in fields and fields[key][0] != "maybe":
                fields[key] = ("maybe", fields[key])
        player_fields = fields["player"][1]
        for key in OPTIONAL_PLAYER:
            if key in player_fields and player_fields[key][0] != "maybe":
                player_fields[key] = ("maybe", player_fields[key])
        _SCHEMA = schema
    return _SCHEMA


def _sample_saves():
    """A fresh house, a settlement-ready house, and a house with an heir waiting."""
    from charter_and_cinders.settlements import place_settlements
    from charter_and_cinders.slice.game import new_game, pick_settlement
    from charter_and_cinders.world import World

    world = World(42)
    settlements = place_settlements(world)
    site = pick_settlement(settlements, seed=42)
    fresh = new_game(world, site, "Ashford", seed=42)
    samples = [fresh.to_dict()]

    settled = new_game(world, site, "Ashford", seed=42)
    settled.screen = "settlement"
    settled.court_candidates_ready()
    samples.append(settled.to_dict())

    heir_game = new_game(world, site, "Ashford", seed=43)
    heir_game.player["married"] = True
    heir_game.player["spouse"] = "Cait"
    heir_game.player["spouse_trait"] = "Hardy"
    heir_game.player["has_child"] = True
    heir_game.player["child_name"] = "Duncan"
    heir_game.player["child_gender"] = "male"
    heir_game.children = [{"name": "Duncan", "gender": "male", "alive": True}]
    heir_game._die("wolf")
    samples.append(heir_game.to_dict())
    return samples


def _schema_of(value):
    """Describe one JSON value: type, dict keys, or list items."""
    if value is None:
        return ("none",)
    if isinstance(value, bool):
        return ("bool",)
    if isinstance(value, (int, float)):
        return ("number",)
    if isinstance(value, str):
        return ("str",)
    if isinstance(value, dict):
        return ("dict", {key: _schema_of(item) for key, item in value.items()})
    if isinstance(value, list):
        item = None
        for entry in value:
            item = _merge_schema(item, _schema_of(entry))
        return ("list", item)
    return ("any",)


def _merge_schema(left, right):
    """Combine two samples so optional None fields stay optional."""
    if left is None:
        return right
    if right is None:
        return left
    if left == right:
        return left
    if left[0] == "none":
        return ("opt", right)
    if right[0] == "none":
        return ("opt", left)
    if left[0] == "opt":
        return ("opt", _merge_schema(left[1], right))
    if right[0] == "opt":
        return ("opt", _merge_schema(left, right[1]))
    if left[0] == "dict" and right[0] == "dict":
        keys = set(left[1]) | set(right[1])
        merged = {}
        for key in keys:
            if key in left[1] and key in right[1]:
                merged[key] = _merge_schema(left[1][key], right[1][key])
            elif key in left[1]:
                merged[key] = ("maybe", left[1][key])
            else:
                merged[key] = ("maybe", right[1][key])
        return ("dict", merged)
    if left[0] == "list" and right[0] == "list":
        return ("list", _merge_schema(left[1], right[1]))
    if left[0] == "number" and right[0] == "number":
        return ("number",)
    return ("any",)


def _matches(value, schema):
    """True when value has every required nested key and a matching type."""
    if schema is None:
        return True
    kind = schema[0]
    if kind == "opt":
        return value is None or _matches(value, schema[1])
    if kind == "maybe":
        return _matches(value, schema[1])
    if kind == "none":
        return value is None
    if kind == "any":
        return True
    if kind == "bool":
        return isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == "str":
        return isinstance(value, str)
    if kind == "dict":
        if not isinstance(value, dict):
            return False
        for key, child in schema[1].items():
            optional = child[0] == "maybe"
            if key not in value:
                if optional:
                    continue
                return False
            if not _matches(value[key], child):
                return False
        return True
    if kind == "list":
        if not isinstance(value, list):
            return False
        return all(_matches(item, schema[1]) for item in value)
    return False


def _map_grids_match_size(local_map):
    """Terrain, river and resources must be full width x height grids."""
    if not isinstance(local_map, dict):
        return False
    width = local_map.get("width")
    height = local_map.get("height")
    if not isinstance(width, int) or not isinstance(height, int):
        return False
    for key in ("terrain", "river", "resources"):
        grid = local_map.get(key)
        if not isinstance(grid, list) or len(grid) != height:
            return False
        for row in grid:
            if not isinstance(row, list) or len(row) != width:
                return False
    return True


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
