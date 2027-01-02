"""Browser and pygame viewer for Charter & Cinders.

This module draws the same world, region, settlement and simulation data as
the desktop tcod viewer, but it uses pygame-ce so it can run in a phone
browser. The desktop viewer is left unchanged.

The first screen is "Tap to start", because browsers only allow sound after
a tap or click. After that tap the title theme plays if the file is present.
"""

import asyncio
import sys
from pathlib import Path

import pygame

from charter_and_cinders.settings import set_tiles_chosen, tiles_chosen
from charter_and_cinders.web_assets import find_title_audio, find_title_image
from charter_and_cinders.web_camera import (
    TAP_SLOP_CSS_PX,
    clamp,
    clamp_camera,
    cluster_badges,
    css_to_framebuffer,
    fit_tile_size,
    is_tap,
    pan_camera,
    panel_scroll_by,
    pinch_distance,
    pinch_tile_size,
    screen_to_tile,
    settlement_badge_radius,
    tile_centre,
    touch_target_px,
    zoom_at,
)
from charter_and_cinders.web_layout import (
    choose_layout,
    hit_button,
    painted_menu_cover,
    play_buttons,
    title_buttons,
    title_image_placement,
)

# Tile drawing pulls in numpy. Keep that import off the title screen so the
# browser can show Tap to start before the numpy wheel has finished loading.
TILE_SIZE = 20
_TILES = None


def _tiles():
    """Load the tile helpers the first time a map actually needs them.

    The browser build may not have Pillow yet. A failed import must not
    stop the world map: callers fall back to the colour map.
    """
    global _TILES
    if _TILES is None:
        try:
            from charter_and_cinders import tiles as tile_mod
        except Exception as exc:
            # Pillow may still be installing. Leave the cache empty so a
            # later frame can try again, and draw the colour map meanwhile.
            print("tiles unavailable:", type(exc).__name__, exc)
            return None
        _TILES = tile_mod
    return _TILES


def tiles_ready():
    tiles = _tiles()
    if tiles is None:
        return False
    try:
        return bool(tiles.tiles_ready())
    except Exception as exc:
        print("tiles not ready:", type(exc).__name__, exc)
        return False


def has_tile(name):
    tiles = _tiles()
    if tiles is None:
        return False
    try:
        return bool(tiles.has_tile(name))
    except Exception:
        return False


def building_tile_name(settlement):
    tiles = _tiles()
    if tiles is None:
        return None
    return tiles.building_tile_name(settlement)


# Colours for the plain title screen and the game chrome.
INK = (18, 14, 12)
PARCHMENT = (236, 224, 196)
GOLD = (232, 196, 96)
PANEL = (28, 24, 22)
BUTTON = (72, 48, 32)
BUTTON_EDGE = (232, 196, 96)
RIVER = (90, 170, 255)
SELECT = (255, 80, 70)

FONT_PATH = Path(__file__).resolve().parent / "fonts" / "DejaVuSansMono.ttf"
_FONT_CACHE = {}
_GLYPH_CACHE = {}
_BADGE_CACHE = {}

WORLD_ZOOM_MIN = 1.0
WORLD_ZOOM_MAX = 28.0
REGION_ZOOM_MIN = 2.0
REGION_ZOOM_MAX = 24.0


def _font(size):
    """Load the bundled font, or pygame's default if the file is missing."""
    size = max(12, int(size))
    cached = _FONT_CACHE.get(size)
    if cached is not None:
        return cached
    if FONT_PATH.is_file():
        font = pygame.font.Font(str(FONT_PATH), size)
    else:
        font = pygame.font.Font(None, size)
    _FONT_CACHE[size] = font
    return font


def _badge_sprite(tier, radius):
    """Pre-draw one settlement badge so a moving map only blits it."""
    key = (tier["id"], int(radius))
    cached = _BADGE_CACHE.get(key)
    if cached is not None:
        return cached
    radius = int(radius)
    size = radius * 2 + 8
    sprite = pygame.Surface((size, size), pygame.SRCALPHA)
    centre = size // 2
    background = tuple(tier.get("background", (30, 25, 20)))
    colour = tuple(tier["colour"])
    pygame.draw.circle(sprite, (12, 10, 8), (centre, centre), radius + 3)
    pygame.draw.circle(sprite, background, (centre, centre), radius)
    pygame.draw.circle(sprite, colour, (centre, centre), radius, 3)
    glyph = _glyph(tier["symbol"], colour, max(16, int(radius * 0.85)))
    sprite.blit(glyph, glyph.get_rect(center=(centre, centre)))
    _BADGE_CACHE[key] = sprite
    return sprite


def _glyph(symbol, colour, size):
    """Return a cached badge letter. Rendering text every frame is expensive."""
    key = (symbol, tuple(colour), int(size))
    cached = _GLYPH_CACHE.get(key)
    if cached is None:
        cached = _font(size).render(symbol, True, colour)
        _GLYPH_CACHE[key] = cached
    return cached


def _terrain_surface(terrain, river):
    """Turn a terrain grid into a pygame surface, one pixel per tile.

    pygame.surfarray refuses to load if numpy was imported after pygame.
    The browser title screen starts first, so this draws the map directly.
    """
    from charter_and_cinders.world import TERRAIN_TYPES

    height = len(terrain)
    width = len(terrain[0])
    surface = pygame.Surface((width, height))
    pixels = pygame.PixelArray(surface)
    for y in range(height):
        for x in range(width):
            if river[y][x]:
                colour = RIVER
            else:
                colour = TERRAIN_TYPES[int(terrain[y][x])]["colour"]
            pixels[x, y] = surface.map_rgb(colour)
    del pixels
    return surface


def _rgba_surface(array):
    """Copy an RGBA numpy array into a pygame surface."""
    import numpy as np

    pixels = np.ascontiguousarray(array)
    height, width = pixels.shape[:2]
    surface = pygame.image.frombuffer(pixels.tobytes(), (width, height), "RGBA")
    return surface.convert_alpha()


def _tile_region_surface(region, settlements, seed):
    """Paint one region with the 20 px tile sheet, or None if tiles cannot load."""
    if region is None or not tiles_ready():
        return None
    import numpy as np

    from charter_and_cinders.settlement_ui import (
        region_settlements,
        settlement_region_pos,
    )
    from charter_and_cinders.world import TERRAIN_TYPES

    tiles = _tiles()
    height, width = region.terrain.shape
    pixels = np.zeros((height * TILE_SIZE, width * TILE_SIZE, 4), dtype=np.uint8)
    water = tiles.region_water_mask(region)
    for y in range(height):
        for x in range(width):
            name = tiles.region_ground_name(region, x, y, seed, water)
            if tiles.draw_tile(pixels, name, x, y):
                continue
            # Missing name: keep a flat terrain colour for that cell.
            if region.river[y, x]:
                colour = RIVER
            else:
                colour = TERRAIN_TYPES[int(region.terrain[y, x])]["colour"]
            pixels[y * TILE_SIZE:(y + 1) * TILE_SIZE, x * TILE_SIZE:(x + 1) * TILE_SIZE, 0] = colour[0]
            pixels[y * TILE_SIZE:(y + 1) * TILE_SIZE, x * TILE_SIZE:(x + 1) * TILE_SIZE, 1] = colour[1]
            pixels[y * TILE_SIZE:(y + 1) * TILE_SIZE, x * TILE_SIZE:(x + 1) * TILE_SIZE, 2] = colour[2]
            pixels[y * TILE_SIZE:(y + 1) * TILE_SIZE, x * TILE_SIZE:(x + 1) * TILE_SIZE, 3] = 255
    for settlement in region_settlements(settlements, region.region_x, region.region_y):
        mx, my = settlement_region_pos(settlement)
        building = tiles.building_tile_name(settlement)
        left, top = tiles.building_origin(mx, my, building)
        tiles.draw_tile(pixels, building, left, top)
        if "workshop" in (settlement.buildings or []) and building != "building.forge":
            tiles.draw_tile(pixels, "building.forge", mx + 2, my - 1)
    return _rgba_surface(pixels)


