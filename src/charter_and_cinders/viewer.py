"""Interactive map viewer for Charter & Cinders, using tcod.

Zoom levels:
  World  - the whole world map (400 x 250 tiles)
  Region - one 100 x 100 region
  Local  - placeholder for the 1 x 1 roguelike view (later step)

Controls:
  Arrow keys or W A S D   move the cursor
  Shift + arrow keys      move the cursor quickly (10 tiles)
  Enter or Z              zoom in
  Esc or X                zoom out (Esc on the world view quits)
  T                       advance one month
  Shift + T               advance 12 months (one year)
  R                       generate a new world with a random seed
  Q                       quit
"""

import os
from importlib.resources import files

import numpy as np
import tcod
import tcod.event

from charter_and_cinders.population import PROFESSION_BY_ID, RACE_BY_ID, make_character
from charter_and_cinders.region import (
    generate_local,
    generate_region,
    region_of_world_tile,
    region_tile_info,
)
from charter_and_cinders.settlements import TIER_BY_ID, settlement_at
from charter_and_cinders.simulation import Simulation
from charter_and_cinders.world import TERRAIN_TYPES

PANEL_WIDTH = 34

# The window is measured in square cells. 12 x 12 pixel cells keep the text
# readable, and 106 x 66 cells make a window of 1272 x 792 pixels, which fits
# easily on a 1920 x 1080 screen.
TILE_SIZE = 12
WINDOW_COLUMNS = 106
WINDOW_ROWS = 66
FAST_STEP = 10

FONT_PATH = str(files("charter_and_cinders").joinpath("fonts", "DejaVuSansMono.ttf"))
RIVER_COLOUR = (90, 170, 255)
TERRAIN_COLOURS = np.array([t["colour"] for t in TERRAIN_TYPES], dtype=np.uint8)
TERRAIN_SYMBOLS = np.array([ord(t["symbol"]) for t in TERRAIN_TYPES], dtype=np.int32)
CURSOR_COLOUR = (255, 60, 60)


