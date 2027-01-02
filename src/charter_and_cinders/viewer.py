"""Interactive map viewer for Charter & Cinders, using tcod.

Zoom levels:
  World  - the whole world map, fitted into the viewport
  Region - one 100 x 100 region
  Local  - placeholder for the 1 x 1 roguelike view (later step)

The window is a 96 x 54 grid of 20 x 20 pixel cells (1920 x 1080).
It scales to the display and never draws outside that grid.

Mouse events are converted from pixels to tiles with Context.convert_event.
The old event.tile field is unused: tcod 21 leaves it empty.
"""

import os
import time
from importlib.resources import files

import numpy as np
import tcod
import tcod.event
from PIL import Image, ImageDraw, ImageFont

from charter_and_cinders import audio
from charter_and_cinders.region import (
    generate_local,
    generate_region,
    region_of_world_tile,
    region_tile_info,
)
from charter_and_cinders.settings import set_tiles_chosen, tiles_chosen
from charter_and_cinders.settlement_ui import (
    HOVER_DELAY_MS,
    LABEL_BG,
    MAP_HEIGHT,
    MAP_LEFT,
    MAP_TOP,
    MAP_WIDTH,
    SELECTED_BG,
    WINDOW_COLUMNS,
    WINDOW_ROWS,
    WORLD_VIEW_HEIGHT,
    WORLD_VIEW_WIDTH,
    clamp_page,
    draw_compact_legend,
    draw_confirm,
    draw_footer,
    draw_frame_chrome,
    draw_full_legend,
    draw_help,
    draw_message_log,
    draw_side_panel,
    draw_status_bar,
    draw_tooltip,
    group_key,
    next_overlay,
    next_sort,
    overlay_label,
    overlay_label_colour,
    page_for_index,
    region_settlements,
    restore_group_index,
    settlement_by_id,
    settlement_region_pos,
    sort_groups,
    tooltip_lines,
)
from charter_and_cinders.settlements import TIER_BY_ID, TIER_IDS, settlement_at
from charter_and_cinders.simulation import Simulation
from charter_and_cinders.tiles import (
    TILE_MAP_BG,
    building_origin,
    building_tile_name,
    compose_map_tiles,
    has_tile,
    paint_region_tiles,
    present_pixels,
    region_ground_name,
    tile_info,
    tiles_ready,
)
from charter_and_cinders.world import TERRAIN_TYPES

# Square 20 x 20 cells keep the text readable at 1080p.
TILE_SIZE = 20
FAST_STEP = 10
LOG_LIMIT = 80

FONT_PATH = str(files("charter_and_cinders").joinpath("fonts", "DejaVuSansMono.ttf"))
RIVER_COLOUR = (90, 170, 255)
CURSOR_COLOUR = (255, 60, 60)

