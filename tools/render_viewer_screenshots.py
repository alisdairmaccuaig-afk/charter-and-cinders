"""Save headless pictures of the world view and the region view.

Run from the repository root:
  python tools/render_viewer_screenshots.py
"""

import os
from pathlib import Path

# Dummy video lets this run on a machine with no real display.
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_RENDER_DRIVER", "software")

import numpy as np
import tcod
from PIL import Image

from charter_and_cinders.settlement_ui import settlement_region_pos
from charter_and_cinders.viewer import (
    TILE_SIZE,
    WINDOW_COLUMNS,
    WINDOW_ROWS,
    Viewer,
    load_tileset,
)

OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"


def save_console(console, tileset, path):
    pixels = tileset.render(console)
    image = Image.fromarray(np.asarray(pixels), mode="RGBA")
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    print(f"Saved {path} ({image.size[0]} x {image.size[1]})")


def main():
    tileset = load_tileset(TILE_SIZE)
    console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
    viewer = Viewer(42)

    # World view: the whole map, fitted into the viewport.
    viewer.draw(console)
    save_console(console, tileset, OUT / "world_view.png")

    # Region view with Falingcaster pinned and the cursor on Whiterwick,
    # so the tooltip and the pinned panel both show.
    faling = next(s for s in viewer.sim.settlements if s.name == "Falingcaster")
    white = next(s for s in viewer.sim.settlements if s.name == "Whiterwick")
    viewer.wx, viewer.wy = faling.x, faling.y
    viewer.zoom_in()
    viewer.select_settlement(faling)
    # Park the cursor between the two settlements so both fit on the 58-wide map.
    white_x, white_y = settlement_region_pos(white)
    city_x, city_y = settlement_region_pos(faling)
    viewer.rx = (white_x + city_x) // 2
    viewer.ry = (white_y + city_y) // 2
    viewer.draw(console)
    # Hover the hamlet with the mouse so the tooltip appears without moving the pin.
    from charter_and_cinders.settlement_ui import MAP_LEFT, MAP_TOP
    hover_x = MAP_LEFT + white_x - viewer.cam_x
    hover_y = MAP_TOP + white_y - viewer.cam_y
    viewer.last_input = "mouse"
    viewer.mouse_map = (hover_x, hover_y)
    viewer.update_hover(now=0.0)
    viewer.update_hover(now=1.0)
    viewer.draw(console)
    save_console(console, tileset, OUT / "region_settlement_pinned.png")


if __name__ == "__main__":
    main()