class TitleAudio:
    """Browser wrapper around the shared music API.

    The desktop viewer uses the same play_music("title") call. The browser
    waits until Tap to start, and stays silent if the theme cannot play.
    """

    def __init__(self, extra_roots=None):
        self.extra_roots = extra_roots or []
        self.path = find_title_audio(self.extra_roots)
        self.muted = False

    def play(self):
        """Start the title theme. Missing files and mixer errors are ignored."""
        try:
            from charter_and_cinders import audio
            if self.path is not None:
                audio.add_audio_dir(self.path.parent)
            audio.play_music("title")
            self.muted = audio.is_muted()
        except Exception:
            return

    def toggle_mute(self):
        try:
            from charter_and_cinders import audio
            self.muted = audio.toggle_mute()
            if not self.muted:
                audio.play_music("title")
        except Exception:
            self.muted = not self.muted
        return self.muted


class WebGame:
    """The phone-friendly game: title screen, world map, region view and buttons."""

    def __init__(self, seed=42, extra_roots=None):
        self.seed = int(seed)
        self.extra_roots = extra_roots or []
        self.screen = None
        self.phase = "title"  # title, loading, play
        self.loading_text = "Tap to start"
        self.sim = None
        self.zoom = "world"
        self.region = None
        self.tile_x = 0
        self.tile_y = 0
        self.selected = None
        self.cam_x = 0.0
        self.cam_y = 0.0
        self.tile_size = 4.0
        self.world_surface = None
        self.region_surface = None
        self.region_tile_surface = None
        self.use_tiles = tiles_chosen()
        self.message = ""
        self.audio = None
        self.title_image = None
        self.buttons = []
        self.title_button_list = []
        self.layout = None
        self.window_size = (0, 0)
        self.touch_px = 48.0
        self.css_scale_x = 1.0
        self.css_scale_y = 1.0

        # Pointer tracking for tap, drag and pinch.
        self.pointers = {}
        self.drag_start = None
        self.dragging = False
        self.pinch_start_distance = None
        self.pinch_start_tile = None
        self.last_touch_ms = 0
        self.busy = False
        self.panel_scroll = 0.0
        self.panel_content_h = 0
        self.panel_view_h = 0
        self.groups_expanded = False
        self.legend_open = False
        self.chooser = None
        self.groups_hit = None
        self.confirm_new_world = False
        self.dialogue_state = None
        self.scaled_key = None
        self.scaled_surface = None
        self.scaled_origin = (0, 0)
        self.start_failed = False
        self.retry_rect = None
        self._tools_ready = False
        self._tools_error = None
        self._tools_lock = None
        self.badge_offsets = {}
        self.badge_cache_key = None
        self.badge_cache = None
        self.view_surface = None
        self.panel_surface = None
        self.panel_key = None
        self.bar_surface = None
        self.bar_key = None
        self.frame_key = None
        self.dirty = True

    # -- setup --------------------------------------------------------------

    def open_window(self):
        pygame.init()
        pygame.display.set_caption("Charter & Cinders")
        # A resizable window lets the layout follow a phone turning sideways.
        self.screen = pygame.display.set_mode((960, 640), pygame.RESIZABLE)
        self._fit_browser_canvas()
        self.audio = TitleAudio(self.extra_roots)
        image_path = find_title_image(self.extra_roots)
        if image_path is not None:
            try:
                self.title_image = pygame.image.load(str(image_path)).convert()
            except pygame.error:
                self.title_image = None
        self._refresh_metrics()
        self._set_stage("title", "Tap to start")

    def _set_stage(self, name, detail):
        """Tell the boot overlay which step is running."""
        if sys.platform != "emscripten":
            return
        try:
            import platform
            platform.window.ccSetStage(name, detail)
        except Exception:
            return

    def _fit_browser_canvas(self):
        """Make the pygame window fill a phone screen.

        pygbag otherwise keeps a square or letterboxed canvas, which leaves
        grey bars and puts taps in the wrong place.
        """
        if sys.platform != "emscripten":
            return
        try:
            import platform
            width = int(platform.window.innerWidth)
            height = int(platform.window.innerHeight)
            if width < 2 or height < 2:
                return
            # Draw at the phone's pixel ratio, capped so the map stays affordable.
            ratio = float(getattr(platform.window, "devicePixelRatio", 1) or 1)
            ratio = max(1.0, min(3.0, ratio))
            pixel_w = max(2, int(round(width * ratio)))
            pixel_h = max(2, int(round(height * ratio)))
            # Stop pygbag resizing the canvas back to its default shape.
            platform.window.python.config.user_canvas_managed = 1
            canvas = platform.window.canvas
            canvas.width = pixel_w
            canvas.height = pixel_h
            canvas.style.width = f"{width}px"
            canvas.style.height = f"{height}px"
            canvas.style.left = "0px"
            canvas.style.top = "0px"
            canvas.style.margin = "0"
            if self.screen is None or self.screen.get_size() != (pixel_w, pixel_h):
                self.screen = pygame.display.set_mode((pixel_w, pixel_h), pygame.RESIZABLE)
        except Exception:
            return

    def _css_size(self):
        """Best guess at the canvas size in CSS pixels."""
        width, height = self.screen.get_size()
        if sys.platform == "emscripten":
            try:
                import platform
                canvas = platform.window.canvas
                css_w = float(canvas.clientWidth) or width
                css_h = float(canvas.clientHeight) or height
                return css_w, css_h
            except Exception:
                return float(width), float(height)
        return float(width), float(height)

    def _safe_insets(self):
        """Phone safe-area insets, converted into framebuffer pixels."""
        if sys.platform != "emscripten" or self.screen is None:
            return (0, 0, 0, 0)
        try:
            import platform
            raw = platform.window.ccSafeInsets()
            css_w, css_h = self._css_size()
            width, height = self.screen.get_size()
            scale_x = width / css_w if css_w else 1.0
            scale_y = height / css_h if css_h else 1.0
            return (
                int(float(raw.top) * scale_y),
                int(float(raw.right) * scale_x),
                int(float(raw.bottom) * scale_y),
                int(float(raw.left) * scale_x),
            )
        except Exception:
            return (0, 0, 0, 0)

    def _refresh_metrics(self):
        width, height = self.screen.get_size()
        css_w, css_h = self._css_size()
        self.css_scale_x = width / css_w if css_w else 1.0
        self.css_scale_y = height / css_h if css_h else 1.0
        self.touch_px = touch_target_px(width, css_w)
        self.layout = choose_layout(width, height, self.touch_px, self._safe_insets())
        self.window_size = (width, height)
        self._rebuild_buttons()

    def _rebuild_buttons(self):
        if self.phase != "play" or self.layout is None:
            self.buttons = []
            return
        self.buttons = play_buttons(self.layout, self.zoom, self.touch_px)
        if sys.platform == "emscripten":
            try:
                import platform
                platform.window.ccPlayButtons = [
                    {"label": button["label"], "rect": list(button["rect"])}
                    for button in self.buttons
                ]
                platform.window.ccSafe = list(self._safe_insets())
            except Exception:
                pass

    # -- world --------------------------------------------------------------

    def _map_size(self):
        if self.zoom == "region" and self.region is not None:
            return self.region.terrain.shape[1], self.region.terrain.shape[0]
        return self.sim.world.width, self.sim.world.height

    def _ui_scale(self):
        """Framebuffer pixels per CSS pixel. The canvas is drawn at this scale."""
        if self.screen is None:
            return 1.0
        css_w, _css_h = self._css_size()
        width = self.screen.get_width()
        if css_w <= 0:
            return 1.0
        return max(1.0, width / css_w)

    def _px(self, css_px):
        """Turn a CSS pixel length into framebuffer pixels."""
        return css_px * self._ui_scale()

    def _font_px(self, size):
        return _font(max(12, int(round(size * self._ui_scale()))))

    def _badge_radius(self):
        scale = self._ui_scale()
        css_touch = self.touch_px / scale if scale else self.touch_px
        css_tile = self.tile_size / scale if scale else self.tile_size
        return settlement_badge_radius(css_tile, css_touch) * scale

    def _zoom_limits(self):
        scale = self._ui_scale()
        if self.zoom == "region":
            return REGION_ZOOM_MIN * scale, REGION_ZOOM_MAX * scale
        return WORLD_ZOOM_MIN * scale, WORLD_ZOOM_MAX * scale

    def _fit_map(self):
        map_rect = self.layout["map"]
        map_w, map_h = self._map_size()
        low, high = self._zoom_limits()
        fitted = fit_tile_size(map_rect[2], map_rect[3], map_w, map_h, low, high)
        # Start close enough that the world map is readable. The player can zoom out.
        if self.zoom == "world":
            self.tile_size = clamp(max(fitted, 8.0 * self._ui_scale()), low, high)
        else:
            self.tile_size = fitted
        self.cam_x, self.cam_y = pan_camera(
            0, 0, 0, 0, map_rect[2], map_rect[3], map_w, map_h, self.tile_size
        )

    def _centre_on_tile(self, tile_x, tile_y):
        map_rect = self.layout["map"]
        map_w, map_h = self._map_size()
        self.cam_x = (tile_x + 0.5) * self.tile_size - map_rect[2] / 2
        self.cam_y = (tile_y + 0.5) * self.tile_size - map_rect[3] / 2
        self.cam_x, self.cam_y = pan_camera(
            self.cam_x, self.cam_y, 0, 0, map_rect[2], map_rect[3], map_w, map_h, self.tile_size
        )

    def _drop_world(self):
        """Release the previous world so repeated New world taps do not keep old maps."""
        self.sim = None
        self.world_surface = None
        self.region_surface = None
        self.region_tile_surface = None
        self.scaled_surface = None
        self.scaled_key = None
        self.scaled_origin = (0, 0)
        self.region = None
        self.selected = None
        self.badge_offsets = {}
        self.badge_cache_key = None
        self.badge_cache = None
        self.view_surface = None
        self.panel_surface = None
        self.panel_key = None
        self.bar_surface = None
        self.bar_key = None
        self.frame_key = None
        self.dirty = True
        _GLYPH_CACHE.clear()
        _BADGE_CACHE.clear()

    async def _install_browser_wheel(self, name):
        """Install one pygbag wheel. A missing optional wheel is not fatal."""
        if sys.platform != "emscripten":
            return
        import importlib

        import aio.pep0723 as pep0723
        try:
            await pep0723.pip_install(name)
        except Exception as exc:
            print(f"{name} pip_install:", type(exc).__name__, exc)
        importlib.invalidate_caches()
        env = "/data/data/org.python/assets/build/env"
        if env not in sys.path:
            sys.path.insert(0, env)

    async def _ensure_world_tools(self):
        """Import numpy and the simulation. Safe to call more than once."""
        global Simulation, generate_region, region_of_world_tile
        global TIER_BY_ID, panel_lines, region_settlement_tiles
        global settlement_for_world_tile, world_settlement_tiles, wrap_text

        if self._tools_ready:
            return
        if self._tools_lock is None:
            self._tools_lock = asyncio.Lock()
        async with self._tools_lock:
            if self._tools_ready:
                return
            await self._install_browser_wheel("numpy")
            try:
                import numpy  # noqa: F401
            except Exception as exc:
                print("numpy import failed:", type(exc).__name__, exc)
                self._tools_error = exc
                raise

            from charter_and_cinders import web_info
            from charter_and_cinders.region import generate_region, region_of_world_tile
            from charter_and_cinders.settlements import TIER_BY_ID
            from charter_and_cinders.simulation import Simulation
            panel_lines = web_info.panel_lines
            wrap_text = web_info.wrap_text
            region_settlement_tiles = web_info.region_settlement_tiles
            settlement_for_world_tile = web_info.settlement_for_world_tile
            world_settlement_tiles = web_info.world_settlement_tiles
            self._tools_ready = True
            self._tools_error = None
            # Tiles need Pillow. If the browser cannot import it, the colour
            # map still plays.
            tiles_ready()

    async def _preload_world_tools(self):
        """Fetch numpy while the title is on screen, without covering it."""
        try:
            await self._ensure_world_tools()
        except Exception as exc:
            print("preload world tools:", type(exc).__name__, exc)

    async def _load_world_tools(self):
        """Import numpy and the simulation only when a world is about to be built."""
        self.loading_text = "Loading world tools..."
        self.loading_step = "Loading world tools"
        self.draw()
        pygame.display.flip()
        await asyncio.sleep(0)
        await self._ensure_world_tools()

    async def open_minigames(self):
        """Run the minigame launcher on this window, then return to the title.

        The games use pygame only, so they can start before numpy has loaded.
        """
        from charter_and_cinders.minigames.launcher import run_launcher

        self.phase = "minigames"
        self.frame_key = None
        await run_launcher(screen=self.screen, embedded=True)
        self.phase = "title"
        self.frame_key = None
        self._refresh_metrics()

    async def start_world(self, seed):
        """Generate a world, showing a loading message while it works."""
        try:
            await self._start_world(seed)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            self.busy = False
            self.phase = "loading"
            step = getattr(self, "loading_step", "Starting the world")
            detail = f"{type(exc).__name__}: {exc}"
            self.loading_text = "Could not start"
            if "numpy" in detail or isinstance(exc, ModuleNotFoundError):
                self.loading_text = "Couldn't download part of the game."
                self.loading_detail = detail
            else:
                self.loading_detail = f"{step}: {detail}"
            print("start failed:", step, detail)
            self._show_start_error(step, detail)
        else:
            self._set_world_starting(False)

    async def _start_world(self, seed):
        self.busy = True
        self.start_failed = False
        self.confirm_new_world = False
        self.phase = "loading"
        self._set_world_starting(True)
        self._drop_world()
        self.loading_text = "Generating world..."
        self.loading_step = "Generating world"
        self.draw()
        pygame.display.flip()
        await asyncio.sleep(0)
        await self._load_world_tools()

        # Reuse the existing simulation. It builds the world, settlements and people.
        self.loading_text = "Generating world..."
        self.loading_step = "Generating world"
        self.draw()
        pygame.display.flip()
        await asyncio.sleep(0)
        self.sim = Simulation(int(seed))
        await asyncio.sleep(0)
        self.seed = self.sim.seed
        self.world_surface = _terrain_surface(self.sim.world.terrain, self.sim.world.river)
        self.zoom = "world"
        self.region = None
        self.region_surface = None
        self.region_tile_surface = None
        self.tile_x = self.sim.world.width // 2
        self.tile_y = self.sim.world.height // 2
        self.selected = None
        self.panel_scroll = 0
        self.message = ""
        self.phase = "play"
        self.busy = False
        self._refresh_metrics()
        self._fit_map()
        self._centre_on_tile(self.tile_x, self.tile_y)

    def new_world(self):
        """Pick a new random seed. The caller awaits start_world."""
        import random
        return random.randrange(1_000_000)

    def advance(self, months):
        self.sim.run(months)
        word = "month" if months == 1 else "months"
        self.message = f"{months} {word} passed: {self.sim.date_text}"
        # Settlement tiers may have changed, so the selection is looked up again.
        self.selected = settlement_for_world_tile(
            self.sim.settlements, self.tile_x, self.tile_y, self.zoom, self.region,
            self.tile_x, self.tile_y,
        )

    def enter_region(self):
        if self.sim is None:
            return
        if self.zoom == "world":
            world_x, world_y = self.tile_x, self.tile_y
        else:
            world_x = self.region.region_x * 10 + self.tile_x // 10
            world_y = self.region.region_y * 10 + self.tile_y // 10
        region_x, region_y = region_of_world_tile(world_x, world_y)
        self.region = generate_region(self.sim.world, region_x, region_y)
        self.region_surface = _terrain_surface(self.region.terrain, self.region.river)
        self.region_tile_surface = _tile_region_surface(self.region, self.sim.settlements, self.sim.world.seed)
        self.zoom = "region"
        self.tile_x = (world_x % 10) * 10 + 5
        self.tile_y = (world_y % 10) * 10 + 5
        self.selected = settlement_for_world_tile(
            self.sim.settlements, self.tile_x, self.tile_y, self.zoom, self.region,
            self.tile_x, self.tile_y,
        )
        self.message = f"Region ({region_x}, {region_y})"
        self._rebuild_buttons()
        self._fit_map()
        self._centre_on_tile(self.tile_x, self.tile_y)

    def toggle_tiles(self):
        """Switch region tiles and the old colour map. The choice is saved."""
        self.use_tiles = not self.use_tiles
        set_tiles_chosen(self.use_tiles)
        self.scaled_key = None
        if self.use_tiles and not tiles_ready():
            self.message = "The tile sheet is missing, so the map stays in text."
        elif self.use_tiles:
            self.message = "Pixel tiles on."
        else:
            self.message = "Text map on."

    def leave_region(self):
        if self.zoom != "region" or self.region is None:
            return
        self.tile_x = self.region.region_x * 10 + self.tile_x // 10
        self.tile_y = self.region.region_y * 10 + self.tile_y // 10
        self.zoom = "world"
        self.selected = settlement_for_world_tile(
            self.sim.settlements, self.tile_x, self.tile_y, self.zoom
        )
        self.message = "World view"
        self._rebuild_buttons()
        self._fit_map()
        self._centre_on_tile(self.tile_x, self.tile_y)

    def change_zoom(self, factor, anchor=None):
        map_rect = self.layout["map"]
        if anchor is None:
            anchor = (map_rect[2] / 2, map_rect[3] / 2)
        low, high = self._zoom_limits()
        map_w, map_h = self._map_size()
        self.cam_x, self.cam_y, self.tile_size = zoom_at(
            self.cam_x,
            self.cam_y,
            self.tile_size,
            self.tile_size * factor,
            anchor[0],
            anchor[1],
            map_rect[2],
            map_rect[3],
            map_w,
            map_h,
            low,
            high,
        )

    # -- selection ----------------------------------------------------------

    def _map_point(self, x, y):
        """Convert a window point into map-view pixels, or None if outside the map."""
        mx, my, mw, mh = self.layout["map"]
        if mx <= x < mx + mw and my <= y < my + mh:
            return x - mx, y - my
        return None

    def select_at(self, x, y):
        """Select the tile or settlement under a tap."""
        point = self._map_point(x, y)
        if point is None or self.sim is None:
            return
        map_w, map_h = self._map_size()
        if self.zoom == "world":
            positions = world_settlement_tiles(self.sim.settlements)
        else:
            positions = region_settlement_tiles(self.sim.settlements, self.region)

        hit = max(self._badge_radius(), self.touch_px / 2.0)
        clusters, _radius = self._badge_centres()
        nearby = []
        for cluster, cx, cy in clusters:
            dist = ((point[0] - cx) ** 2 + (point[1] - cy) ** 2) ** 0.5
            if dist <= hit:
                nearby.append((dist, cluster))
        nearby.sort(key=lambda item: item[0])
        if nearby:
            cluster = nearby[0][1]
            if len(cluster["keys"]) > 1:
                self._open_cluster(cluster)
                return
            # A tap that lands on more than one badge opens a chooser.
            if len(nearby) > 1 and nearby[1][0] <= hit:
                choices = []
                for _dist, other in nearby:
                    choices.extend(other["keys"])
                self.chooser = choices
                return
            snapped = self._settlement_by_id.get(cluster["keys"][0])
            if snapped is not None:
                tile = positions[snapped.id]
                self.tile_x, self.tile_y = tile
                self.selected = snapped
                self.panel_scroll = 0.0
                self.message = snapped.name
                return

        tile = screen_to_tile(point[0], point[1], self.cam_x, self.cam_y, self.tile_size, map_w, map_h)
        if tile is None:
            return
        self.tile_x, self.tile_y = tile
        previous = None if self.selected is None else self.selected.id
        self.selected = settlement_for_world_tile(
            self.sim.settlements, self.tile_x, self.tile_y, self.zoom, self.region,
            self.tile_x, self.tile_y,
        )
        if (None if self.selected is None else self.selected.id) != previous:
            self.panel_scroll = 0.0
        self.message = ""

    # -- drawing ------------------------------------------------------------

    def _frame_key(self):
        """Values that change the picture. A matching key skips the redraw."""
        muted = bool(self.audio and self.audio.muted)
        selected = None if self.selected is None else self.selected.id
        date = None if self.sim is None else self.sim.date_text
        size = None if self.screen is None else self.screen.get_size()
        return (
            self.phase, self.loading_text, self.zoom, round(self.tile_size, 3),
            int(self.cam_x), int(self.cam_y), self.tile_x, self.tile_y,
            selected, self.message, round(self.panel_scroll, 1), muted, date, size,
            self.confirm_new_world, self.legend_open, self.groups_expanded,
            None if self.chooser is None else tuple(self.chooser),
            None if getattr(self, "dialogue_state", None) is None else True,
        )

    def _draw_dialogue(self):
        """Draw a full dialogue scene when the slice has opened one."""
        from charter_and_cinders.slice.dialogue_web import draw_phone_dialogue

        draw_phone_dialogue(
            self.screen,
            self.dialogue_state,
            insets=self._safe_insets(),
            font_loader=self._font_px,
        )

    def draw(self):
        if self.phase == "title":
            self._draw_title()
        elif self.phase == "loading":
            self._draw_loading()
        elif getattr(self, "dialogue_state", None):
            self._draw_dialogue()
        else:
            self._draw_play()

    def _draw_title_art(self):
        """Draw the title picture, or a plain fallback if the file is missing."""
        width, height = self.screen.get_size()
        self.screen.fill(INK)
        if self.title_image is None:
            # A simple banner so the title screen still looks finished without art.
            pygame.draw.rect(self.screen, (48, 28, 22), (0, int(height * 0.28), width, int(height * 0.44)))
            return False
        src_w, src_h = self.title_image.get_size()
        x, y, draw_w, draw_h = title_image_placement(src_w, src_h, width, height)
        scaled = pygame.transform.smoothscale(self.title_image, (max(1, int(draw_w)), max(1, int(draw_h))))
        self.screen.blit(scaled, (int(x), int(y)))
        return True

    def _draw_title_buttons(self):
        width, height = self.screen.get_size()
        # Dim the painted menu and the bottom band so the real buttons read clearly.
        cover = painted_menu_cover(width, height)
        shade = pygame.Surface((cover[2], cover[3]), pygame.SRCALPHA)
        shade.fill((8, 6, 6, 150))
        self.screen.blit(shade, (cover[0], cover[1]))
        font = _font(max(18, int(self.touch_px * 0.38)))
        self.title_button_list = title_buttons(
            width, height, self.touch_px, self._safe_insets(),
            measure=lambda value: font.size(value)[0],
        )
        # Landscape still dims a band behind the buttons. Portrait leaves the
        # fitted picture clear, apart from the painted menu cover above.
        if width > height:
            tops = [button["rect"][1] for button in self.title_button_list]
            stacked = max(tops) - min(tops) > 1 if tops else False
            band_h = int(max(self.touch_px * (4.2 if stacked else 2.6), height * 0.22))
            band = pygame.Surface((width, band_h), pygame.SRCALPHA)
            band.fill((8, 6, 6, 170))
            self.screen.blit(band, (0, height - band_h))
        for button in self.title_button_list:
            x, y, w, h = button["rect"]
            pygame.draw.rect(self.screen, BUTTON, (x, y, w, h), border_radius=10)
            pygame.draw.rect(self.screen, BUTTON_EDGE, (x, y, w, h), 2, border_radius=10)
            label_font = font
            label = label_font.render(button["label"], True, PARCHMENT)
            # Shrink the label until it fits, but keep the tap target large.
            size = max(12, int(self.touch_px * 0.38))
            while label.get_width() > w - int(self._px(12)) and size > 12:
                size -= 1
                label_font = _font(size)
                label = label_font.render(button["label"], True, PARCHMENT)
            self.screen.blit(label, label.get_rect(center=(x + w // 2, y + h // 2)))
        if sys.platform == "emscripten":
            try:
                import platform
                platform.window.ccTitleButtons = [
                    {"label": button["label"], "rect": list(button["rect"])}
                    for button in self.title_button_list
                ]
                platform.window.ccSafe = list(self._safe_insets())
            except Exception:
                pass

    def _draw_title(self):
        width, height = self.screen.get_size()
        has_art = self._draw_title_art()
        if not has_art:
            title_font = _font(max(28, min(width, height) // 12))
            title = title_font.render("Charter & Cinders", True, GOLD)
            self.screen.blit(title, title.get_rect(center=(width // 2, height // 2 - 24)))
        self._draw_title_buttons()

    def _draw_loading(self):
        width, height = self.screen.get_size()
        self._draw_title_art()
        shade = pygame.Surface((width, height), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 140))
        self.screen.blit(shade, (0, 0))
        font = _font(max(22, min(width, height) // 18))
        text = font.render(self.loading_text, True, PARCHMENT)
        self.screen.blit(text, text.get_rect(center=(width // 2, height // 2)))
        detail = getattr(self, "loading_detail", "")
        if detail:
            small = _font(max(14, min(18, width // 22)))
            # Keep the real step and error on screen, wrapped to the phone width.
            words = detail.split()
            lines = []
            current = ""
            for word in words:
                trial = word if not current else current + " " + word
                if small.size(trial)[0] <= width - 32:
                    current = trial
                else:
                    if current:
                        lines.append(current)
                    current = word
            if current:
                lines.append(current)
            y = height // 2 + 28
            for line in lines[:4]:
                drawn = small.render(line, True, GOLD)
                self.screen.blit(drawn, drawn.get_rect(center=(width // 2, y)))
                y += small.get_height() + 2
        self.retry_rect = None
        if self.start_failed:
            button_w = int(max(self.touch_px, self._px(140)))
            button_h = int(max(self.touch_px, self._px(48)))
            rect = pygame.Rect(0, 0, button_w, button_h)
            rect.center = (width // 2, min(height - button_h, y + button_h))
            self.retry_rect = rect
            pygame.draw.rect(self.screen, BUTTON, rect, border_radius=10)
            pygame.draw.rect(self.screen, BUTTON_EDGE, rect, 2, border_radius=10)
            label = font.render("Retry", True, PARCHMENT)
            self.screen.blit(label, label.get_rect(center=rect.center))

    def _draw_play(self):
        self.screen.fill(INK)
        self._draw_map()
        self._draw_panel()
        self._draw_bar()
        if self.legend_open:
            self._draw_legend()
        if self.chooser:
            self._draw_chooser()

    def _draw_map(self):
        mx, my, mw, mh = self.layout["map"]
        if self.view_surface is None or self.view_surface.get_size() != (mw, mh):
            self.view_surface = pygame.Surface((mw, mh))
        view = self.view_surface
        view.fill((12, 28, 48))
        tiles_on = (
            self.zoom == "region"
            and self.use_tiles
            and tiles_ready()
            and self.region_tile_surface is not None
        )
        source = self.region_tile_surface if tiles_on else (
            self.region_surface if self.zoom == "region" else self.world_surface
        )
        source_tile_px = TILE_SIZE if tiles_on else 1
        if source is not None:
            map_w, map_h = self._map_size()
            pixel_w = max(1, int(map_w * self.tile_size))
            pixel_h = max(1, int(map_h * self.tile_size))
            # Scale only the tiles on screen. A full max-zoom map is thousands of
            # pixels across and does not fit in a phone browser's memory.
            scale_x = pixel_w / max(1, map_w)
            scale_y = pixel_h / max(1, map_h)
            src_left = max(0, int(self.cam_x / scale_x) - 1)
            src_top = max(0, int(self.cam_y / scale_y) - 1)
            src_right = min(map_w, int((self.cam_x + mw) / scale_x) + 2)
            src_bottom = min(map_h, int((self.cam_y + mh) / scale_y) + 2)
            if src_right > src_left and src_bottom > src_top:
                cache_key = (
                    self.zoom, round(self.tile_size, 3), src_left, src_top,
                    src_right, src_bottom, id(source), tiles_on,
                )
                if self.scaled_key != cache_key or self.scaled_surface is None:
                    piece = source.subsurface((
                        src_left * source_tile_px,
                        src_top * source_tile_px,
                        (src_right - src_left) * source_tile_px,
                        (src_bottom - src_top) * source_tile_px,
                    ))
                    dest_w = max(1, int(round((src_right - src_left) * scale_x)))
                    dest_h = max(1, int(round((src_bottom - src_top) * scale_y)))
                    # Nearest neighbour keeps the 20 px art sharp.
                    self.scaled_surface = pygame.transform.scale(piece, (dest_w, dest_h))
                    self.scaled_key = cache_key
                    self.scaled_origin = (src_left * scale_x, src_top * scale_y)
                origin_x, origin_y = self.scaled_origin
                view.blit(
                    self.scaled_surface,
                    (int(origin_x - self.cam_x), int(origin_y - self.cam_y)),
                )
        self._draw_settlements(view)
        self._draw_selection(view)
        self.screen.blit(view, (mx, my))

    def _settlement_positions(self):
        if self.zoom == "region":
            return region_settlement_tiles(self.sim.settlements, self.region)
        return world_settlement_tiles(self.sim.settlements)

    def _badge_centres(self):
        """Cluster overlapping badges. The selected settlement stays on its own."""
        selected_id = None if self.selected is None else self.selected.id
        key = (
            self.zoom,
            round(self.tile_size, 2),
            id(self.sim),
            id(self.region),
            selected_id,
            round(self._ui_scale(), 2),
        )
        if self.badge_cache_key == key and self.badge_cache is not None:
            clusters, radius = self.badge_cache
        else:
            positions = self._settlement_positions()
            radius = self._badge_radius()
            points = []
            self._settlement_by_id = {}
            for settlement in self.sim.settlements:
                tile = positions.get(settlement.id)
                if tile is None:
                    continue
                cx, cy = tile_centre(tile[0], tile[1], 0, 0, self.tile_size)
                points.append((settlement.id, cx, cy))
                self._settlement_by_id[settlement.id] = settlement
            clusters = cluster_badges(points, radius + self._px(3), selected_id)
            self.badge_cache_key = key
            self.badge_cache = (clusters, radius)
        shifted = []
        self.badge_offsets = {}
        for cluster in clusters:
            cx = cluster["x"] - self.cam_x
            cy = cluster["y"] - self.cam_y
            shifted.append((cluster, cx, cy))
            if len(cluster["keys"]) == 1:
                self.badge_offsets[cluster["keys"][0]] = (cx, cy)
        return shifted, radius

    def _draw_settlements(self, view):
        clusters, radius = self._badge_centres()
        vw, vh = view.get_size()
        name_font = self._font_px(14)
        for cluster, cx, cy in clusters:
            if cx < -radius or cy < -radius or cx > vw + radius or cy > vh + radius:
                continue
            if len(cluster["keys"]) == 1:
                settlement = self._settlement_by_id[cluster["keys"][0]]
                tiles_on = (
                    self.zoom == "region" and self.use_tiles and tiles_ready()
                    and has_tile(building_tile_name(settlement))
                )
                if not tiles_on:
                    sprite = _badge_sprite(TIER_BY_ID[settlement.tier], radius)
                    view.blit(sprite, sprite.get_rect(center=(int(cx), int(cy))))
                if self.zoom == "region":
                    label = name_font.render(settlement.name, True, PARCHMENT)
                    plate = pygame.Surface((label.get_width() + 8, label.get_height() + 4))
                    plate.fill((12, 10, 8))
                    plate.blit(label, (4, 2))
                    view.blit(plate, plate.get_rect(midtop=(int(cx), int(cy + radius + 4))))
            else:
                self._draw_count_badge(view, cx, cy, radius, len(cluster["keys"]))

    def _draw_count_badge(self, view, cx, cy, radius, count):
        """A counted badge for settlements that overlap when zoomed out."""
        radius = int(radius)
        pygame.draw.circle(view, (12, 10, 8), (int(cx), int(cy)), radius + 3)
        pygame.draw.circle(view, (30, 25, 20), (int(cx), int(cy)), radius)
        pygame.draw.circle(view, GOLD, (int(cx), int(cy)), radius, 3)
        glyph = _glyph(str(count), GOLD, int(self._px(16)))
        view.blit(glyph, glyph.get_rect(center=(int(cx), int(cy))))

    def _draw_selection(self, view):
        selected_id = None if self.selected is None else self.selected.id
        centre = self.badge_offsets.get(selected_id) if selected_id is not None else None
        if centre is None:
            cx, cy = tile_centre(self.tile_x, self.tile_y, self.cam_x, self.cam_y, self.tile_size)
        else:
            cx, cy = centre
        radius = self._badge_radius()
        # Two rings, each at least 3 CSS px outside the badge plate.
        outer = int(radius + self._px(3) + self._px(3))
        pygame.draw.circle(view, SELECT, (int(cx), int(cy)), outer, 2)
        pygame.draw.circle(view, SELECT, (int(cx), int(cy)), outer + 3, 2)

    def _draw_panel(self):
        px, py, pw, ph = self.layout["panel"]
        key = (
            pw, ph, self.zoom, self.tile_x, self.tile_y, round(self.panel_scroll, 1),
            self.message, None if self.selected is None else self.selected.id,
            None if self.sim is None else self.sim.date_text,
            None if self.sim is None else int(self.sim.months_passed),
            self.groups_expanded,
        )
        if self.panel_key != key or self.panel_surface is None:
            panel = pygame.Surface((pw, ph))
            panel.fill(PANEL)
            font = self._font_px(16)
            pad = int(self._px(10))
            text_w = max(40, pw - pad * 2 - int(self._px(8)))
            lines = panel_lines(
                self.sim, self.zoom, self.tile_x, self.tile_y, self.region, self.selected,
                groups_expanded=self.groups_expanded,
            )
            wrapped = []
            for line in lines:
                wrapped.extend(wrap_text(line, text_w, lambda value: font.size(value)[0]))
            line_h = font.get_height() + 2
            # Leave room for the Legend and sound buttons, and for the scroll hint.
            header_h = int(self.touch_px) + int(self._px(8))
            banner_h = int(self._px(28)) if self.message else 0
            footer_h = int(self._px(24))
            view_top = header_h + banner_h
            view_h = max(line_h, ph - view_top - footer_h)
            content_h = len(wrapped) * line_h
            self.panel_content_h = content_h
            self.panel_view_h = view_h
            self.panel_scroll = panel_scroll_by(self.panel_scroll, 0, content_h, view_h)
            if self.message:
                banner = pygame.Rect(0, header_h, pw, banner_h)
                pygame.draw.rect(panel, (72, 36, 24), banner)
                note = font.render(wrap_text(self.message, text_w, lambda value: font.size(value)[0])[0], True, GOLD)
                panel.blit(note, (pad, header_h + 4))
            clip = pygame.Rect(0, view_top, pw, view_h)
            panel.set_clip(clip)
            y = view_top - int(self.panel_scroll)
            self.groups_hit = None
            for line in wrapped:
                colour = GOLD if line.startswith("Top groups:") or line == "Charter & Cinders" else PARCHMENT
                text = font.render(line, True, colour)
                panel.blit(text, (pad, y))
                if line.startswith("Top groups:"):
                    self.groups_hit = (px + pad, py + y, text.get_width(), line_h)
                y += line_h
            panel.set_clip(None)
            if content_h > view_h:
                track_h = view_h
                thumb_h = max(16, int(track_h * view_h / content_h))
                travel = max(1, track_h - thumb_h)
                thumb_y = view_top + int(travel * (self.panel_scroll / max(1, content_h - view_h)))
                # Parchment on the dark panel is well above 3:1 contrast.
                bar_w = max(4, int(self._px(4)))
                pygame.draw.rect(panel, PARCHMENT, (pw - bar_w, thumb_y, bar_w, thumb_h))
                hint = self._font_px(14).render("Drag to scroll", True, GOLD)
                panel.blit(hint, (pad, ph - footer_h + 4))
            self.panel_surface = panel
            self.panel_key = key
        self.screen.blit(self.panel_surface, (px, py))
        self._draw_panel_button(self.layout["legend"], "Legend")
        if "tiles" in self.layout:
            tile_label = "Tile" if self.use_tiles and tiles_ready() else "Text"
            self._draw_panel_button(self.layout["tiles"], tile_label)
        self._draw_mute()

    def _draw_bar(self):
        bx, by, bw, bh = self.layout["bar"]
        key = (bw, bh, self.zoom, tuple(button["label"] for button in self.buttons), round(self.touch_px, 1))
        if self.bar_key != key or self.bar_surface is None:
            bar = pygame.Surface((bw, bh))
            bar.fill((22, 18, 16))
            font = _font(max(14, int(self.touch_px * 0.32)))
            for button in self.buttons:
                x, y, w, h = button["rect"]
                pygame.draw.rect(bar, BUTTON, (x - bx, y - by, w, h), border_radius=8)
                pygame.draw.rect(bar, BUTTON_EDGE, (x - bx, y - by, w, h), 2, border_radius=8)
                label = font.render(button["label"], True, PARCHMENT)
                # Shrink the label if the button is narrow, but keep the tap area large.
                if label.get_width() > w - 8:
                    label = _font(max(12, int(self.touch_px * 0.24))).render(
                        button["label"], True, PARCHMENT
                    )
                bar.blit(label, label.get_rect(center=(x - bx + w // 2, y - by + h // 2)))
            self.bar_surface = bar
            self.bar_key = key
        self.screen.blit(self.bar_surface, (bx, by))

    def _set_world_starting(self, starting):
        """Tell the page to watch the world-tool download for a stall."""
        if sys.platform != "emscripten":
            return
        try:
            import platform
            platform.window.ccWorldStarting = bool(starting)
        except Exception:
            return

    def _retry_start(self):
        """Reload so a blocked world-tool download can be tried again."""
        if sys.platform == "emscripten":
            try:
                import platform
                platform.window.location.reload()
                return
            except Exception as exc:
                print("retry:", exc)
        self.start_failed = False
        self.phase = "title"

    def _show_start_error(self, step, detail):
        """Put the failing step and error on the boot overlay, with Retry."""
        self.start_failed = True
        self._set_world_starting(False)
        if sys.platform != "emscripten":
            return
        try:
            import platform
            friendly = detail
            technical = ""
            if "numpy" in str(detail) or "ModuleNotFoundError" in str(detail):
                friendly = "Couldn't download part of the game. Check your connection and tap Retry."
                technical = str(detail)
            platform.window.ccFail(friendly, step, technical)
        except Exception as exc:
            print("start error overlay:", exc)

    def _draw_panel_button(self, rect, label):
        x, y, w, h = rect
        pygame.draw.rect(self.screen, BUTTON, (x, y, w, h), border_radius=8)
        pygame.draw.rect(self.screen, BUTTON_EDGE, (x, y, w, h), 2, border_radius=8)
        font = self._font_px(14)
        text = font.render(label, True, PARCHMENT)
        if text.get_width() > w - 6:
            text = self._font_px(12).render(label, True, PARCHMENT)
        self.screen.blit(text, text.get_rect(center=(x + w // 2, y + h // 2)))

    def _draw_legend(self):
        width, height = self.screen.get_size()
        margin = int(self._px(16))
        box = pygame.Rect(margin, margin, min(int(self._px(280)), width - margin * 2), min(int(self._px(260)), height - margin * 2))
        pygame.draw.rect(self.screen, PANEL, box)
        pygame.draw.rect(self.screen, BUTTON_EDGE, box, 2)
        font = self._font_px(16)
        y = box.y + int(self._px(10))
        title = font.render("Legend", True, GOLD)
        self.screen.blit(title, (box.x + int(self._px(10)), y))
        y += int(self._px(26))
        from charter_and_cinders.settlements import TIERS
        badge = int(self._px(16))
        for tier in TIERS:
            sprite = _badge_sprite(tier, badge)
            self.screen.blit(sprite, (box.x + int(self._px(8)), y))
            label = font.render(tier["name"], True, tuple(tier["colour"]))
            self.screen.blit(label, (box.x + int(self._px(48)), y + int(self._px(6))))
            y += int(self._px(40))

    def _chooser_layout(self):
        """Chooser box and row height, in framebuffer pixels."""
        width, height = self.screen.get_size()
        row_h = int(max(self.touch_px, self._px(48)))
        gap = int(self._px(8))
        count = max(1, len(self.chooser or []))
        box_h = min(height // 2, gap + count * row_h + gap)
        margin = int(self._px(16))
        box = pygame.Rect(margin, height // 4, width - margin * 2, box_h)
        return box, row_h, gap

    def _draw_chooser(self):
        box, row_h, gap = self._chooser_layout()
        pygame.draw.rect(self.screen, PANEL, box)
        pygame.draw.rect(self.screen, BUTTON_EDGE, box, 2)
        font = self._font_px(16)
        y = box.y + gap
        for settlement_id in self.chooser:
            settlement = self._settlement_by_id.get(settlement_id)
            if settlement is None:
                continue
            row = pygame.Rect(box.x + gap, y, box.w - gap * 2, row_h - int(self._px(4)))
            pygame.draw.rect(self.screen, BUTTON, row, border_radius=6)
            label = font.render(settlement.name, True, PARCHMENT)
            self.screen.blit(label, label.get_rect(midleft=(row.x + gap, row.centery)))
            y += row_h

    def _open_cluster(self, cluster):
        """Zoom in on a counted badge, or list its settlements at full zoom."""
        _low, high = self._zoom_limits()
        if self.tile_size < high - 0.1:
            self.change_zoom(1.6, (cluster["x"] - self.cam_x, cluster["y"] - self.cam_y))
            self._clamp_view()
            return
        self.chooser = list(cluster["keys"])

    def _clamp_view(self):
        if self.layout is None or self.sim is None:
            return
        map_w, map_h = self._map_size()
        view = self.layout["map"]
        self.cam_x, self.cam_y = clamp_camera(
            self.cam_x, self.cam_y, view[2], view[3], map_w, map_h, self.tile_size
        )

    def _draw_mute(self):
        x, y, w, h = self.layout["mute"]
        pygame.draw.rect(self.screen, BUTTON, (x, y, w, h), border_radius=8)
        pygame.draw.rect(self.screen, BUTTON_EDGE, (x, y, w, h), 2, border_radius=8)
        label = "Off" if self.audio and self.audio.muted else "On"
        font = _font(max(14, int(self.touch_px * 0.28)))
        text = font.render(label, True, PARCHMENT)
        if text.get_width() > w - 8:
            font = _font(12)
            text = font.render(label, True, PARCHMENT)
        self.screen.blit(text, text.get_rect(center=(x + w // 2, y + h // 2)))

    # -- input --------------------------------------------------------------

    def _mute_hit(self, x, y):
        mx, my, mw, mh = self.layout["mute"]
        return mx <= x <= mx + mw and my <= y <= my + mh

    async def _activate_button(self, label):
        if label == "Next month":
            self.advance(1)
        elif label == "+12 months":
            self.advance(12)
        elif label == "Region":
            self.enter_region()
        elif label == "World":
            self.leave_region()
        elif label == "New world":
            if not self.confirm_new_world:
                self.confirm_new_world = True
                self.message = "Tap New world again to confirm"
                return
            await self.start_world(self.new_world())
        elif label == "+":
            self.change_zoom(1.25)
        elif label == "-":
            self.change_zoom(0.8)

    async def handle_tap(self, x, y):
        if self.phase == "loading" and self.start_failed and self.retry_rect is not None:
            if self.retry_rect.collidepoint(x, y):
                self._retry_start()
            return
        if self.busy or self.phase == "loading":
            return
        if self.phase == "title":
            # A tap anywhere starts the game, except New world and Minigames.
            label = hit_button(self.title_button_list, x, y)
            if label == "Minigames":
                await self.open_minigames()
                return
            # Start music without waiting. A slow or missing track must not hold the title.
            asyncio.create_task(self._start_music())
            seed = self.new_world() if label == "New world" else self.seed
            await self.start_world(seed)
            return
        if self.phase != "play":
            return
        if self.chooser:
            self._tap_chooser(x, y)
            return
        if self.legend_open:
            self.legend_open = False
            return
        lx, ly, lw, lh = self.layout["legend"]
        if lx <= x <= lx + lw and ly <= y <= ly + lh:
            self.legend_open = True
            return
        tiles_rect = self.layout.get("tiles")
        if tiles_rect is not None:
            tx, ty, tw, th = tiles_rect
            if tx <= x <= tx + tw and ty <= y <= ty + th:
                self.toggle_tiles()
                return
        if self._mute_hit(x, y):
            self.audio.toggle_mute()
            return
        if self.groups_hit is not None:
            gx, gy, gw, gh = self.groups_hit
            if gx <= x <= gx + gw and gy <= y <= gy + gh:
                self.groups_expanded = not self.groups_expanded
                self.panel_key = None
                return
        label = hit_button(self.buttons, x, y)
        if label:
            await self._activate_button(label)
            return
        self.select_at(x, y)

    def _tap_chooser(self, x, y):
        box, row_h, gap = self._chooser_layout()
        row_y = box.y + gap
        for settlement_id in list(self.chooser):
            row = pygame.Rect(box.x + gap, row_y, box.w - gap * 2, row_h - int(self._px(4)))
            if row.collidepoint(x, y):
                settlement = self._settlement_by_id.get(settlement_id)
                self.chooser = None
                if settlement is None:
                    return
                positions = self._settlement_positions()
                tile = positions.get(settlement.id)
                if tile is not None:
                    self.tile_x, self.tile_y = tile
                self.selected = settlement
                self.panel_scroll = 0.0
                self.message = settlement.name
                return
            row_y += row_h
        self.chooser = None

    def handle_keydown(self, event):
        """Keyboard controls for desktop browsers. Returns a seed if a new world is asked for."""
        if self.phase != "play":
            return None
        key = event.key
        shift = event.mod & pygame.KMOD_SHIFT
        step = 10 if shift else 1
        if key in (pygame.K_LEFT, pygame.K_a):
            self.tile_x = int(clamp(self.tile_x - step, 0, self._map_size()[0] - 1))
        elif key in (pygame.K_RIGHT, pygame.K_d):
            self.tile_x = int(clamp(self.tile_x + step, 0, self._map_size()[0] - 1))
        elif key in (pygame.K_UP, pygame.K_w):
            self.tile_y = int(clamp(self.tile_y - step, 0, self._map_size()[1] - 1))
        elif key in (pygame.K_DOWN, pygame.K_s):
            self.tile_y = int(clamp(self.tile_y + step, 0, self._map_size()[1] - 1))
        elif key in (pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS):
            self.change_zoom(1.25)
        elif key in (pygame.K_MINUS, pygame.K_KP_MINUS):
            self.change_zoom(0.8)
        elif key in (pygame.K_RETURN, pygame.K_z):
            if self.zoom == "world":
                self.enter_region()
        elif key in (pygame.K_ESCAPE, pygame.K_x):
            self.leave_region()
        elif key == pygame.K_t:
            self.advance(12 if shift else 1)
        elif key == pygame.K_k:
            # T still advances the month, so K toggles tiles on the phone map.
            self.toggle_tiles()
        elif key == pygame.K_r:
            return self.new_world()
        elif key == pygame.K_m:
            self.audio.toggle_mute()
        elif key == pygame.K_F3:
            return "minigames"
        if self.sim is not None and self.phase == "play":
            self.selected = settlement_for_world_tile(
                self.sim.settlements, self.tile_x, self.tile_y, self.zoom, self.region,
                self.tile_x, self.tile_y,
            )
            self._centre_on_tile(self.tile_x, self.tile_y)
        return None

    def _pointer_down(self, pid, x, y):
        self.pointers[pid] = (x, y)
        if len(self.pointers) == 1:
            self.drag_start = (x, y)
            self.dragging = False
        elif len(self.pointers) == 2:
            pts = list(self.pointers.values())
            self.pinch_start_distance = pinch_distance(pts[0][0], pts[0][1], pts[1][0], pts[1][1])
            self.pinch_start_tile = self.tile_size
            self.dragging = True

    def _pointer_move(self, pid, x, y):
        if pid not in self.pointers:
            return
        old = self.pointers[pid]
        self.pointers[pid] = (x, y)
        if self.phase != "play":
            return
        px, py, pw, ph = self.layout["panel"]
        if px <= x < px + pw and py <= y < py + ph:
            self.panel_scroll = panel_scroll_by(
                self.panel_scroll, old[1] - y, self.panel_content_h, self.panel_view_h
            )
            self.dragging = True
            return
        if len(self.pointers) >= 2 and self.pinch_start_distance:
            pts = list(self.pointers.values())[:2]
            distance = pinch_distance(pts[0][0], pts[0][1], pts[1][0], pts[1][1])
            low, high = self._zoom_limits()
            new_size = pinch_tile_size(self.pinch_start_tile, self.pinch_start_distance, distance, low, high)
            mid = ((pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2)
            point = self._map_point(mid[0], mid[1]) or (self.layout["map"][2] / 2, self.layout["map"][3] / 2)
            factor = new_size / self.tile_size if self.tile_size else 1
            self.change_zoom(factor, point)
            return
        if self.drag_start is None:
            return
        slop = css_to_framebuffer(TAP_SLOP_CSS_PX, self.screen.get_width(), self._css_size()[0])
        if not self.dragging and not is_tap(self.drag_start[0], self.drag_start[1], x, y, slop):
            self.dragging = True
        if self.dragging and self._map_point(x, y) is not None:
            map_rect = self.layout["map"]
            map_w, map_h = self._map_size()
            self.cam_x, self.cam_y = pan_camera(
                self.cam_x, self.cam_y, x - old[0], y - old[1],
                map_rect[2], map_rect[3], map_w, map_h, self.tile_size,
            )

    async def _pointer_up(self, pid, x, y):
        start = self.drag_start
        was_drag = self.dragging or len(self.pointers) > 1
        self.pointers.pop(pid, None)
        if len(self.pointers) < 2:
            self.pinch_start_distance = None
        if self.pointers:
            return
        self.drag_start = None
        self.dragging = False
        if was_drag or start is None:
            return
        slop = css_to_framebuffer(TAP_SLOP_CSS_PX, self.screen.get_width(), self._css_size()[0])
        if is_tap(start[0], start[1], x, y, slop):
            await self.handle_tap(x, y)

    def _ignore_mouse_after_touch(self):
        """Skip mouse events that the browser also sends for the same finger tap."""
        if not self.last_touch_ms:
            return False
        return True

    async def _drain_browser_touches(self):
        """Read touch events recorded by the web page.

        The browser pygame build does not deliver finger events reliably, so
        the page stores each touch and this method turns them into the same
        pointer actions as the mouse.
        """
        if sys.platform != "emscripten":
            return
        try:
            import json
            import platform
            queue = platform.window.ccTouchQueue
            if queue is None:
                return
            # JSON avoids browser proxy objects that do not behave like Python lists.
            raw = platform.window.JSON.stringify(queue)
            items = json.loads(str(raw))
            queue.length = 0
        except Exception as exc:
            if not getattr(self, "_touch_error_shown", False):
                print("touch queue:", exc)
                self._touch_error_shown = True
            return
        pending = [(str(item["kind"]), int(item["id"]), float(item["x"]), float(item["y"])) for item in items]
        if pending:
            # pygbag has no pygame.time, so any touch simply marks the mouse as stale.
            self.last_touch_ms = 1
        for kind, finger_id, x, y in pending:
            pid = f"touch-{finger_id}"
            if kind == "down":
                self._pointer_down(pid, x, y)
            elif kind == "move":
                self._pointer_move(pid, x, y)
            elif kind == "up" and pid in self.pointers:
                await self._pointer_up(pid, x, y)

    async def run(self):
        self.open_window()
        # Title is already on screen. Load numpy in the background so Tap to
        # start does not sit on a grey canvas while the wheel compiles.
        asyncio.create_task(self._preload_world_tools())
        running = True
        while running:
          try:
            await self._drain_browser_touches()
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.VIDEORESIZE:
                    self.screen = pygame.display.set_mode((event.w, event.h), pygame.RESIZABLE)
                    self._refresh_metrics()
                    if self.phase == "play":
                        self._centre_on_tile(self.tile_x, self.tile_y)
                elif event.type == pygame.KEYDOWN:
                    if self.phase == "title":
                        if event.key == pygame.K_F3:
                            await self.open_minigames()
                            continue
                        if self.audio:
                            self.audio.play()
                        seed = self.new_world() if event.key == pygame.K_r else self.seed
                        await self.start_world(seed)
                    else:
                        new_seed = self.handle_keydown(event)
                        if new_seed == "minigames":
                            await self.open_minigames()
                        elif new_seed is not None:
                            await self.start_world(new_seed)
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if not self._ignore_mouse_after_touch():
                        self._pointer_down("mouse", event.pos[0], event.pos[1])
                elif event.type == pygame.MOUSEMOTION and event.buttons[0]:
                    if not self._ignore_mouse_after_touch():
                        self._pointer_move("mouse", event.pos[0], event.pos[1])
                elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                    if not self._ignore_mouse_after_touch():
                        await self._pointer_up("mouse", event.pos[0], event.pos[1])
                elif event.type == pygame.MOUSEWHEEL and self.phase == "play":
                    mouse = pygame.mouse.get_pos()
                    point = self._map_point(mouse[0], mouse[1])
                    self.change_zoom(1.15 if event.y > 0 else 0.87, point)
                elif event.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
                    # The browser page already queues real touches. pygame also
                    # reports the same finger, and handling both would tap twice.
                    if sys.platform == "emscripten":
                        continue
                    finger_x = event.x * self.screen.get_width()
                    finger_y = event.y * self.screen.get_height()
                    if event.type == pygame.FINGERDOWN:
                        self._pointer_down(event.finger_id, finger_x, finger_y)
                    elif event.type == pygame.FINGERMOTION:
                        self._pointer_move(event.finger_id, finger_x, finger_y)
                    else:
                        await self._pointer_up(event.finger_id, finger_x, finger_y)

            # Keep the layout in step if the browser canvas changes size.
            self._fit_browser_canvas()
            insets = self._safe_insets()
            if self.screen.get_size() != self.window_size or insets != getattr(self, "safe_insets", None):
                self.safe_insets = insets
                self._refresh_metrics()
                if self.phase == "play":
                    self._centre_on_tile(self.tile_x, self.tile_y)

            # Redraw only when the picture would change. Cached map, badges,
            # panel and buttons make a changed frame cheap enough for 60 fps.
            frame_key = self._frame_key()
            if frame_key != self.frame_key:
                started = asyncio.get_event_loop().time()
                self.draw()
                if sys.platform == "emscripten":
                    try:
                        import platform
                        platform.window.ccDrawMs = (asyncio.get_event_loop().time() - started) * 1000
                    except Exception:
                        pass
                self.frame_key = frame_key
                if sys.platform == "emscripten":
                    try:
                        import platform
                        platform.window.ccDraws = int(getattr(platform.window, "ccDraws", 0) or 0) + 1
                    except Exception:
                        pass
            # pygbag clears the canvas unless the frame is presented again.
            pygame.display.flip()
            if sys.platform == "emscripten":
                try:
                    import platform
                    platform.window.ccFrames = int(getattr(platform.window, "ccFrames", 0) or 0) + 1
                except Exception:
                    pass
            # pygbag's pygame has no pygame.time module, so pace the loop here.
            # sleep(0) yields to the browser and can reach 60 fps.
            await asyncio.sleep(0)
          except Exception as exc:
            print("frame:", exc)
            await asyncio.sleep(0)

        pygame.quit()


    async def _start_music(self):
        """Fetch and play the title theme after the tap. Failures stay silent."""
        try:
            if self.audio is None:
                return
            if self.audio.path is None and sys.platform == "emscripten":
                await self._fetch_title_theme()
            self.audio.play()
        except Exception as exc:
            print("title music:", exc)

    async def _fetch_title_theme(self):
        """Wait for the page to download the theme. Do not await fetch() here."""
        try:
            import platform
            from pathlib import Path
            platform.window.ccStartThemeFetch()
            deadline = asyncio.get_event_loop().time() + 15
            while asyncio.get_event_loop().time() < deadline:
                state = str(platform.window.ccThemeState)
                if state == "ready":
                    break
                if state == "missing":
                    return
                await asyncio.sleep(0)
            else:
                return
            raw = platform.window.ccThemeBytes
            data = bytes(bytearray(raw))
            folder = Path("/tmp/charter-audio")
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / "title.ogg"
            target.write_bytes(data)
            self.audio.path = target
            from charter_and_cinders import audio
            audio.add_audio_dir(folder)
        except Exception as exc:
            print("title theme fetch:", exc)


async def run_web(seed=42, extra_roots=None):
    """Start the pygame viewer. Used by the web entry point and desktop pygame."""
    game = WebGame(seed=seed, extra_roots=extra_roots)
    await game.run()
