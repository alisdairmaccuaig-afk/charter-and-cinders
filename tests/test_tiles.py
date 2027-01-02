"""Checks for the pixel-art tile sheet, variants and text fallback."""

import json
from pathlib import Path

import tcod
import tcod.event

from charter_and_cinders.settings import load_settings, save_settings, set_tiles_chosen
from charter_and_cinders.settlement_ui import WINDOW_COLUMNS, WINDOW_ROWS
from charter_and_cinders.slice.viewer import SliceViewer
from charter_and_cinders.tiles import (
    ENEMY_RING,
    PLATE_COLOUR,
    PLAYER_RING,
    game_tile_names,
    has_tile,
    load_tiles,
    local_ground_name,
    missing_names,
    reset_tiles,
    sheet_has,
    terrain_variant,
    tile_info,
    tile_rgba,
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
    assert tile_info("terrain.hills.soft.1")["row"] == 11
    assert tile_info("ui.select")["col"] == 3
    assert tile_info("ui.target")["col"] == 4
    from PIL import Image

    from charter_and_cinders.tiles import tiles_dir
    sheet = Image.open(tiles_dir().joinpath("tileset_20.png"))
    assert sheet.size == (320, 240)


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


def test_local_terrain_variants_are_weighted():
    counts = {1: 0, 2: 0, 3: 0}
    total = 0
    for y in range(54):
        for x in range(96):
            counts[terrain_variant(x, y, 42, weighted=True)] += 1
            total += 1
            assert terrain_variant(x, y, 42, weighted=True) == terrain_variant(x, y, 42, weighted=True)
    assert abs(counts[1] / total - 0.80) < 0.05
    assert abs(counts[2] / total - 0.15) < 0.05
    assert abs(counts[3] / total - 0.05) < 0.03


def _patch_sizes(terrain):
    height = len(terrain)
    width = len(terrain[0])
    seen = [[False] * width for _ in range(height)]
    sizes = []
    for y in range(height):
        for x in range(width):
            if seen[y][x]:
                continue
            kind = terrain[y][x]
            stack = [(x, y)]
            seen[y][x] = True
            size = 0
            while stack:
                cx, cy = stack.pop()
                size += 1
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < width and 0 <= ny < height and not seen[ny][nx]:
                        if terrain[ny][nx] == kind:
                            seen[ny][nx] = True
                            stack.append((nx, ny))
            sizes.append(size)
    return sizes


def test_local_resources_are_clustered_and_match_the_glyph_count():
    viewer = SliceViewer(seed=42)
    viewer.house_name = "Ashford"
    viewer.start_new()
    local = viewer.game.local_map
    stones = [node for row in local["resources"] for node in row if node and node["kind"] == "stone"]
    ores = [node for row in local["resources"] for node in row if node and node["kind"] == "ore"]
    count = sum(1 for row in local["resources"] for node in row if node)
    # Seed 42 used to place 557 stone and 313 ore. Half of those remain,
    # and each remaining node has 9 charges.
    assert len(stones) == 557 // 2
    assert len(ores) == 313 // 2
    assert all(node["charges"] == 9 for node in stones + ores)
    assert count == len(stones) + len(ores)
    from charter_and_cinders.slice.mapgen import BLOB_DIRS, _blob_shape_ok

    seen = set()
    sizes = []
    for y in range(local["height"]):
        for x in range(local["width"]):
            if (x, y) in seen or not local["resources"][y][x]:
                continue
            kind = local["resources"][y][x]["kind"]
            stack = [(x, y)]
            seen.add((x, y))
            blob = []
            while stack:
                cx, cy = stack.pop()
                blob.append((cx, cy))
                for dx, dy in BLOB_DIRS:
                    nx, ny = cx + dx, cy + dy
                    if (nx, ny) in seen:
                        continue
                    if not (0 <= nx < local["width"] and 0 <= ny < local["height"]):
                        continue
                    node = local["resources"][ny][nx]
                    if node and node["kind"] == kind:
                        seen.add((nx, ny))
                        stack.append((nx, ny))
            sizes.append(len(blob))
            assert _blob_shape_ok(blob)
            # One grass tile between groups, including diagonals.
            for bx, by in blob:
                for dx, dy in BLOB_DIRS:
                    nx, ny = bx + dx, by + dy
                    if (nx, ny) in blob:
                        continue
                    if 0 <= nx < local["width"] and 0 <= ny < local["height"]:
                        assert local["resources"][ny][nx] is None
    # Sizes are mixed: an odd single or pair is fine, and most groups are 3 to 5.
    assert min(sizes) <= 2
    assert max(sizes) >= 4
    assert len(set(sizes)) >= 3
    middling = sum(1 for size in sizes if 3 <= size <= 5)
    assert middling > len(sizes) // 2
    again = SliceViewer(seed=42)
    again.house_name = "Ashford"
    again.start_new()
    assert again.game.local_map["resources"] == local["resources"]


def test_local_terrain_comes_in_patches():
    from charter_and_cinders.settlements import place_settlements
    from charter_and_cinders.slice.game import new_game, pick_settlement
    from charter_and_cinders.world import World

    world = World(7)
    site = pick_settlement(place_settlements(world), seed=7)
    game = new_game(world, site, "Ashford", seed=7)
    again = new_game(world, site, "Ashford", seed=7)
    assert game.local_map["terrain"] == again.local_map["terrain"]
    sizes = _patch_sizes(game.local_map["terrain"])
    assert sizes
    assert min(sizes) >= 6


def test_soft_hills_and_highlights_are_on_the_sheet():
    assert load_tiles()
    assert sheet_has("terrain.hills.soft.1")
    assert sheet_has("ui.select")
    assert sheet_has("ui.target")
    viewer = SliceViewer(seed=42)
    viewer.house_name = "Ashford"
    viewer.start_new()
    # Seed 42 is all hills, so an inner cell uses the soft hill art.
    name = local_ground_name(viewer.game.local_map, 10, 10, 42)
    assert name.startswith("terrain.hills.soft.")
    edge = local_ground_name(viewer.game.local_map, 0, 0, 42)
    assert edge.startswith("terrain.hills.")
    assert not edge.startswith("terrain.hills.soft.")


def test_soft_hills_and_highlights_fall_back_when_missing(monkeypatch):
    assert load_tiles()
    import charter_and_cinders.tiles as tiles

    tiles._TILES = {
        name: entry for name, entry in tiles._TILES.items()
        if not name.startswith("terrain.hills.soft.") and name not in ("ui.select", "ui.target")
    }
    viewer = SliceViewer(seed=42)
    viewer.house_name = "Ashford"
    viewer.start_new()
    name = local_ground_name(viewer.game.local_map, 10, 10, 42)
    assert name.startswith("terrain.hills.")
    assert not name.startswith("terrain.hills.soft.")
    assert not sheet_has("ui.select")
    assert not sheet_has("ui.target")


def test_ground_darken_does_not_repaint_the_sheet():
    assert load_tiles()
    before = tile_rgba("terrain.hills.1").copy()
    import numpy as np

    from charter_and_cinders.tiles import draw_dark_ground

    pixels = np.zeros((20, 20, 4), dtype=np.uint8)
    assert draw_dark_ground(pixels, "terrain.hills.1", 0, 0)
    after = tile_rgba("terrain.hills.1")
    assert (before == after).all()
    assert pixels[:, :, 0:3].mean() < before[:, :, 0:3].mean()


def test_local_plates_and_outlines_are_the_requested_colours():
    assert PLATE_COLOUR[:3] == (24, 20, 18)
    assert PLAYER_RING[:3] == (255, 235, 180)
    assert ENEMY_RING[:3] == (215, 70, 55)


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


def test_local_camera_stays_centred_on_the_player():
    from charter_and_cinders.settlement_ui import MAP_HEIGHT, MAP_WIDTH
    from charter_and_cinders.slice.viewer import _camera

    viewer = SliceViewer(seed=42)
    viewer.house_name = "Ashford"
    viewer.start_new()
    game = viewer.game
    game.player["x"] = 50
    game.player["y"] = 30
    cam_x, cam_y = _camera(game.player["x"], game.player["y"], game.local_map["width"], game.local_map["height"])
    assert cam_x == 50 - MAP_WIDTH // 2
    assert cam_y == 30 - MAP_HEIGHT // 2


def test_package_includes_the_tile_sheet():
    root = Path(__file__).resolve().parents[1]
    folder = root / "src" / "charter_and_cinders" / "assets" / "tiles"
    assert (folder / "tileset_20.png").is_file()
    assert (folder / "tileset_20.json").is_file()


def _write_tileset(tmp_path, mutate):
    """Copy the sheet and a changed JSON into a temporary folder."""
    from charter_and_cinders.tiles import tiles_dir

    src = tiles_dir()
    folder = tmp_path / "tiles"
    folder.mkdir()
    (folder / "tileset_20.png").write_bytes(src.joinpath("tileset_20.png").read_bytes())
    data = json.loads(src.joinpath("tileset_20.json").read_text(encoding="utf-8"))
    mutate(data)
    (folder / "tileset_20.json").write_text(json.dumps(data), encoding="utf-8")
    return folder


def _stone_cell_on_screen(viewer):
    from charter_and_cinders.settlement_ui import (
        MAP_HEIGHT,
        MAP_LEFT,
        MAP_TOP,
        MAP_WIDTH,
    )
    from charter_and_cinders.slice.viewer import _camera

    game = viewer.game
    local = game.local_map
    cam_x, cam_y = _camera(game.player["x"], game.player["y"], local["width"], local["height"])
    for y in range(local["height"]):
        for x in range(local["width"]):
            node = local["resources"][y][x]
            if not node or node["kind"] != "stone":
                continue
            sx = MAP_LEFT + x - cam_x
            sy = MAP_TOP + y - cam_y
            if MAP_LEFT <= sx < MAP_LEFT + MAP_WIDTH and MAP_TOP <= sy < MAP_TOP + MAP_HEIGHT:
                return sx, sy
    raise AssertionError("no stone node is on screen")


def test_missing_resource_tile_falls_back_to_the_glyph(tmp_path, monkeypatch):
    def drop_stone(data):
        del data["tiles"]["resource.stone"]

    folder = _write_tileset(tmp_path, drop_stone)
    monkeypatch.setattr("charter_and_cinders.tiles.tiles_dir", lambda: folder)
    reset_tiles()
    assert load_tiles()
    assert not has_tile("resource.stone")
    assert has_tile("terrain.hills.1")

    viewer = SliceViewer(seed=42)
    viewer.house_name = "Ashford"
    viewer.start_new()
    viewer.use_tiles = True
    console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
    viewer.draw(console)
    sx, sy = _stone_cell_on_screen(viewer)
    assert chr(int(console.ch[sy, sx])) == "■"
    assert tuple(int(v) for v in console.bg[sy, sx]) == (24, 20, 18)


def test_bad_tile_metadata_falls_back_without_crashing(tmp_path, monkeypatch):
    def spoil(data):
        data["tiles"]["resource.stone"] = "not a tile"
        data["tiles"]["resource.ore"] = {"col": 99, "row": 99, "w": 1, "h": 1}
        data["tiles"]["creature.player"] = {"col": "nope", "row": 0}

    folder = _write_tileset(tmp_path, spoil)
    monkeypatch.setattr("charter_and_cinders.tiles.tiles_dir", lambda: folder)
    reset_tiles()
    assert load_tiles()
    assert tiles_ready()
    assert not has_tile("resource.stone")
    assert not has_tile("resource.ore")
    assert not has_tile("player")
    assert tile_rgba("resource.stone") is None
    assert has_tile("terrain.hills.1")

    viewer = SliceViewer(seed=42)
    viewer.house_name = "Ashford"
    viewer.start_new()
    viewer.use_tiles = True
    console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
    viewer.draw(console)
    from charter_and_cinders.viewer import load_tileset

    pixels = viewer.render_pixels(console, load_tileset())
    assert pixels is not None
    sx, sy = _stone_cell_on_screen(viewer)
    assert chr(int(console.ch[sy, sx])) == "■"
    assert tuple(int(v) for v in console.bg[sy, sx]) == (24, 20, 18)
    # The player tile was invalid, so the old @ stays on the home cell.
    from charter_and_cinders.settlement_ui import MAP_LEFT, MAP_TOP
    from charter_and_cinders.slice.viewer import _camera

    game = viewer.game
    cam_x, cam_y = _camera(game.player["x"], game.player["y"], game.local_map["width"], game.local_map["height"])
    px = MAP_LEFT + game.player["x"] - cam_x
    py = MAP_TOP + game.player["y"] - cam_y
    assert chr(int(console.ch[py, px])) == "@"


def test_missing_cottage_art_falls_back_to_the_settlement_glyph(tmp_path, monkeypatch):
    def drop_cottage(data):
        del data["tiles"]["building.cottage"]

    def spoil_cottage(data):
        data["tiles"]["building.cottage"] = "bad"

    for mutate in (drop_cottage, spoil_cottage):
        case_dir = tmp_path / mutate.__name__
        case_dir.mkdir()
        folder = _write_tileset(case_dir, mutate)
        monkeypatch.setattr("charter_and_cinders.tiles.tiles_dir", lambda folder=folder: folder)
        reset_tiles()
        assert load_tiles()
        assert not has_tile("building.cottage")
        assert has_tile("terrain.hills.1")

        viewer = SliceViewer(seed=42)
        viewer.house_name = "Ashford"
        viewer.start_new()
        viewer.use_tiles = True
        game = viewer.game
        # Step off the home tile so the settlement glyph is not covered by @.
        game.player["x"] = game.local_map["home_x"] - 4
        game.player["y"] = game.local_map["home_y"] + 3
        console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
        viewer.draw(console)
        from charter_and_cinders.settlement_ui import MAP_LEFT, MAP_TOP
        from charter_and_cinders.slice.viewer import _camera

        cam_x, cam_y = _camera(
            game.player["x"], game.player["y"], game.local_map["width"], game.local_map["height"]
        )
        sx = MAP_LEFT + game.local_map["home_x"] - cam_x
        sy = MAP_TOP + game.local_map["home_y"] - cam_y
        assert chr(int(console.ch[sy, sx])) == "o"
        assert tuple(int(v) for v in console.bg[sy, sx]) == (30, 25, 20)
