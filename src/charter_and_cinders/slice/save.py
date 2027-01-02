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
OPTIONAL_TOP_LEVEL = (
    "house_seed",
    "houses_started",
    "parent_spouse",
    "met_npcs",
    "heir_greeting_done",
    "settlement_visited",
    "pending_birth",
    "rumour_day",
    "rumour_index",
    "heard_rumours",
    "dialogue_history",
    "seen_pages",
)
# PR #10 player records did not store child_gender. Spouse gender arrived with dialogue.
OPTIONAL_PLAYER = ("child_gender", "spouse_gender")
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
    """True when the save matches the nested shape and types of real play."""
    if not isinstance(data, dict):
        return False
    if not _matches(data, save_schema()):
        return False
    if not _map_grids_match_size(data.get("local_map")):
        return False
    return _resource_maps_are_exact(data.get("player"))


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
        _allow_none(player_fields, ("parent", "spouse", "spouse_trait", "spouse_gender",
                                    "child_name", "child_gender", "cause", "child_due_season"))
        family_schema = fields.get("family")
        if family_schema and family_schema[0] == "list" and family_schema[1] and family_schema[1][0] == "dict":
            _allow_none(family_schema[1][1], ("spouse", "trait", "cause", "deed"))
        schema = _flatten_schema(schema)
        fields = schema[1]
        obituary_dict = _dict_fields(fields.get("obituary"))
        if obituary_dict:
            for key in ("heir_coin", "heir_reputation", "heir_items", "taught_skill"):
                if key in obituary_dict and obituary_dict[key][0] != "maybe":
                    obituary_dict[key] = ("maybe", obituary_dict[key])
        _fill_empty_list_types(schema)
        _tighten_schema(schema)
        _SCHEMA = schema
    return _SCHEMA


def _sample_saves():
    """Real saves from first life, succession, later generations and a new house."""
    samples = _fixture_saves()
    samples.extend(_generated_saves())
    return samples


def _fixture_saves():
    """Load committed fixtures when the tests folder is beside the package."""
    folder = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "saves"
    if not folder.is_dir():
        return []
    saves = []
    for path in sorted(folder.glob("*.json")):
        try:
            saves.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            continue
    return saves


def _generated_saves():
    """Fallback samples when fixtures are not installed with the package."""
    from charter_and_cinders.settlements import place_settlements
    from charter_and_cinders.slice.game import new_game, pick_settlement
    from charter_and_cinders.world import World

    world = World(42)
    settlements = place_settlements(world)
    site = pick_settlement(settlements, seed=42)
    fresh = new_game(world, site, "Ashford", seed=42)
    samples = [fresh.to_dict()]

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
    heir_game.start_heir()
    samples.append(heir_game.to_dict())
    heir_game.player["married"] = False
    heir_game.player["has_child"] = False
    heir_game.children = []
    heir_game._die("starvation")
    samples.append(heir_game.to_dict())
    return samples


def _allow_none(fields, keys):
    """These keys are always present, but the game may store None."""
    for key in keys:
        if key not in fields:
            continue
        child = fields[key]
        if child[0] == "maybe":
            inner = child[1]
            if inner[0] != "opt":
                fields[key] = ("maybe", ("opt", inner if inner[0] != "none" else ("str",)))
        elif child[0] == "none":
            fields[key] = ("opt", ("str",))
        elif child[0] != "opt":
            fields[key] = ("opt", child)


def _fill_empty_list_types(schema):
    """Empty sample lists still need a record type, or any item would pass."""
    fields = schema[1]
    _set_list_item(fields, "log", ("str",))
    _set_list_item(fields, "hints_shown", ("str",))
    _set_list_item(fields, "first_sales", ("str",))
    _set_list_item(fields, "stored_gear", ("str",))
    _set_list_item(fields, "seen_enemies", ("number",))
    player = fields["player"][1]
    _set_list_item(player, "deeds", ("str",))
    _set_list_item(fields, "met_npcs", ("str",))
    _set_list_item(fields, "heard_rumours", ("int",))
    _set_list_item(fields, "seen_pages", ("str",))
    if fields.get("dialogue_history"):
        inner = _unwrap(fields["dialogue_history"])
        if inner and inner[0] == "list" and inner[1] is None:
            fields["dialogue_history"] = _replace_unwrapped(
                fields["dialogue_history"],
                ("list", ("dict", {"speaker": ("str",), "text": ("str",)})),
            )
    obituary_dict = _dict_fields(fields.get("obituary"))
    if obituary_dict:
        _set_list_item(obituary_dict, "deeds", ("str",))