class Viewer:
    def __init__(self, seed=0):
        self.sim = Simulation(seed)
        self.world = self.sim.world
        self.zoom = "world"
        self.message = ""
        # Cursor positions on each level.
        self.wx, self.wy = self.world.width // 2, self.world.height // 2
        self.region = None
        self.rx, self.ry = 50, 50
        self.local_info = None

    # -- helpers ------------------------------------------------------------

    def new_world(self, seed):
        self.sim = Simulation(seed)
        self.world = self.sim.world
        self.zoom = "world"
        self.region = None
        self.wx = int(np.clip(self.wx, 0, self.world.width - 1))
        self.wy = int(np.clip(self.wy, 0, self.world.height - 1))
        self.message = f"New world, seed {seed}"

    def zoom_in(self):
        if self.zoom == "world":
            region_x, region_y = region_of_world_tile(self.wx, self.wy)
            self.region = generate_region(self.world, region_x, region_y)
            # Put the cursor on the part of the region that matches the world tile.
            self.rx = (self.wx % 10) * 10 + 5
            self.ry = (self.wy % 10) * 10 + 5
            self.zoom = "region"
            self.message = f"Region ({region_x}, {region_y})"
        elif self.zoom == "region":
            self.local_info = generate_local(self.world, self.region, self.rx, self.ry)
            self.zoom = "local"
            self.message = "Local view is a placeholder for now"

    def zoom_out(self):
        if self.zoom == "local":
            self.zoom = "region"
            self.message = ""
            return True
        if self.zoom == "region":
            # Move the world cursor to the world tile under the region cursor.
            self.wx = self.region.region_x * 10 + self.rx // 10
            self.wy = self.region.region_y * 10 + self.ry // 10
            self.zoom = "world"
            self.message = ""
            return True
        return False  # already on the world view: Esc quits

    def move(self, dx, dy):
        if self.zoom == "world":
            self.wx = int(np.clip(self.wx + dx, 0, self.world.width - 1))
            self.wy = int(np.clip(self.wy + dy, 0, self.world.height - 1))
        elif self.zoom == "region":
            h, w = self.region.terrain.shape
            self.rx = int(np.clip(self.rx + dx, 0, w - 1))
            self.ry = int(np.clip(self.ry + dy, 0, h - 1))

    def advance(self, months):
        self.sim.run(months)
        word = "month" if months == 1 else "months"
        self.message = f"{months} {word} passed: {self.sim.date_text}"

    def settlement_under_cursor(self):
        """The settlement on the world tile under the cursor, or None."""
        if self.zoom == "world":
            return settlement_at(self.sim.settlements, self.wx, self.wy)
        if self.region is not None:
            wx = self.region.region_x * 10 + self.rx // 10
            wy = self.region.region_y * 10 + self.ry // 10
            return settlement_at(self.sim.settlements, wx, wy)
        return None

    # -- drawing ------------------------------------------------------------

    def draw(self, console):
        console.clear()
        if self.zoom == "world":
            self._draw_world(console)
        elif self.zoom == "region":
            self._draw_region(console)
        else:
            self._draw_local(console)
        self._draw_panel(console)

    def _view_size(self, console):
        """Size of the map area (everything left of the side panel)."""
        return console.width - PANEL_WIDTH, console.height

    def _camera(self, console, cursor_x, cursor_y, map_w, map_h):
        """Top-left corner of the visible part of the map, keeping the cursor in view."""
        view_w, view_h = self._view_size(console)
        cam_x = cursor_x - view_w // 2
        cam_y = cursor_y - view_h // 2
        cam_x = max(0, min(cam_x, map_w - view_w))
        cam_y = max(0, min(cam_y, map_h - view_h))
        return cam_x, cam_y

    def _paint(self, console, terrain, river, cam_x, cam_y):
        """Draw the visible part of a terrain grid (numpy makes this quick)."""
        view_w, view_h = self._view_size(console)
        map_h, map_w = terrain.shape
        # Only the part of the view that is actually on the map.
        cols = min(view_w, map_w - cam_x)
        rows = min(view_h, map_h - cam_y)
        terrain = terrain[cam_y:cam_y + rows, cam_x:cam_x + cols]
        river = river[cam_y:cam_y + rows, cam_x:cam_x + cols]
        bg = TERRAIN_COLOURS[terrain]
        fg = TERRAIN_COLOURS[terrain] // 2
        chars = TERRAIN_SYMBOLS[terrain].copy()
        bg[river] = RIVER_COLOUR
        fg[river] = (20, 60, 110)
        chars[river] = ord("~")
        console.rgb["bg"][:rows, :cols] = bg
        console.rgb["fg"][:rows, :cols] = fg
        console.ch[:rows, :cols] = chars

    def _draw_world(self, console):
        h, w = self.world.terrain.shape
        cam_x, cam_y = self._camera(console, self.wx, self.wy, w, h)
        self._paint(console, self.world.terrain, self.world.river, cam_x, cam_y)
        self._draw_settlements(console, cam_x, cam_y, region=False)
        self._draw_cursor(console, self.wx - cam_x, self.wy - cam_y)

    def _draw_region(self, console):
        h, w = self.region.terrain.shape
        cam_x, cam_y = self._camera(console, self.rx, self.ry, w, h)
        self._paint(console, self.region.terrain, self.region.river, cam_x, cam_y)
        self._draw_settlements(console, cam_x, cam_y, region=True)
        self._draw_cursor(console, self.rx - cam_x, self.ry - cam_y)
        return cam_x, cam_y

    def _draw_local(self, console):
        """Placeholder screen for the local (1 x 1) zoom level."""
        # Show the region dimmed behind a message box.
        self._draw_region(console)
        view_w, view_h = self._view_size(console)
        console.rgb["bg"][:view_h, :view_w] //= 3
        lines = [
            "LOCAL VIEW (1 x 1)",
            "",
            "Coming in a later step:",
            "a roguelike map with",
            "characters and combat.",
            "",
            "Terrain: " + str(self.local_info['terrain']),
            "",
            "Esc or X: back to region",
        ]
        left, top = view_w // 2 - 20, view_h // 2 - 6
        console.draw_frame(left, top, 40, len(lines) + 2, fg=(255, 255, 255), bg=(20, 20, 30))
        for i, line in enumerate(lines):
            console.print(left + 2, top + 1 + i, line, fg=(255, 255, 255), bg=(20, 20, 30))

    def _draw_settlements(self, console, cam_x, cam_y, region):
        """Draw each visible settlement with its tier's symbol and colour."""
        view_w, view_h = self._view_size(console)
        for s in self.sim.settlements:
            if region:
                # A settlement sits in the middle of its 10 x 10 block of region tiles.
                if not (self.region.region_x * 10 <= s.x < self.region.region_x * 10 + 10
                        and self.region.region_y * 10 <= s.y < self.region.region_y * 10 + 10):
                    continue
                mx = (s.x % 10) * 10 + 5
                my = (s.y % 10) * 10 + 5
            else:
                mx, my = s.x, s.y
            x, y = mx - cam_x, my - cam_y
            if 0 <= x < view_w and 0 <= y < view_h:
                tier = TIER_BY_ID[s.tier]
                console.ch[y, x] = ord(tier["symbol"])
                console.rgb["fg"][y, x] = tuple(tier["colour"])
                if "background" in tier:
                    console.rgb["bg"][y, x] = tuple(tier["background"])
                else:
                    # Darken the ground so the symbol stands out.
                    console.rgb["bg"][y, x] = console.rgb["bg"][y, x] // 2

    def _draw_cursor(self, console, x, y):
        view_w, view_h = self._view_size(console)
        if 0 <= x < view_w and 0 <= y < view_h:
            console.rgb["bg"][y, x] = CURSOR_COLOUR
            console.rgb["fg"][y, x] = (255, 255, 255)
            # On a settlement, keep its symbol so you can see what it is.
            if self.settlement_under_cursor() is None:
                console.ch[y, x] = ord("X")

    def _draw_panel(self, console):
        left = console.width - PANEL_WIDTH + 1
        console.draw_rect(console.width - PANEL_WIDTH, 0, PANEL_WIDTH, console.height, ord(" "), bg=(15, 15, 22))

        if self.zoom == "world":
            info = self.world.tile_info(self.wx, self.wy)
            title = "WORLD VIEW"
        elif self.zoom == "region":
            info = region_tile_info(self.world, self.region, self.rx, self.ry)
            title = f"REGION ({self.region.region_x}, {self.region.region_y})"
        else:
            info = self.local_info
            title = "LOCAL VIEW"

        y = 1
        console.print(left, y, "CHARTER & CINDERS", fg=(255, 214, 120))
        y += 1
        console.print(left, y, title, fg=(200, 200, 255))
        y += 1
        console.print(left, y, f"Seed: {self.world.seed}", fg=(180, 180, 180))
        y += 1
        console.print(left, y, f"Date: {self.sim.date_text}", fg=(255, 226, 140))
        y += 2

        console.print(left, y, f"Tile: {info['x']}, {info['y']}", fg=(220, 220, 220))
        y += 1
        console.print(left, y, f"Terrain: {info['terrain']}", fg=(255, 255, 255))
        y += 1
        if info.get("river"):
            console.print(left, y, "River runs through here", fg=RIVER_COLOUR)
        y += 1
        if info.get("continent"):
            console.print(left, y, f"Continent: {info['continent']}", fg=(255, 255, 255))
            y += 1
            if info.get("kind"):
                kind = "Developed" if info["kind"] == "developed" else "Tribal"
                console.print(left, y, f"Type: {kind}", fg=(255, 226, 140) if kind == "Developed" else (200, 225, 255))
            y += 1
        else:
            console.print(left, y, "Continent: none (open sea)", fg=(160, 180, 220))
            y += 2
        passable = "yes" if info["passable"] else "no"
        console.print(left, y, f"Passable: {passable}", fg=(200, 200, 200))
        y += 1
        if info["passable"]:
            console.print(left, y, f"Move cost: {info['movement_cost']}", fg=(200, 200, 200))
        y += 2

        if self.zoom == "world":
            region_x, region_y = region_of_world_tile(self.wx, self.wy)
            console.print(left, y, f"Region here: ({region_x}, {region_y})", fg=(180, 180, 180))
            y += 2

        settlement = self.settlement_under_cursor()
        if settlement is not None:
            y = self._draw_settlement_info(console, left, y, settlement)
        else:
            console.print(left, y, "CONTINENTS", fg=(255, 214, 120))
            y += 1
            for c in self.world.continents:
                kind = "developed" if c["kind"] == "developed" else "tribal"
                colour = (255, 226, 140) if kind == "developed" else (200, 225, 255)
                console.print(left, y, f"{c['name'][:16]:<16} {kind}", fg=colour)
                y += 1
            y += 1
            y = self._draw_tier_key(console, left, y)

        console.print(left, y, "CONTROLS", fg=(255, 214, 120))
        y += 1
        for line in ["Arrows/WASD  move", "Shift+arrows fast", "Enter/Z      zoom in", "Esc/X        zoom out",
                     "T            +1 month", "Shift+T      +1 year",
                     "R            new seed", "Q            quit"]:
            console.print(left, y, line, fg=(190, 190, 190))
            y += 1
        if self.message:
            # Wrap the message so none of it is cut off.
            width = PANEL_WIDTH - 2
            lines = [self.message[i:i + width] for i in range(0, len(self.message), width)]
            shown = lines[-3:]
            for i, line in enumerate(shown):
                console.print(left, console.height - len(shown) + i, line, fg=(255, 180, 120))


    def _draw_tier_key(self, console, left, y):
        console.print(left, y, "SETTLEMENTS", fg=(255, 214, 120))
        y += 1
        for tier in TIER_BY_ID.values():
            console.print(left, y, tier["symbol"], fg=tuple(tier["colour"]),
                          bg=tuple(tier.get("background", (15, 15, 22))))
            console.print(left + 2, y, tier["name"], fg=(200, 200, 200))
            y += 1
        return y + 1

    def _draw_settlement_info(self, console, left, y, s):
        """Show the settlement under the cursor in the side panel."""
        width = PANEL_WIDTH - 2
        tier = TIER_BY_ID[s.tier]
        console.print(left, y, tier["symbol"], fg=tuple(tier["colour"]),
                      bg=tuple(tier.get("background", (15, 15, 22))))
        console.print(left + 2, y, s.name[:width - 2], fg=(255, 255, 255))
        y += 1
        continent = self.world.continents[s.continent]
        console.print(left, y, f"{s.tier_name} in {continent['name']}"[:width], fg=(255, 226, 140))
        y += 1
        console.print(left, y, f"Population: {int(round(s.population)):,}", fg=(220, 220, 220))
        y += 1
        buildings = ", ".join(b.capitalize() for b in s.buildings) or "none"
        console.print(left, y, f"Buildings: {buildings}"[:width], fg=(200, 200, 200))
        y += 1
        balance = s.food_balance
        word = "surplus" if balance >= 0 else "shortage"
        colour = (150, 230, 150) if balance >= 0 else (255, 140, 120)
        console.print(left, y, f"Food: {balance:+,.0f} ({word})", fg=colour)
        y += 1
        console.print(left, y, f"Happiness: {s.happiness:.0f}/100", fg=(220, 220, 220))
        y += 2

        def top(label, key, count=3):
            nonlocal y
            totals = {}
            for g in s.groups:
                totals[key(g)] = totals.get(key(g), 0) + g.size
            console.print(left, y, label, fg=(255, 214, 120))
            y += 1
            for name, size in sorted(totals.items(), key=lambda kv: -kv[1])[:count]:
                console.print(left, y, f" {name[:width - 9]:<{width - 9}} {int(round(size)):>6,}", fg=(210, 210, 210))
                y += 1

        top("Top races", lambda g: RACE_BY_ID[g.race]["name"])
        top("Top jobs", lambda g: PROFESSION_BY_ID[g.profession]["name"])
        top("Classes", lambda g: g.social_class.capitalize(), 4)
        y += 1

        # One example person from the largest group.
        if s.groups:
            biggest = max(s.groups, key=lambda g: g.size)
            person = make_character(biggest, self.world.seed, s.id, s.name)
            console.print(left, y, "SOMEONE WHO LIVES HERE", fg=(255, 214, 120))
            y += 1
            console.print(left, y, f"{person.name}, {person.age}, {person.subrace}"[:width], fg=(210, 210, 210))
            y += 1
            console.print(left, y, f"{person.profession}, {person.social_class}"[:width], fg=(210, 210, 210))
            y += 1
            console.print(left, y, ", ".join(person.traits)[:width], fg=(180, 180, 180))
            y += 2
        return y


