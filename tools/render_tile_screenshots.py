"""Save before/after pictures of the local map and the region map.

Run from the repository root:
  python tools/render_tile_screenshots.py
"""

import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_RENDER_DRIVER", "software")

import numpy as np
import tcod
from PIL import Image

from charter_and_cinders.settings import set_tiles_chosen
from charter_and_cinders.settlement_ui import (
    WINDOW_COLUMNS,
    WINDOW_ROWS,
    settlement_region_pos,
)
from charter_and_cinders.slice.viewer import SliceViewer
from charter_and_cinders.tiles import missing_names, reset_tiles
from charter_and_cinders.viewer import TILE_SIZE, Viewer, load_tileset

OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots" / "tiles"


def save_pixels(pixels, path):
    image = Image.fromarray(np.asarray(pixels), mode="RGBA")
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    print(f"Saved {path} ({image.size[0]} x {image.size[1]})")


def region_pair(viewer):
    """A town or city and a hamlet that share one region, as in the old shots."""
    by_region = {}
    for settlement in viewer.sim.settlements:
        key = (settlement.x // 10, settlement.y // 10)
        by_region.setdefault(key, []).append(settlement)
    for group in by_region.values():
        cities = [s for s in group if s.tier in ("city", "capital", "town")]
        hamlets = [s for s in group if s.tier == "hamlet"]
        if cities and hamlets:
            city = max(cities, key=lambda s: s.population)
            hamlet = min(hamlets, key=lambda s: s.population)
            return city, hamlet
    raise RuntimeError("no region with both a town and a hamlet")


def draw_region(viewer, console):
    city, hamlet = region_pair(viewer)
    viewer.wx, viewer.wy = city.x, city.y
    viewer.zoom_in()
    viewer.select_settlement(city)
    city_x, city_y = settlement_region_pos(city)
    # Centre on the town so its church and workshop are on the map.
    viewer.rx = city_x
    viewer.ry = city_y
    viewer.draw(console)
    return hamlet


def main():
    tileset = load_tileset(TILE_SIZE)
    console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
    OUT.mkdir(parents=True, exist_ok=True)

    set_tiles_chosen(False)
    reset_tiles()
    local = SliceViewer(seed=42)
    local.house_name = "Ashford"
    local.start_new()
    local.use_tiles = False
    local.draw(console)
    save_pixels(local.render_pixels(console, tileset), OUT / "local_before.png")

    region = Viewer(42)
    region.use_tiles = False
    draw_region(region, console)
    save_pixels(region.render_pixels(console, tileset), OUT / "region_before.png")

    set_tiles_chosen(True)
    reset_tiles()
    local = SliceViewer(seed=42)
    local.house_name = "Ashford"
    local.start_new()
    local.use_tiles = True
    local.draw(console)
    after = local.render_pixels(console, tileset)
    save_pixels(after, OUT / "local_after.png")
    # A 3x crop around the player, so the cream select ring is easy to check.
    from charter_and_cinders.settlement_ui import MAP_LEFT, MAP_TOP
    from charter_and_cinders.slice.viewer import _camera
    game = local.game
    cam_x, cam_y = _camera(game.player["x"], game.player["y"], game.local_map["width"], game.local_map["height"])
    px = (MAP_LEFT + game.player["x"] - cam_x) * TILE_SIZE
    py = (MAP_TOP + game.player["y"] - cam_y) * TILE_SIZE
    image = Image.fromarray(np.asarray(after), mode="RGBA")
    crop = image.crop((max(0, px - 80), max(0, py - 80), px + 100, py + 100))
    crop = crop.resize((crop.width * 3, crop.height * 3), Image.Resampling.NEAREST)
    crop_path = OUT / "local_after_player_3x.png"
    crop.save(crop_path)
    print(f"Saved {crop_path} ({crop.size[0]} x {crop.size[1]})")

    region = Viewer(42)
    region.use_tiles = True
    draw_region(region, console)
    save_pixels(region.render_pixels(console, tileset), OUT / "region_after.png")

    missing = missing_names()
    if missing:
        print("Names asked for that were missing from the sheet:")
        for name in missing:
            print(f"  {name}")
    else:
        print("Every name the maps asked for was on the sheet.")


if __name__ == "__main__":
    main()