def _set_list_item(fields, key, item_schema):
    current = fields.get(key)
    if current and current[0] == "list" and current[1] is None:
        fields[key] = ("list", item_schema)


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
    # Flatten stacked maybe/opt wrappers first. Older saves omit later
    # keys, and stacking those wrappers used to collapse the field to 'any'.
    left = _flatten_schema(left)
    right = _flatten_schema(right)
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
    if left[0] == "maybe":
        if right[0] == "maybe":
            return ("maybe", _merge_schema(left[1], right[1]))
        return ("maybe", _merge_schema(left[1], right))
    if right[0] == "maybe":
        return ("maybe", _merge_schema(left, right[1]))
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
    if kind == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "gender":
        return value in ("male", "female")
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


def _resource_maps_are_exact(player):
    """Inventory and sold must name every resource and no unknown extras."""
    from charter_and_cinders.slice.data import slice_config

    if not isinstance(player, dict):
        return False
    needed = set(slice_config()["resources"])
    for key in ("inventory", "sold"):
        block = player.get(key)
        if not isinstance(block, dict) or set(block) != needed:
            return False
    return True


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


def _unwrap(schema):
    """Peel maybe/opt wrappers until a real type remains."""
    seen = 0
    while schema and schema[0] in ("maybe", "opt") and seen < 12:
        schema = schema[1]
        seen += 1
    return schema


def _dict_fields(schema):
    """Return the dict key map inside optional wrappers, or None."""
    inner = _unwrap(schema)
    if inner and inner[0] == "dict":
        return inner[1]
    return None


def _flatten_schema(schema):
    """Collapse stacked optional wrappers such as opt(opt(dict))."""
    if schema is None:
        return None
    kind = schema[0]
    if kind in ("maybe", "opt"):
        inner = _flatten_schema(schema[1])
        while inner and inner[0] == kind:
            inner = inner[1]
        return (kind, inner)
    if kind == "dict":
        return ("dict", {key: _flatten_schema(child) for key, child in schema[1].items()})
    if kind == "list":
        return ("list", _flatten_schema(schema[1]) if schema[1] is not None else None)
    return schema


def _replace_unwrapped(schema, replacement):
    """Keep maybe/opt wrappers, but swap the inner type."""
    if schema and schema[0] in ("maybe", "opt"):
        return (schema[0], _replace_unwrapped(schema[1], replacement))
    return replacement


def _tighten_schema(schema):
    """Reject wrong types that the merged samples had marked as 'any'."""
    fields = schema[1]
    if "house_seed" in fields:
        fields["house_seed"] = ("maybe", ("opt", ("int",)))
    if "houses_started" in fields:
        fields["houses_started"] = ("maybe", ("int",))
    player = _dict_fields(fields.get("player"))
    if player is not None:
        player["child_gender"] = ("maybe", ("opt", ("gender",)))
        if "spouse_gender" in player or True:
            player["spouse_gender"] = ("maybe", ("opt", ("gender",)))
    if "rumour_day" in fields:
        fields["rumour_day"] = ("maybe", ("opt", ("int",)))
    if "rumour_index" in fields:
        fields["rumour_index"] = ("maybe", ("opt", ("int",)))
    # Dialogue fields arrived after PR #10. Older saves may omit them, but
    # a present value must have the right type, list items and record shape.
    fields["met_npcs"] = ("maybe", ("list", ("str",)))
    fields["heard_rumours"] = ("maybe", ("list", ("int",)))
    fields["seen_pages"] = ("maybe", ("list", ("str",)))
    fields["dialogue_history"] = ("maybe", ("list", ("dict", {
        "speaker": ("str",),
        "text": ("str",),
    })))
    fields["heir_greeting_done"] = ("maybe", ("bool",))
    fields["settlement_visited"] = ("maybe", ("bool",))
    parent = fields.get("parent_spouse")
    if parent is not None:
        fields["parent_spouse"] = ("maybe", ("opt", ("dict", {
            "name": ("str",),
            "gender": ("gender",),
            "alive": ("bool",),
        })))
    pending = fields.get("pending_birth")
    if pending is not None:
        fields["pending_birth"] = ("maybe", ("opt", ("dict", {
            "name": ("str",),
            "gender": ("gender",),
        })))
    obituary_dict = _dict_fields(fields.get("obituary"))
    if obituary_dict:
        obituary_dict["deeds"] = ("list", ("str",))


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