def _shade(colour, factor):
    return tuple(int(c * factor) for c in colour)


# Other fonts to try if the bundled one is missing.
FALLBACK_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
]


def load_tileset():
    """Load the bundled font, or another monospace font if it is missing."""
    if os.path.exists(FONT_PATH):
        return tcod.tileset.load_truetype_font(FONT_PATH, TILE_SIZE, TILE_SIZE)
    for path in FALLBACK_FONTS:
        if os.path.exists(path):
            print(f"Warning: the font {FONT_PATH} is missing, using {path} instead.")
            return tcod.tileset.load_truetype_font(path, TILE_SIZE, TILE_SIZE)
    raise SystemExit(f"Cannot open the game window: the font file {FONT_PATH} is missing. "
                     "Please restore the fonts/ folder.")


def run_viewer(seed=0, max_frames=None, keys_for_test=None):
    """Open the viewer window. The optional arguments are only used for testing."""
    viewer = Viewer(seed)
    width = WINDOW_COLUMNS
    height = WINDOW_ROWS

    # Use the font bundled with the game, so it looks the same on every computer.
    tileset = load_tileset()

    keys = tcod.event.KeySym
    moves = {
        keys.UP: (0, -1), keys.DOWN: (0, 1), keys.LEFT: (-1, 0), keys.RIGHT: (1, 0),
        keys.W: (0, -1), keys.S: (0, 1), keys.A: (-1, 0), keys.D: (1, 0),
    }

    with tcod.context.new(columns=width, rows=height, tileset=tileset,
                          title="Charter & Cinders") as context:
        console = tcod.console.Console(width, height)
        frames = 0
        running = True
        while running:
            viewer.draw(console)
            context.present(console)
            frames += 1
            if max_frames is not None and frames >= max_frames:
                break
            if keys_for_test is not None:
                # Testing only: pretend these keys were pressed, one per frame.
                events = [tcod.event.KeyDown(scancode=tcod.event.Scancode.UNKNOWN, sym=keys_for_test.pop(0), mod=tcod.event.Modifier(0))] if keys_for_test else []
            else:
                events = tcod.event.wait()
            for event in events:
                if isinstance(event, tcod.event.Quit):
                    running = False
                elif isinstance(event, tcod.event.KeyDown):
                    key = event.sym
                    if key in moves:
                        dx, dy = moves[key]
                        if event.mod & tcod.event.Modifier.SHIFT:
                            dx, dy = dx * FAST_STEP, dy * FAST_STEP
                        viewer.move(dx, dy)
                    elif key in (keys.RETURN, keys.KP_ENTER, keys.Z):
                        viewer.zoom_in()
                    elif key == keys.X:
                        viewer.zoom_out()
                    elif key == keys.ESCAPE:
                        if not viewer.zoom_out():
                            running = False
                    elif key == keys.T:
                        if event.mod & tcod.event.Modifier.SHIFT:
                            viewer.advance(12)
                        else:
                            viewer.advance(1)
                    elif key == keys.R:
                        viewer.new_world(int(np.random.SeedSequence().entropy % 1_000_000))
                    elif key == keys.Q:
                        running = False
    return viewer