# Darker ground and lighter glyphs, so the map is easier to read.
_TERRAIN_RGB = np.array([t["colour"] for t in TERRAIN_TYPES], dtype=np.uint8)
TERRAIN_BACKGROUNDS = (_TERRAIN_RGB.astype(np.uint16) * 42 // 100).astype(np.uint8)
TERRAIN_FOREGROUNDS = np.clip(_TERRAIN_RGB.astype(np.uint16) * 55 // 100 + 110, 0, 255).astype(np.uint8)
TERRAIN_SYMBOLS = np.array([ord(t["symbol"]) for t in TERRAIN_TYPES], dtype=np.int32)

# Higher number wins when several settlements share one world-view cell.
TIER_RANK = {tier_id: i for i, tier_id in enumerate(TIER_IDS)}


def world_block_edges(world_size, cells):
    """Start and end tile of each aggregated world-view cell."""
    edges = [i * world_size // cells for i in range(cells + 1)]
    return edges


def world_cell_of_tile(tile, world_size, cells):
    """Which aggregated cell contains this world tile."""
    tile = int(np.clip(tile, 0, world_size - 1))
    edges = world_block_edges(world_size, cells)
    for cell in range(cells):
        if edges[cell] <= tile < edges[cell + 1]:
            return cell
    return cells - 1


def world_tile_of_cell(cell, world_size, cells):
    """A representative world tile near the middle of an aggregated cell."""
    edges = world_block_edges(world_size, cells)
    start, end = edges[cell], edges[cell + 1]
    return (start + max(start, end - 1)) // 2


class Viewer:
    def __init__(self, seed=0):
        self.sim = Simulation(seed)
        self.world = self.sim.world
        self.zoom = "world"
        self.message = ""
        self.log = []
        # Cursor positions on each level.
        self.wx, self.wy = self.world.width // 2, self.world.height // 2
        self.region = None
        self.rx, self.ry = 50, 50
        self.local_info = None
        self.cam_x = 0
        self.cam_y = 0

        # Settlement UI state.
        self.selected_settlement_id = None
        self.panel_tab = "tile"
        self.panel_focus = "map"
        self.group_sort = "size"
        self.group_index = 0
        self.group_page = 0
        self.show_labels = True
        self.overlay = "terrain"
        self.show_full_legend = False
        self.show_help = False
        self.confirm = None  # "quit" or "new_world"
        self.label_hits = []
        self.last_input = "keyboard"
        self.mouse_map = None  # (screen x, screen y) on the map, or None
        self.hover_id = None
        self.hover_started = 0.0
        self.tooltip_id = None
        self.tooltip_pointer = (MAP_LEFT, MAP_TOP)
        self._world_cache = None
        self.use_tiles = tiles_chosen()
        self.add_log(f"{self.sim.date_text}: World created, seed {self.world.seed}.")

    # -- helpers ------------------------------------------------------------

    def add_log(self, text, warning=False):
        if warning and not str(text).startswith("!"):
            text = "! " + str(text)
        self.log.append(str(text))
        self.log = self.log[-LOG_LIMIT:]
        self.message = str(text)

    def selected_settlement(self):
        return settlement_by_id(self.sim.settlements, self.selected_settlement_id)

    def visible_groups(self, settlement):
        return sort_groups(settlement.groups, self.group_sort)

    def current_tile_info(self):
        if self.zoom == "world":
            return self.world.tile_info(self.wx, self.wy)
        if self.zoom == "region" and self.region is not None:
            return region_tile_info(self.world, self.region, self.rx, self.ry)
        if self.local_info is not None:
            return self.local_info
        return {"x": 0, "y": 0, "terrain": "Unknown", "passable": False, "movement_cost": 99}

    def new_world(self, seed):
        self.sim = Simulation(seed)
        self.world = self.sim.world
        self.zoom = "world"
        self.region = None
        self.wx = int(np.clip(self.wx, 0, self.world.width - 1))
        self.wy = int(np.clip(self.wy, 0, self.world.height - 1))
        self.selected_settlement_id = None
        self.panel_tab = "tile"
        self.group_index = 0
        self.group_page = 0
        self._world_cache = None
        self._hide_tooltip()
        self.log = []
        self.add_log(f"{self.sim.date_text}: World created, seed {seed}.")

    def zoom_in(self):
        if self.zoom == "world":
            self._enter_region_from_world()
        elif self.zoom == "region":
            self.local_info = generate_local(self.world, self.region, self.rx, self.ry)
            self.zoom = "local"
            self.add_log("Local view is a placeholder for now")

    def zoom_out(self):
        if self.zoom == "local":
            self.zoom = "region"
            return True
        if self.zoom == "region":
            self.wx = self.region.region_x * 10 + self.rx // 10
            self.wy = self.region.region_y * 10 + self.ry // 10
            self.zoom = "world"
            self.panel_tab = "tile" if self.selected_settlement() is None else self.panel_tab
            return True
        return False

    def set_zoom(self, level):
        """Jump straight to local, region or world, keeping the same place."""
        if level == self.zoom:
            return
        if level == "world":
            while self.zoom != "world":
                self.zoom_out()
            return
        if level == "region":
            if self.zoom == "world":
                self._enter_region_from_world()
            elif self.zoom == "local":
                self.zoom = "region"
            return
        if level == "local":
            if self.zoom == "world":
                self._enter_region_from_world()
            if self.zoom == "region":
                self.zoom_in()

    def _enter_region_from_world(self):
        region_x, region_y = region_of_world_tile(self.wx, self.wy)
        previous = None if self.region is None else (self.region.region_x, self.region.region_y)
        self.region = generate_region(self.world, region_x, region_y)
        self.rx = (self.wx % 10) * 10 + 5
        self.ry = (self.wy % 10) * 10 + 5
        self.zoom = "region"
        here = settlement_at(self.sim.settlements, self.wx, self.wy)
        if here is not None:
            self.select_settlement(here)
        elif previous != (region_x, region_y):
            # A different region starts with no pin, unless this tile has one.
            self.selected_settlement_id = None
            self.panel_tab = "tile"
        self.add_log(f"Region ({region_x}, {region_y})")

    def move(self, dx, dy):
        self.last_input = "keyboard"
        self.mouse_map = None
        if self.zoom == "world":
            self._move_world_cell(dx, dy)
        elif self.zoom == "region":
            h, w = self.region.terrain.shape
            self.rx = int(np.clip(self.rx + dx, 0, w - 1))
            self.ry = int(np.clip(self.ry + dy, 0, h - 1))
        self._refresh_keyboard_tooltip()

    def _move_world_cell(self, dx, dy):
        """On the world view, each step moves one aggregated cell."""
        cx = world_cell_of_tile(self.wx, self.world.width, WORLD_VIEW_WIDTH)
        cy = world_cell_of_tile(self.wy, self.world.height, WORLD_VIEW_HEIGHT)
        # Shift-move jumps FAST_STEP cells. A normal step is one cell.
        step_x = 1 if abs(dx) <= 1 else abs(dx)
        step_y = 1 if abs(dy) <= 1 else abs(dy)
        cx = int(np.clip(cx + (step_x if dx > 0 else -step_x if dx < 0 else 0), 0, WORLD_VIEW_WIDTH - 1))
        cy = int(np.clip(cy + (step_y if dy > 0 else -step_y if dy < 0 else 0), 0, WORLD_VIEW_HEIGHT - 1))
        self.wx = world_tile_of_cell(cx, self.world.width, WORLD_VIEW_WIDTH)
        self.wy = world_tile_of_cell(cy, self.world.height, WORLD_VIEW_HEIGHT)
        # If this cell holds a settlement, stand on that settlement's tile.
        cell_settlement = self._settlement_in_world_cell(cx, cy)
        if cell_settlement is not None:
            self.wx, self.wy = cell_settlement.x, cell_settlement.y

    def advance(self, months):
        previous_key = None
        previous_index = self.group_index
        settlement = self.selected_settlement()
        if settlement is not None:
            groups = self.visible_groups(settlement)
            if groups:
                previous_key = group_key(groups[min(self.group_index, len(groups) - 1)])
        before_changes = len(self.sim.tier_changes)
        self.sim.run(months)
        word = "month" if months == 1 else "months"
        self.add_log(f"{months} {word} passed: {self.sim.date_text}")
        for _month, name, old, new in self.sim.tier_changes[before_changes:]:
            self.add_log(f"{name} changed from {old} to {new}.")
        settlement = self.selected_settlement()
        if settlement is not None:
            groups = self.visible_groups(settlement)
            self.group_index = restore_group_index(groups, previous_key, previous_index)
            self.group_page = page_for_index(self.group_index)
            if settlement.food_balance < 0:
                self.add_log(f"{settlement.name} has a food shortage.", warning=True)
        self._world_cache = None

    def settlement_for_slice(self):
        """A hamlet or village to start a life on, or None to pick at random."""
        from charter_and_cinders.slice.data import slice_config
        tiers = set(slice_config()["playable_tiers"])
        selected = self.selected_settlement()
        if selected is not None and selected.tier in tiers:
            return selected
        under = self.settlement_under_cursor()
        if under is not None and under.tier in tiers:
            return under
        return None

    def settlement_under_cursor(self):
        """The settlement on the world tile under the cursor, or None."""
        if self.zoom == "world":
            found = settlement_at(self.sim.settlements, self.wx, self.wy)
            if found is not None:
                return found
            cx = world_cell_of_tile(self.wx, self.world.width, WORLD_VIEW_WIDTH)
            cy = world_cell_of_tile(self.wy, self.world.height, WORLD_VIEW_HEIGHT)
            return self._settlement_in_world_cell(cx, cy)
        if self.region is not None:
            wx = self.region.region_x * 10 + self.rx // 10
            wy = self.region.region_y * 10 + self.ry // 10
            return settlement_at(self.sim.settlements, wx, wy)
        return None

    def select_settlement(self, settlement):
        """Pin a settlement in the side panel."""
        if settlement is None:
            return
        changed = settlement.id != self.selected_settlement_id
        self.selected_settlement_id = settlement.id
        self.panel_tab = "settlement"
        if changed:
            self.group_index = 0
            self.group_page = 0
            if settlement.food_balance < 0:
                self.add_log(f"{settlement.name} has a food shortage.", warning=True)

    def cycle_settlement(self, step):
        if self.zoom == "region" and self.region is not None:
            choices = region_settlements(self.sim.settlements, self.region.region_x, self.region.region_y)
        else:
            choices = sorted(self.sim.settlements, key=lambda s: (s.name, s.id))
        if not choices:
            self.add_log("There are no settlements here.")
            return
        current = self.selected_settlement()
        index = 0
        if current is not None:
            ids = [s.id for s in choices]
            if current.id in ids:
                index = ids.index(current.id)
            index = (index + step) % len(choices)
        elif step < 0:
            index = len(choices) - 1
        chosen = choices[index]
        self.select_settlement(chosen)
        self._focus_settlement(chosen)

    def _focus_settlement(self, settlement):
        if self.zoom == "world":
            self.wx, self.wy = settlement.x, settlement.y
            return
        region_x, region_y = region_of_world_tile(settlement.x, settlement.y)
        if self.region is None or (self.region.region_x, self.region.region_y) != (region_x, region_y):
            self.wx, self.wy = settlement.x, settlement.y
            self._enter_region_from_world()
        self.rx, self.ry = settlement_region_pos(settlement)

    def toggle_panel_tab(self):
        self.panel_tab = "tile" if self.panel_tab == "settlement" else "settlement"

    def toggle_focus(self):
        self.panel_focus = "panel" if self.panel_focus == "map" else "map"

    def move_group(self, delta):
        settlement = self.selected_settlement()
        if settlement is None:
            return
        groups = self.visible_groups(settlement)
        if not groups:
            return
        self.group_index = int(np.clip(self.group_index + delta, 0, len(groups) - 1))
        self.group_page = page_for_index(self.group_index)

    def change_group_page(self, delta):
        settlement = self.selected_settlement()
        if settlement is None:
            return
        groups = self.visible_groups(settlement)
        self.group_page = clamp_page(self.group_page + delta, len(groups))
        self.group_index = min(self.group_page * 6, max(0, len(groups) - 1))

    def cycle_sort(self):
        settlement = self.selected_settlement()
        previous_key = None
        if settlement is not None:
            groups = self.visible_groups(settlement)
            if groups:
                previous_key = group_key(groups[min(self.group_index, len(groups) - 1)])
        self.group_sort = next_sort(self.group_sort)
        if settlement is not None:
            groups = self.visible_groups(settlement)
            self.group_index = restore_group_index(groups, previous_key, 0)
            self.group_page = page_for_index(self.group_index)

    def cycle_overlay(self):
        self.overlay = next_overlay(self.overlay)
        self._hide_tooltip()
        self.add_log(f"Overlay: {self.overlay}")

    def tooltip_text(self):
        """The tooltip lines currently shown, or an empty list."""
        settlement = settlement_by_id(self.sim.settlements, self.tooltip_id)
        if settlement is None:
            return []
        return tooltip_lines(settlement)

    def update_hover(self, now=None):
        """Show a mouse tooltip after the pointer has rested on a settlement."""
        if now is None:
            now = time.monotonic()
        if self.last_input != "mouse" or self.mouse_map is None:
            return
        if self._modal_open():
            self._hide_tooltip()
            return
        hit = self.settlement_at_screen(*self.mouse_map)
        if hit is None:
            self.hover_id = None
            self.tooltip_id = None
            return
        if hit.id != self.hover_id:
            self.hover_id = hit.id
            self.hover_started = now
            self.tooltip_id = None
            return
        if (now - self.hover_started) * 1000 >= HOVER_DELAY_MS:
            self.tooltip_id = hit.id
            self.tooltip_pointer = self.mouse_map

    def handle_map_click(self, screen_x, screen_y):
        """Left-click on the map: pin a settlement, or inspect the tile."""
        if not self._on_map(screen_x, screen_y):
            return
        self.last_input = "mouse"
        hit = self.settlement_at_screen(screen_x, screen_y, labels_first=True)
        mx, my = self._screen_to_map(screen_x, screen_y)
        if self.zoom == "region":
            self.rx, self.ry = mx, my
        elif self.zoom == "world":
            self.wx, self.wy = mx, my
        if hit is not None:
            self.select_settlement(hit)
            return
        # Empty ground keeps the pinned settlement and opens the Tile tab.
        under = self.settlement_under_cursor()
        if under is not None:
            self.select_settlement(under)
        else:
            self.panel_tab = "tile"

    def settlement_at_screen(self, screen_x, screen_y, labels_first=True):
        """Settlement under a map cell, preferring labels when asked."""
        if not self._on_map(screen_x, screen_y):
            return None
        if labels_first:
            for settlement_id, x0, x1, y in self.label_hits:
                if y == screen_y and x0 <= screen_x <= x1:
                    return settlement_by_id(self.sim.settlements, settlement_id)
        mx, my = self._screen_to_map(screen_x, screen_y)
        if self.zoom == "region" and self.region is not None:
            for settlement in region_settlements(
                self.sim.settlements, self.region.region_x, self.region.region_y
            ):
                gx, gy = settlement_region_pos(settlement)
                if gx == mx and gy == my:
                    return settlement
            wx = self.region.region_x * 10 + mx // 10
            wy = self.region.region_y * 10 + my // 10
            return settlement_at(self.sim.settlements, wx, wy)
        if self.zoom == "world":
            cx, cy = screen_x - MAP_LEFT, screen_y - MAP_TOP
            if 0 <= cx < WORLD_VIEW_WIDTH and 0 <= cy < WORLD_VIEW_HEIGHT:
                return self._settlement_in_world_cell(cx, cy)
        return None

    def _on_map(self, screen_x, screen_y):
        return (MAP_LEFT <= screen_x < MAP_LEFT + MAP_WIDTH
                and MAP_TOP <= screen_y < MAP_TOP + MAP_HEIGHT)

    def _screen_to_map(self, screen_x, screen_y):
        if self.zoom == "world":
            cx = int(np.clip(screen_x - MAP_LEFT, 0, WORLD_VIEW_WIDTH - 1))
            cy = int(np.clip(screen_y - MAP_TOP, 0, WORLD_VIEW_HEIGHT - 1))
            return (
                world_tile_of_cell(cx, self.world.width, WORLD_VIEW_WIDTH),
                world_tile_of_cell(cy, self.world.height, WORLD_VIEW_HEIGHT),
            )
        return self.cam_x + (screen_x - MAP_LEFT), self.cam_y + (screen_y - MAP_TOP)

    def _modal_open(self):
        return self.show_full_legend or self.show_help or self.confirm is not None

    def _hide_tooltip(self):
        self.tooltip_id = None
        self.hover_id = None

    def _refresh_keyboard_tooltip(self):
        if self.last_input != "keyboard" or self._modal_open():
            return
        settlement = self._keyboard_tooltip_settlement()
        if settlement is None:
            self.tooltip_id = None
            return
        self.tooltip_id = settlement.id
        if self.zoom == "region":
            gx, gy = settlement_region_pos(settlement)
            self.tooltip_pointer = (MAP_LEFT + gx - self.cam_x, MAP_TOP + gy - self.cam_y)
        else:
            cx = world_cell_of_tile(self.wx, self.world.width, WORLD_VIEW_WIDTH)
            cy = world_cell_of_tile(self.wy, self.world.height, WORLD_VIEW_HEIGHT)
            self.tooltip_pointer = (MAP_LEFT + cx, MAP_TOP + cy)

    def _keyboard_tooltip_settlement(self):
        if self.zoom == "region" and self.region is not None:
            # Prefer the glyph or its label, then the 10 x 10 block.
            screen_x = MAP_LEFT + self.rx - self.cam_x
            screen_y = MAP_TOP + self.ry - self.cam_y
            hit = self.settlement_at_screen(screen_x, screen_y, labels_first=True)
            if hit is not None:
                return hit
        return self.settlement_under_cursor()

    def _settlement_in_world_cell(self, cx, cy):
        best = None
        best_rank = -1
        for settlement in self.sim.settlements:
            sx = world_cell_of_tile(settlement.x, self.world.width, WORLD_VIEW_WIDTH)
            sy = world_cell_of_tile(settlement.y, self.world.height, WORLD_VIEW_HEIGHT)
            if sx == cx and sy == cy:
                rank = TIER_RANK.get(settlement.tier, 0)
                if rank > best_rank:
                    best = settlement
                    best_rank = rank
        return best

    # -- drawing ------------------------------------------------------------

    def draw(self, console):
        console.clear()
        draw_frame_chrome(console)
        if self.zoom == "world":
            self._draw_world(console)
        elif self.zoom == "region":
            self._draw_region(console)
        else:
            self._draw_local(console)
        draw_status_bar(console, self)
        draw_side_panel(console, self)
        draw_message_log(console, self)
        draw_compact_legend(console, self)
        draw_footer(console, self)
        if self.tooltip_id is not None and not self._modal_open():
            settlement = settlement_by_id(self.sim.settlements, self.tooltip_id)
            if settlement is not None:
                draw_tooltip(console, settlement, *self.tooltip_pointer)
        if self.show_full_legend:
            draw_full_legend(console, self)
        if self.show_help:
            draw_help(console)
        if self.confirm == "quit":
            draw_confirm(console, "Quit Charter & Cinders?", "Unsaved progress will be lost.")
        elif self.confirm == "new_world":
            draw_confirm(console, "Make a new world?", "The current world will be replaced.")

    def present(self, context, console, tileset):
        """Show the console, or the console with region tiles painted on."""
        if not self.tiles_on() or self.region is None:
            present_console(context, console)
            return
        pixels = self.render_pixels(console, tileset)
        present_pixels(context, pixels)

    def render_pixels(self, console, tileset):
        """RGBA picture of the current screen, used by the screenshot tools."""
        if not self.tiles_on() or self.region is None:
            return tileset.render(console)
        cam_x, cam_y = self.cam_x, self.cam_y
        seed = self.world.seed
        settlements = self.sim.settlements
        region = self.region

        def paint(pixels):
            paint_region_tiles(
                pixels, region, settlements, cam_x, cam_y,
                MAP_LEFT, MAP_TOP, MAP_WIDTH, MAP_HEIGHT, seed,
            )

        return compose_map_tiles(console, tileset, paint)

    def _camera(self, cursor_x, cursor_y, map_w, map_h):
        """Top-left corner of the visible part of the map, keeping the cursor in view."""
        cam_x = cursor_x - MAP_WIDTH // 2
        cam_y = cursor_y - MAP_HEIGHT // 2
        cam_x = max(0, min(cam_x, max(0, map_w - MAP_WIDTH)))
        cam_y = max(0, min(cam_y, max(0, map_h - MAP_HEIGHT)))
        return cam_x, cam_y

    def _paint(self, console, terrain, river, cam_x, cam_y, view_w=MAP_WIDTH, view_h=MAP_HEIGHT):
        """Draw terrain into the map rectangle (rows 1-46, columns 0-57)."""
        map_h, map_w = terrain.shape
        cols = min(view_w, map_w - cam_x)
        rows = min(view_h, map_h - cam_y)
        terrain = terrain[cam_y:cam_y + rows, cam_x:cam_x + cols]
        river = river[cam_y:cam_y + rows, cam_x:cam_x + cols]
        bg = TERRAIN_BACKGROUNDS[terrain]
        fg = TERRAIN_FOREGROUNDS[terrain]
        chars = TERRAIN_SYMBOLS[terrain].copy()
        bg[river] = (28, 70, 130)
        fg[river] = (170, 220, 255)
        chars[river] = ord("~")
        top = MAP_TOP
        left = MAP_LEFT
        console.rgb["bg"][top:top + rows, left:left + cols] = bg
        console.rgb["fg"][top:top + rows, left:left + cols] = fg
        console.ch[top:top + rows, left:left + cols] = chars

    def tiles_on(self):
        """Pixel tiles on the region map when the sheet loaded."""
        return bool(self.use_tiles) and tiles_ready() and self.zoom == "region"

    def toggle_tiles(self):
        """Switch region tiles and text. T still advances the month."""
        self.use_tiles = not self.use_tiles
        set_tiles_chosen(self.use_tiles)
        if self.use_tiles and not tiles_ready():
            self.add_log("The tile sheet is missing, so the map stays in text.")
        elif self.use_tiles:
            self.add_log("Pixel tiles on. Press K for text.")
        else:
            self.add_log("Text glyphs on. Press K for tiles.")

    def _paint_region_tiles(self, console):
        """Blank region cells that will be covered by pixel tiles."""
        h, w = self.region.terrain.shape
        self.cam_x, self.cam_y = self._camera(self.rx, self.ry, w, h)
        seed = self.world.seed
        building_cells = set()
        for settlement in region_settlements(
            self.sim.settlements, self.region.region_x, self.region.region_y
        ):
            mx, my = settlement_region_pos(settlement)
            building = building_tile_name(settlement)
            if not has_tile(building):
                continue
            left, top = building_origin(mx, my, building)
            info = tile_info(building) or {"w": 1, "h": 1}
            for dy in range(int(info.get("h", 1))):
                for dx in range(int(info.get("w", 1))):
                    building_cells.add((left + dx, top + dy))
            if "workshop" in (settlement.buildings or []) and building != "building.forge":
                forge = tile_info("building.forge") or {"w": 3, "h": 3}
                for dy in range(int(forge.get("h", 3))):
                    for dx in range(int(forge.get("w", 3))):
                        building_cells.add((mx + 2 + dx, my - 1 + dy))
        for row in range(MAP_HEIGHT):
            for col in range(MAP_WIDTH):
                x = self.cam_x + col
                y = self.cam_y + row
                sx = MAP_LEFT + col
                sy = MAP_TOP + row
                if not (0 <= x < w and 0 <= y < h):
                    continue
                name = region_ground_name(self.region, x, y, seed)
                if has_tile(name) or (x, y) in building_cells:
                    console.ch[sy, sx] = ord(" ")
                    console.rgb["fg"][sy, sx] = TILE_MAP_BG
                    console.rgb["bg"][sy, sx] = TILE_MAP_BG
                else:
                    # Missing name: keep the old text glyph for this cell.
                    terrain = self.region.terrain[y:y + 1, x:x + 1]
                    river = self.region.river[y:y + 1, x:x + 1]
                    self._paint_cell_text(console, terrain, river, sx, sy)

    def _paint_cell_text(self, console, terrain, river, sx, sy):
        bg = TERRAIN_BACKGROUNDS[terrain][0, 0]
        fg = TERRAIN_FOREGROUNDS[terrain][0, 0]
        char = TERRAIN_SYMBOLS[terrain][0, 0]
        if bool(river[0, 0]):
            bg = (28, 70, 130)
            fg = (170, 220, 255)
            char = ord("~")
        console.rgb["bg"][sy, sx] = bg
        console.rgb["fg"][sy, sx] = fg
        console.ch[sy, sx] = char

    def _draw_world(self, console):
        terrain, river, glyphs = self._aggregated_world()
        self.cam_x = 0
        self.cam_y = 0
        self._paint(console, terrain, river, 0, 0, WORLD_VIEW_WIDTH, WORLD_VIEW_HEIGHT)
        self.label_hits = []
        for settlement, cx, cy in glyphs:
            x = MAP_LEFT + cx
            y = MAP_TOP + cy
            self._draw_tier_glyph(console, x, y, settlement)
        # Caption under the fitted world.
        caption = "Whole world: 400 x 250 tiles, combined for display."
        console.print(MAP_LEFT + 1, MAP_TOP + WORLD_VIEW_HEIGHT + 1, caption, fg=(180, 180, 190))
        cx = world_cell_of_tile(self.wx, self.world.width, WORLD_VIEW_WIDTH)
        cy = world_cell_of_tile(self.wy, self.world.height, WORLD_VIEW_HEIGHT)
        self._draw_cursor(console, MAP_LEFT + cx, MAP_TOP + cy)
        self._refresh_keyboard_tooltip()

    def _aggregated_world(self):
        """Most common terrain in each block, plus rivers and settlements."""
        cache_key = (self.world.seed, id(self.world), len(self.sim.settlements), self.sim.months_passed)
        if self._world_cache is not None and self._world_cache[0] == cache_key:
            return self._world_cache[1:]
        world = self.world
        terrain = np.zeros((WORLD_VIEW_HEIGHT, WORLD_VIEW_WIDTH), dtype=world.terrain.dtype)
        river = np.zeros((WORLD_VIEW_HEIGHT, WORLD_VIEW_WIDTH), dtype=bool)
        x_edges = world_block_edges(world.width, WORLD_VIEW_WIDTH)
        y_edges = world_block_edges(world.height, WORLD_VIEW_HEIGHT)
        for cy in range(WORLD_VIEW_HEIGHT):
            y0, y1 = y_edges[cy], y_edges[cy + 1]
            for cx in range(WORLD_VIEW_WIDTH):
                x0, x1 = x_edges[cx], x_edges[cx + 1]
                block = world.terrain[y0:y1, x0:x1]
                if block.size == 0:
                    continue
                counts = np.bincount(block.ravel(), minlength=len(TERRAIN_TYPES))
                terrain[cy, cx] = int(np.argmax(counts))
                river_share = float(world.river[y0:y1, x0:x1].mean()) if block.size else 0.0
                river[cy, cx] = river_share >= 0.25
        glyphs = []
        seen = {}
        for settlement in self.sim.settlements:
            cx = world_cell_of_tile(settlement.x, world.width, WORLD_VIEW_WIDTH)
            cy = world_cell_of_tile(settlement.y, world.height, WORLD_VIEW_HEIGHT)
            key = (cx, cy)
            current = seen.get(key)
            if current is None or TIER_RANK[settlement.tier] > TIER_RANK[current.tier]:
                seen[key] = settlement
        for (cx, cy), settlement in seen.items():
            glyphs.append((settlement, cx, cy))
        self._world_cache = (cache_key, terrain, river, glyphs)
        return terrain, river, glyphs

    def _draw_region(self, console):
        h, w = self.region.terrain.shape
        self.cam_x, self.cam_y = self._camera(self.rx, self.ry, w, h)
        if self.tiles_on():
            self._paint_region_tiles(console)
        else:
            self._paint(console, self.region.terrain, self.region.river, self.cam_x, self.cam_y)
        self._draw_region_settlements(console)
        self._draw_cursor(console, MAP_LEFT + self.rx - self.cam_x, MAP_TOP + self.ry - self.cam_y)
        self._refresh_keyboard_tooltip()
        return self.cam_x, self.cam_y

    def _draw_local(self, console):
        """Placeholder screen for the local (1 x 1) zoom level."""
        if self.region is not None:
            self._draw_region(console)
        console.rgb["bg"][MAP_TOP:MAP_TOP + MAP_HEIGHT, MAP_LEFT:MAP_LEFT + MAP_WIDTH] //= 3
        lines = [
            "LOCAL VIEW (1 x 1)",
            "",
            "Coming in a later step:",
            "a roguelike map with",
            "characters and combat.",
            "",
            "Terrain: " + str(self.local_info["terrain"] if self.local_info else ""),
            "",
            "X: back to region",
        ]
        left, top = MAP_LEFT + 9, MAP_TOP + 14
        console.draw_frame(left, top, 40, len(lines) + 2, fg=(255, 255, 255), bg=(20, 20, 30))
        for i, line in enumerate(lines):
            console.print(left + 2, top + 1 + i, line, fg=(255, 255, 255), bg=(20, 20, 30))

    def _draw_region_settlements(self, console):
        """Glyphs, name labels and the selection marker, clipped to the map."""
        self.label_hits = []
        settlements = region_settlements(
            self.sim.settlements, self.region.region_x, self.region.region_y
        )
        # Draw order: glyphs first, then labels, then the selection marker.
        for settlement in settlements:
            mx, my = settlement_region_pos(settlement)
            x = MAP_LEFT + mx - self.cam_x
            y = MAP_TOP + my - self.cam_y
            if self._on_map(x, y):
                if self.tiles_on() and has_tile(building_tile_name(settlement)):
                    continue
                self._draw_tier_glyph(console, x, y, settlement)
        for settlement in settlements:
            self._draw_settlement_label(console, settlement)
        selected = self.selected_settlement()
        if selected is not None:
            self._draw_selection_marker(console, selected)

    def _draw_tier_glyph(self, console, x, y, settlement):
        if not self._on_map(x, y):
            return
        tier = TIER_BY_ID[settlement.tier]
        console.ch[y, x] = ord(tier["symbol"])
        console.rgb["fg"][y, x] = tuple(tier["colour"])
        if "background" in tier:
            console.rgb["bg"][y, x] = tuple(tier["background"])
        else:
            console.rgb["bg"][y, x] = console.rgb["bg"][y, x] // 2

    def _draw_settlement_label(self, console, settlement):
        mx, my = settlement_region_pos(settlement)
        gx = MAP_LEFT + mx - self.cam_x
        gy = MAP_TOP + my - self.cam_y
        text = overlay_label(settlement, self.overlay, show_name=self.show_labels)
        selected = settlement.id == self.selected_settlement_id
        bg = SELECTED_BG if selected else LABEL_BG
        fg = overlay_label_colour(settlement, self.overlay)
        # Food overlay always shows the mark, even when names are hidden.
        if not text:
            if self._on_map(gx, gy):
                self.label_hits.append((settlement.id, gx, gx, gy))
            return
        label = text
        # Prefer the right of the glyph. If that runs off the map, use the left.
        right_start = gx + 1
        fits_right = right_start + len(label) <= MAP_LEFT + MAP_WIDTH
        if fits_right:
            start = right_start
        else:
            start = gx - len(label)
        x0 = start
        x1 = start + len(label) - 1
        if self._on_map(gx, gy):
            self.label_hits.append((settlement.id, min(gx, x0), max(gx, x1), gy))
        for i, char in enumerate(label):
            x = start + i
            if self._on_map(x, gy):
                console.ch[gy, x] = ord(char)
                console.rgb["fg"][gy, x] = fg
                console.rgb["bg"][gy, x] = bg
        if selected and self._on_map(gx, gy):
            console.rgb["bg"][gy, gx] = SELECTED_BG

    def _draw_selection_marker(self, console, settlement):
        if self.zoom != "region" or self.region is None:
            return
        mx, my = settlement_region_pos(settlement)
        gx = MAP_LEFT + mx - self.cam_x
        gy = MAP_TOP + my - self.cam_y
        text = overlay_label(settlement, self.overlay, show_name=self.show_labels)
        fits_right = (gx + 1) + len(text) <= MAP_LEFT + MAP_WIDTH
        if fits_right:
            marker_x = gx - 1
        else:
            marker_x = gx - len(text) - 1
        if self._on_map(marker_x, gy):
            console.ch[gy, marker_x] = ord(">")
            console.rgb["fg"][gy, marker_x] = (255, 230, 140)
            console.rgb["bg"][gy, marker_x] = SELECTED_BG
            self.label_hits.append((settlement.id, marker_x, marker_x, gy))

    def _draw_cursor(self, console, x, y):
        if not self._on_map(x, y):
            return
        console.rgb["bg"][y, x] = CURSOR_COLOUR
        console.rgb["fg"][y, x] = (255, 255, 255)
        # Keep a settlement glyph visible under the cursor.
        under = None
        if self.zoom == "region":
            mx, my = self._screen_to_map(x, y)
            for settlement in region_settlements(
                self.sim.settlements, self.region.region_x, self.region.region_y
            ):
                gx, gy = settlement_region_pos(settlement)
                if gx == mx and gy == my:
                    under = settlement
                    break
        elif self.zoom == "world":
            under = self._settlement_in_world_cell(x - MAP_LEFT, y - MAP_TOP)
        if under is None:
            console.ch[y, x] = ord("X")
        else:
            console.ch[y, x] = ord(TIER_BY_ID[under.tier]["symbol"])


# Other fonts to try if the bundled one is missing.
FALLBACK_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
]


def _font_path():
    """Bundled DejaVu Sans Mono, or a system monospace font if it is missing."""
    if os.path.exists(FONT_PATH):
        return FONT_PATH, False
    for path in FALLBACK_FONTS:
        if os.path.exists(path):
            print(f"Warning: the font {FONT_PATH} is missing, using {path} instead.")
            return path, True
    raise SystemExit(f"Cannot open the game window: the font file {FONT_PATH} is missing. "
                     "Please restore the fonts/ folder.")


def _fitted_tileset(font_path, tile_size):
    """Build a square tileset whose glyphs fill each cell.

    tcod's TrueType loader draws DejaVu Sans Mono smaller than the 20 x 20
    cell, which leaves wide gaps and makes the 1080p window hard to read.
    We draw the same font with Pillow, then stretch each monospace cell so
    the letter fills the square tile, with a one-pixel margin.
    """
    font_size = max(8, int(round(tile_size * 1.35)))
    font = ImageFont.truetype(font_path, font_size)
    ascent, descent = font.getmetrics()
    line_h = max(1, ascent + descent)
    advance = max(1, int(round(font.getlength("M"))))
    tileset = tcod.tileset.Tileset(tile_size, tile_size)
    # Latin-1 covers the panel text; the extras are map and box-drawing glyphs.
    characters = [chr(code) for code in range(32, 256)]
    characters += list("∙☼Ω…─│┌┐└┘┬┴├┤┼≡■♣♦")
    inner = max(1, tile_size - 2)
    for character in characters:
        source = Image.new("L", (advance, line_h), 0)
        draw = ImageDraw.Draw(source)
        try:
            draw.text((0, 0), character, font=font, fill=255)
        except Exception:
            continue
        fitted = source.resize((inner, inner), Image.Resampling.LANCZOS)
        cell = Image.new("L", (tile_size, tile_size), 0)
        cell.paste(fitted, (1, 1))
        alpha = np.array(cell, dtype=np.uint8)
        rgba = np.zeros((tile_size, tile_size, 4), dtype=np.uint8)
        rgba[:, :, 0:3] = 255
        rgba[:, :, 3] = alpha
        tileset[ord(character)] = rgba
    return tileset


def load_tileset(tile_size=TILE_SIZE):
    """Load the bundled font, fitted to the square cell size."""
    font_path, _fallback = _font_path()
    try:
        return _fitted_tileset(font_path, tile_size)
    except Exception:
        # If Pillow cannot draw the font, fall back to tcod's own loader.
        return tcod.tileset.load_truetype_font(font_path, tile_size, tile_size)


def mouse_cell(event):
    """Console cell under the mouse, after Context.convert_event.

    tcod 21 no longer fills the old event.tile field (it stays None, and
    MouseWheel never had one). After conversion, position is in tiles, so
    integer_position is the cell the player pointed at.
    """
    integer = getattr(event, "integer_position", None)
    if integer is not None:
        return int(integer.x), int(integer.y)
    position = getattr(event, "position", None)
    if position is None:
        return None
    return int(position[0]), int(position[1])


def desktop_usable_size():
    """Usable desktop size in pixels, or None if SDL cannot say."""
    try:
        from tcod.sdl.video import lib
        tcod.lib.SDL_Init(tcod.lib.SDL_INIT_VIDEO)
        display = lib.SDL_GetPrimaryDisplay()
        rect = tcod.ffi.new("SDL_Rect *")
        if lib.SDL_GetDisplayUsableBounds(display, rect) and rect.w > 0 and rect.h > 0:
            return int(rect.w), int(rect.h)
    except Exception:
        return None
    return None


def starting_window_size():
    """A windowed size that fits the desktop, scaling down if needed."""
    native_w = WINDOW_COLUMNS * TILE_SIZE
    native_h = WINDOW_ROWS * TILE_SIZE
    usable = desktop_usable_size()
    if usable is None:
        return native_w, native_h
    max_w, max_h = usable
    # Leave a little room for the title bar when the usable area is the full screen.
    max_h = max(1, max_h - 8)
    scale = min(1.0, max_w / native_w, max_h / native_h)
    return max(320, int(native_w * scale)), max(180, int(native_h * scale))


def present_console(context, console):
    """Show the console, keeping its shape and scaling to the window."""
    context.present(console, keep_aspect=True, integer_scaling=False)


def run_viewer(seed=0, max_frames=None, keys_for_test=None):
    """Open the viewer window. The optional arguments are only used for testing."""
    viewer = Viewer(seed)
    while True:
        action = _run_viewer_window(viewer, max_frames, keys_for_test)
        if action == "slice":
            from charter_and_cinders.slice.game import pick_settlement
            from charter_and_cinders.slice.viewer import run_slice
            chosen = viewer.settlement_for_slice()
            try:
                site = pick_settlement(viewer.sim.settlements, chosen, seed=viewer.world.seed)
            except ValueError as exc:
                viewer.add_log(str(exc), warning=True)
                continue
            run_slice(
                seed=viewer.world.seed,
                settlement=site,
                world=viewer.world,
                settlements=viewer.sim.settlements,
            )
            viewer.add_log("Returned from a life.")
            continue
        if action != "minigames":
            break
        # Close the tcod window first: pygame and tcod both use SDL.
        try:
            from charter_and_cinders.minigames.launcher import run as run_minigames
            run_minigames()
        except Exception as exc:
            viewer.add_log(f"Minigames could not start: {exc}")
        if max_frames is not None or keys_for_test is not None:
            break
    return viewer


def _run_viewer_window(viewer, max_frames=None, keys_for_test=None):
    """Run the tcod map until the player quits or asks for the minigames."""
    tileset = load_tileset()
    window_w, window_h = starting_window_size()
    audio.init_audio()
    audio.play_music("title")

    keys = tcod.event.KeySym
    moves = {
        keys.UP: (0, -1), keys.DOWN: (0, 1), keys.LEFT: (-1, 0), keys.RIGHT: (1, 0),
        keys.W: (0, -1), keys.S: (0, 1), keys.A: (-1, 0), keys.D: (1, 0),
    }

    action = None
    flags = tcod.sdl.video.WindowFlags.RESIZABLE
    with tcod.context.new(width=window_w, height=window_h, tileset=tileset,
                          title="Charter & Cinders", sdl_window_flags=flags) as context:
        console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
        frames = 0
        running = True
        while running:
            viewer.update_hover()
            viewer.draw(console)
            viewer.present(context, console, tileset)
            frames += 1
            if max_frames is not None and frames >= max_frames:
                break
            if keys_for_test is not None:
                events = [tcod.event.KeyDown(scancode=tcod.event.Scancode.UNKNOWN, sym=keys_for_test.pop(0), mod=tcod.event.Modifier(0))] if keys_for_test else []
            else:
                # A short timeout lets the hover tooltip appear without a key press.
                events = tcod.event.wait(0.05)
            for event in events:
                event = context.convert_event(event)
                result = _handle_event(viewer, context, event, keys, moves)
                if result in ("minigames", "slice"):
                    action = result
                    running = False
                    break
                running = result and running
    # Keep the mixer alive when the slice is about to open, so the title
    # theme carries on into house-name entry. Other exits still shut down.
    if action != "slice":
        audio.shutdown_audio()
    return action


def _handle_event(viewer, context, event, keys, moves):
    """Handle one event. Returns False when the window should close."""
    if isinstance(event, tcod.event.Quit):
        viewer.confirm = "quit"
        return True
    if isinstance(event, tcod.event.MouseMotion):
        viewer.last_input = "mouse"
        cell = mouse_cell(event)
        if cell is None:
            viewer.mouse_map = None
            viewer._hide_tooltip()
            return True
        x, y = cell
        if viewer._on_map(x, y) and not viewer._modal_open():
            viewer.mouse_map = (x, y)
        else:
            viewer.mouse_map = None
            viewer._hide_tooltip()
        return True
    if isinstance(event, tcod.event.MouseButtonDown) and event.button == tcod.event.MouseButton.LEFT:
        cell = mouse_cell(event)
        if cell is not None:
            viewer.handle_map_click(*cell)
        return True
    if isinstance(event, tcod.event.MouseWheel):
        cell = mouse_cell(event)
        if cell is not None and cell[0] >= 58:
            viewer.change_group_page(-1 if event.y > 0 else 1)
        return True
    if not isinstance(event, tcod.event.KeyDown):
        return True

    key = event.sym
    viewer.last_input = "keyboard"

    if viewer.confirm is not None:
        if key in (keys.RETURN, keys.KP_ENTER):
            action = viewer.confirm
            viewer.confirm = None
            if action == "quit":
                return False
            if action == "new_world":
                viewer.new_world(int(np.random.SeedSequence().entropy % 1_000_000))
        elif key == keys.ESCAPE:
            viewer.confirm = None
        return True

    if viewer.show_help:
        if key in (keys.F1, keys.ESCAPE):
            viewer.show_help = False
        return True
    if viewer.show_full_legend:
        if key in (keys.F2, keys.ESCAPE):
            viewer.show_full_legend = False
        return True

    if key == keys.F1:
        viewer.show_help = True
        viewer._hide_tooltip()
        return True
    if key == keys.F2:
        viewer.show_full_legend = True
        viewer._hide_tooltip()
        return True
    if key == keys.F3:
        return "minigames"
    if key == keys.F11:
        context.sdl_window.fullscreen = not context.sdl_window.fullscreen
        return True
    if key == keys.ESCAPE:
        if viewer.panel_focus == "panel":
            viewer.panel_focus = "map"
            return True
        viewer.zoom_out()
        return True
    if key == keys.Q:
        viewer.confirm = "quit"
        return True
    if key == keys.R:
        viewer.confirm = "new_world"
        return True

    if key == keys.TAB:
        viewer.toggle_focus()
        return True
    if key == keys.P:
        return "slice"
    if key == keys.O:
        viewer.toggle_panel_tab()
        return True
    if key == keys.N:
        viewer.show_labels = not viewer.show_labels
        return True
    if key == keys.V:
        viewer.cycle_overlay()
        return True
    if key == keys.G:
        viewer.cycle_sort()
        return True
    if key == keys.L:
        viewer.add_log("The message log keeps the latest events.")
        return True
    if key == keys.M:
        muted = audio.toggle_mute()
        viewer.add_log("Sound muted." if muted else "Sound on.")
        if not muted:
            audio.play_music("title")
        return True
    if key == keys.K:
        # T advances the month, so K toggles tiles on the world viewer.
        viewer.toggle_tiles()
        return True

    if viewer.panel_focus == "panel":
        if key == keys.UP:
            viewer.move_group(-1)
            return True
        if key == keys.DOWN:
            viewer.move_group(1)
            return True
        if key == keys.PAGEUP:
            viewer.change_group_page(-1)
            return True
        if key == keys.PAGEDOWN:
            viewer.change_group_page(1)
            return True

    if key in moves:
        dx, dy = moves[key]
        if event.mod & tcod.event.Modifier.SHIFT:
            dx, dy = dx * FAST_STEP, dy * FAST_STEP
        viewer.move(dx, dy)
        return True
    if key in (keys.RETURN, keys.KP_ENTER, keys.Z):
        viewer.zoom_in()
        return True
    if key == keys.X:
        viewer.zoom_out()
        return True
    if key in (keys.N1, keys.KP_1):
        viewer.set_zoom("local")
        return True
    if key in (keys.N2, keys.KP_2):
        viewer.set_zoom("region")
        return True
    if key in (keys.N3, keys.KP_3):
        viewer.set_zoom("world")
        return True
    if key == keys.SPACE:
        found = viewer.settlement_under_cursor()
        if found is not None:
            viewer.select_settlement(found)
        return True
    if key == keys.LEFTBRACKET:
        viewer.cycle_settlement(-1)
        return True
    if key == keys.RIGHTBRACKET:
        viewer.cycle_settlement(1)
        return True
    if key == keys.T:
        if event.mod & tcod.event.Modifier.SHIFT:
            viewer.advance(12)
        else:
            viewer.advance(1)
        return True
    return True
