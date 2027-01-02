"""Save headless pictures of the five slice screens.

Run from the repository root:
  python tools/render_slice_screenshots.py
"""

import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_RENDER_DRIVER", "software")

import numpy as np
import tcod
from PIL import Image

from charter_and_cinders.settlement_ui import WINDOW_COLUMNS, WINDOW_ROWS
from charter_and_cinders.slice.viewer import SliceViewer
from charter_and_cinders.viewer import TILE_SIZE, load_tileset

OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots" / "slice"


def save_console(console, tileset, path):
    pixels = tileset.render(console)
    image = Image.fromarray(np.asarray(pixels), mode="RGBA")
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    print(f"Saved {path} ({image.size[0]} x {image.size[1]})")


def main():
    tileset = load_tileset(TILE_SIZE)
    console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
    viewer = SliceViewer(seed=42)
    viewer.house_name = "Ashford"
    viewer.draw(console)
    save_console(console, tileset, OUT / "01_start.png")

    viewer.start_new()
    viewer.draw(console)
    save_console(console, tileset, OUT / "02_local_map.png")

    game = viewer.game
    game.player["x"] = game.local_map["home_x"]
    game.player["y"] = game.local_map["home_y"]
    game.open_settlement()
    viewer.screen = "settlement"
    viewer.draw(console)
    save_console(console, tileset, OUT / "03_settlement.png")

    game.player["married"] = True
    game.player["spouse"] = "Cait"
    game.player["spouse_trait"] = "Hardy"
    game.player["has_child"] = True
    game.player["child_name"] = "Duncan"
    game.player["coin"] = 24
    game.player["inventory"]["wood"] = 3
    game.player["inventory"]["herbs"] = 2
    game.player["food"] = 2
    game.player["has_tool"] = True
    game.player["bandages"] = 1
    game._die("old_age")
    viewer.screen = "obituary"
    viewer.draw(console)
    save_console(console, tileset, OUT / "04_obituary.png")

    game.start_heir()
    game.player["married"] = True
    game.player["spouse"] = "Agnes"
    game.player["has_child"] = True
    game.player["child_name"] = "Maud"
    game.player["child_gender"] = "female"
    game.player["spouse_trait"] = "Keen-eyed"
    game._die("wolf")
    game.start_heir()
    game.show_family()
    viewer.screen = "family"
    viewer.draw(console)
    save_console(console, tileset, OUT / "05_family.png")


if __name__ == "__main__":
    main()
