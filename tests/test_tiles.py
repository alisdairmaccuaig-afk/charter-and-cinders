"""Checks for the pixel-art tile sheet, variants and text fallback."""

import json
from pathlib import Path

import tcod
import tcod.event

from charter_and_cinders.settings import load_settings, save_settings, set_tiles_chosen
from charter_and_cinders.settlement_ui import WINDOW_COLUMNS, WINDOW_ROWS
from charter_and_cinders.slice.viewer import SliceViewer
from charter_and_cinders.tiles import (
    game_tile_names,
    has_tile,
    load_tiles,
    missing_names,
    reset_tiles,
    terrain_variant,
    tile_info,
    tiles_ready,
)
from charter_and_cinders.viewer import Viewer


def setup_function():
    reset_tiles()


def teardown_function():
    reset_tiles()


def test_tileset_json_loads():
    assert load_tiles()
    assert tiles_ready()
    info = tile_info("terrain.woods.1")
    assert info["w"] == 1 and info["h"] == 1
    church = tile_info("building.church")
    assert church["w"] == 3 and church["h"] == 4
    stone = tile_info("feature.standing_stone")
    assert stone["h"] == 2


def test_every_game_name_resolves_or_falls_back():
    assert load_tiles()
    missing = []
    for name in game_tile_names():
        if not has_tile(name):
            missing.append(name)
    # Aliases cover player and workshop. Anything else must be on the sheet
    # or the map keeps the text glyph for that cell.
    assert missing == []
    assert has_tile("player")
    assert has_tile("building.workshop")
    assert not has_tile("not.a.real.tile")
    assert "not.a.real.tile" in missing_names()


def test_terrain_variant_is_deterministic():
    first = [terrain_variant(x, y, 42) for y in range(8) for x in range(8)]
    second = [terrain_variant(x, y, 42) for y in range(8) for x in range(8)]
    assert first == second
    assert set(first) <= {1, 2, 3}
    # A different seed is allowed to pick a different picture, but each
    # cell still stays inside 1..3.
    other = terrain_variant(3, 5, 7)
    assert other in (1, 2, 3)
    assert terrain_variant(3, 5, 42) == terrain_variant(3, 5, 42)


def test_missing_sheet_falls_back_to_text(tmp_path, monkeypatch):
    reset_tiles()
    empty = tmp_path / "tiles"
    empty.mkdir()
    monkeypatch.setattr("charter_and_cinders.tiles.tiles_dir", lambda: empty)
    assert not load_tiles()
    assert not tiles_ready()
    assert not has_tile("terrain.woods.1")

    viewer = SliceViewer(seed=42)
    viewer.house_name = "Ashford"
    viewer.start_new()
    viewer.use_tiles = True
    assert not viewer.tiles_on()
    console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
    viewer.draw(console)
    # The local map still draws the old hill and resource glyphs.
    text = "".join(chr(int(console.ch[y, x])) for y in range(1, 10) for x in range(10))
    assert "n" in text or "≡" in text or "@" in text


def test_tiles_choice_is_saved(tmp_path, monkeypatch):
    path = tmp_path / "charter_settings.json"
    monkeypatch.setenv("CHARTER_SETTINGS_PATH", str(path))
    assert load_settings(path)["use_tiles"] is True
    set_tiles_chosen(False, path)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["use_tiles"] is False
    assert load_settings(path)["use_tiles"] is False
    save_settings({"use_tiles": True}, path)
    assert load_settings(path)["use_tiles"] is True


def test_slice_t_toggles_tiles_and_region_k_does(tmp_path, monkeypatch):
    path = tmp_path / "charter_settings.json"
    monkeypatch.setenv("CHARTER_SETTINGS_PATH", str(path))
    set_tiles_chosen(True, path)

    viewer = SliceViewer(seed=42)
    viewer.house_name = "Ashford"
    viewer.start_new()
    keys = tcod.event.KeySym
    assert viewer.use_tiles is True
    viewer.handle_key(keys.T, keys)
    assert viewer.use_tiles is False
    assert load_settings(path)["use_tiles"] is False
    viewer.handle_key(keys.T, keys)
    assert viewer.use_tiles is True

    world = Viewer(42)
    world.use_tiles = True
    world.set_zoom("region")
    world.toggle_tiles()
    assert world.use_tiles is False
    assert load_settings(path)["use_tiles"] is False


def test_package_includes_the_tile_sheet():
    root = Path(__file__).resolve().parents[1]
    folder = root / "src" / "charter_and_cinders" / "assets" / "tiles"
    assert (folder / "tileset_20.png").is_file()
    assert (folder / "tileset_20.json").is_file()
