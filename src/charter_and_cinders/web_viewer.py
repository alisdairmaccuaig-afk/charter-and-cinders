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

from charter_and_cinders.web_assets import find_title_audio, find_title_image
from charter_and_cinders.web_camera import (
    TAP_SLOP_CSS_PX,
    clamp,
    css_to_framebuffer,
    fit_tile_size,
    is_tap,
    pan_camera,
    pinch_distance,
    pinch_tile_size,
    screen_to_tile,
    settlement_badge_radius,
    settlement_hit_radius,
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
    glyph = _glyph(tier["symbol"], colour, max(14, radius))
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
        self.panel_scroll = 0
        self.confirm_new_world = False
        self.scaled_key = None
        self.scaled_surface = None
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
            # Stop pygbag resizing the canvas back to its default shape.
            platform.window.python.config.user_canvas_managed = 1
            canvas = platform.window.canvas
            canvas.width = width
            canvas.height = height
            canvas.style.width = f"{width}px"
            canvas.style.height = f"{height}px"
            canvas.style.left = "0px"
            canvas.style.top = "0px"
            canvas.style.margin = "0"
            if self.screen is None or self.screen.get_size() != (width, height):
                self.screen = pygame.display.set_mode((width, height), pygame.RESIZABLE)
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

    def _refresh_metrics(self):
        width, height = self.screen.get_size()
        css_w, css_h = self._css_size()
        self.css_scale_x = width / css_w if css_w else 1.0
        self.css_scale_y = height / css_h if css_h else 1.0
        self.touch_px = touch_target_px(width, css_w)
        self.layout = choose_layout(width, height, self.touch_px)
        self.window_size = (width, height)
        self._rebuild_buttons()

    def _rebuild_buttons(self):
        if self.phase != "play" or self.layout is None:
            self.buttons = []
            return
        self.buttons = play_buttons(self.layout, self.zoom, self.touch_px)

    # -- world --------------------------------------------------------------

    def _map_size(self):
        if self.zoom == "region" and self.region is not None:
            return self.region.terrain.shape[1], self.region.terrain.shape[0]
        return self.sim.world.width, self.sim.world.height

    def _zoom_limits(self):
        if self.zoom == "region":
            return REGION_ZOOM_MIN, REGION_ZOOM_MAX
        return WORLD_ZOOM_MIN, WORLD_ZOOM_MAX

    def _fit_map(self):
        map_rect = self.layout["map"]
        map_w, map_h = self._map_size()
        low, high = self._zoom_limits()
        fitted = fit_tile_size(map_rect[2], map_rect[3], map_w, map_h, low, high)
        # Start close enough that the world map is readable. The player can zoom out.
        if self.zoom == "world":
            self.tile_size = clamp(max(fitted, 8.0), low, high)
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
        self.scaled_surface = None
        self.scaled_key = None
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

    async def _load_world_tools(self):
        """Import numpy and the simulation only when a world is about to be built."""
        global Simulation, generate_region, region_of_world_tile
        global TIER_BY_ID, panel_lines, region_settlement_tiles
        global settlement_for_world_tile, world_settlement_tiles

        self.loading_text = "Loading world tools..."
        self.loading_step = "Loading world tools"
        self.draw()
        pygame.display.flip()
        await asyncio.sleep(0)
        if sys.platform == "emscripten":
            # Numpy is not a boot dependency, so install its wheel only now.
            import importlib

            import aio.pep0723 as pep0723
            try:
                await pep0723.pip_install("numpy")
            except Exception as exc:
                print("numpy pip_install:", type(exc).__name__, exc)
            importlib.invalidate_caches()
            env = "/data/data/org.python/assets/build/env"
            if env not in sys.path:
                sys.path.insert(0, env)
        try:
            import numpy  # noqa: F401
        except Exception as exc:
            print("numpy import failed:", type(exc).__name__, exc)
            raise

        from charter_and_cinders import web_info
        from charter_and_cinders.region import generate_region, region_of_world_tile
        from charter_and_cinders.settlements import TIER_BY_ID
        from charter_and_cinders.simulation import Simulation
        panel_lines = web_info.panel_lines
        region_settlement_tiles = web_info.region_settlement_tiles
        settlement_for_world_tile = web_info.settlement_for_world_tile
        world_settlement_tiles = web_info.world_settlement_tiles

    async def start_world(self, seed):
        """Generate a world, showing a loading message while it works."""
        self.busy = True
        self.confirm_new_world = False
        self.phase = "loading"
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
        self.tile_x = self.sim.world.width // 2
        self.tile_y = self.sim.world.height // 2
        self.selected = None
        self.panel_scroll = 0
        self.message = f"Seed {self.seed}"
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
            settlements = self.sim.settlements
        else:
            positions = region_settlement_tiles(self.sim.settlements, self.region)
            settlements = [s for s in self.sim.settlements if s.id in positions]

        hit = settlement_hit_radius(self.tile_size, self.touch_px)
        # Use the drawn badge centres, which may be nudged apart when crowded.
        if not self.badge_offsets:
            self._badge_centres()
        snapped = None
        best = hit
        for settlement in settlements:
            centre = self.badge_offsets.get(settlement.id)
            if centre is None:
                continue
            dist = ((point[0] - centre[0]) ** 2 + (point[1] - centre[1]) ** 2) ** 0.5
            if dist <= hit and (snapped is None or dist < best):
                snapped = settlement
                best = dist
        if snapped is not None:
            tile = positions[snapped.id]
            self.tile_x, self.tile_y = tile
            self.selected = snapped
            self.message = snapped.name
            return

        tile = screen_to_tile(point[0], point[1], self.cam_x, self.cam_y, self.tile_size, map_w, map_h)
        if tile is None:
            return
        self.tile_x, self.tile_y = tile
        self.selected = settlement_for_world_tile(
            self.sim.settlements, self.tile_x, self.tile_y, self.zoom, self.region,
            self.tile_x, self.tile_y,
        )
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
            selected, self.message, self.panel_scroll, muted, date, size,
            self.confirm_new_world,
        )

    def draw(self):
        if self.phase == "title":
            self._draw_title()
        elif self.phase == "loading":
            self._draw_loading()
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
        band_h = int(max(self.touch_px * 2.6, height * 0.22))
        band = pygame.Surface((width, band_h), pygame.SRCALPHA)
        band.fill((8, 6, 6, 170))
        self.screen.blit(band, (0, height - band_h))

        self.title_button_list = title_buttons(width, height, self.touch_px)
        font = _font(max(18, int(self.touch_px * 0.38)))
        for button in self.title_button_list:
            x, y, w, h = button["rect"]
            pygame.draw.rect(self.screen, BUTTON, (x, y, w, h), border_radius=10)
            pygame.draw.rect(self.screen, BUTTON_EDGE, (x, y, w, h), 2, border_radius=10)
            label = font.render(button["label"], True, PARCHMENT)
            self.screen.blit(label, label.get_rect(center=(x + w // 2, y + h // 2)))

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

    def _draw_play(self):
        self.screen.fill(INK)
        self._draw_map()
        self._draw_panel()
        self._draw_bar()
        self._draw_mute()

    def _draw_map(self):
        mx, my, mw, mh = self.layout["map"]
        if self.view_surface is None or self.view_surface.get_size() != (mw, mh):
            self.view_surface = pygame.Surface((mw, mh))
        view = self.view_surface
        view.fill((12, 28, 48))
        source = self.region_surface if self.zoom == "region" else self.world_surface
        if source is not None:
            map_w, map_h = self._map_size()
            pixel_w = max(1, int(map_w * self.tile_size))
            pixel_h = max(1, int(map_h * self.tile_size))
            cache_key = (self.zoom, pixel_w, pixel_h, id(source))
            if self.scaled_key != cache_key or self.scaled_surface is None:
                # Cache the scaled map for this zoom. Later frames only blit the visible part.
                scaled = pygame.transform.scale(source, (pixel_w, pixel_h))
                self.scaled_surface = scaled.convert()
                self.scaled_key = cache_key
            visible = pygame.Rect(int(self.cam_x), int(self.cam_y), mw, mh)
            visible = visible.clip(self.scaled_surface.get_rect())
            if visible.width > 0 and visible.height > 0:
                view.blit(
                    self.scaled_surface,
                    (visible.x - int(self.cam_x), visible.y - int(self.cam_y)),
                    visible,
                )
        self._draw_settlements(view)
        self._draw_selection(view)
        self.screen.blit(view, (mx, my))

    def _settlement_positions(self):
        if self.zoom == "region":
            return region_settlement_tiles(self.sim.settlements, self.region)
        return world_settlement_tiles(self.sim.settlements)

    def _badge_centres(self):
        """Screen centres for visible settlements, nudged apart when badges overlap."""
        key = (
            self.zoom,
            round(self.tile_size, 2),
            id(self.sim),
            id(self.region),
        )
        if self.badge_cache_key == key and self.badge_cache is not None:
            centres, radius = self.badge_cache
            shifted = [
                [settlement, cx - self.cam_x, cy - self.cam_y]
                for settlement, cx, cy in centres
            ]
            self.badge_offsets = {
                item[0].id: (item[1], item[2]) for item in shifted
            }
            return shifted, radius
        positions = self._settlement_positions()
        radius = settlement_badge_radius(self.tile_size, self.touch_px)
        centres = []
        for settlement in self.sim.settlements:
            tile = positions.get(settlement.id)
            if tile is None:
                continue
            # Store badge centres in map pixels. Camera movement only shifts them.
            cx, cy = tile_centre(tile[0], tile[1], 0, 0, self.tile_size)
            centres.append([settlement, cx, cy])
        # Push overlapping badges apart so each centre stays easy to tap.
        min_gap = radius * 2 + 2
        for _ in range(3):
            for i in range(len(centres)):
                for j in range(i + 1, len(centres)):
                    dx = centres[j][1] - centres[i][1]
                    dy = centres[j][2] - centres[i][2]
                    dist = (dx * dx + dy * dy) ** 0.5
                    if dist >= min_gap or dist == 0:
                        if dist == 0:
                            centres[j][1] += min_gap / 2
                        continue
                    push = (min_gap - dist) / 2
                    ux, uy = dx / dist, dy / dist
                    centres[i][1] -= ux * push
                    centres[i][2] -= uy * push
                    centres[j][1] += ux * push
                    centres[j][2] += uy * push
        self.badge_cache_key = key
        self.badge_cache = (centres, radius)
        shifted = [
            [settlement, cx - self.cam_x, cy - self.cam_y]
            for settlement, cx, cy in centres
        ]
        self.badge_offsets = {
            item[0].id: (item[1], item[2]) for item in shifted
        }
        return shifted, radius

    def _draw_settlements(self, view):
        centres, radius = self._badge_centres()
        vw, vh = view.get_size()
        for settlement, cx, cy in centres:
            if cx < -radius or cy < -radius or cx > vw + radius or cy > vh + radius:
                continue
            sprite = _badge_sprite(TIER_BY_ID[settlement.tier], radius)
            view.blit(sprite, sprite.get_rect(center=(int(cx), int(cy))))

    def _draw_selection(self, view):
        cx, cy = tile_centre(self.tile_x, self.tile_y, self.cam_x, self.cam_y, self.tile_size)
        size = max(self.tile_size, self.touch_px * 0.45)
        rect = pygame.Rect(0, 0, int(size), int(size))
        rect.center = (int(cx), int(cy))
        pygame.draw.rect(view, SELECT, rect, 2)

    def _draw_panel(self):
        px, py, pw, ph = self.layout["panel"]
        key = (
            pw, ph, self.zoom, self.tile_x, self.tile_y, self.panel_scroll,
            self.message, None if self.selected is None else self.selected.id,
            None if self.sim is None else self.sim.date_text,
            None if self.sim is None else int(self.sim.months_passed),
        )
        if self.panel_key != key or self.panel_surface is None:
            panel = pygame.Surface((pw, ph))
            panel.fill(PANEL)
            font = _font(max(14, min(18, int(ph / 16))))
            lines = panel_lines(
                self.sim, self.zoom, self.tile_x, self.tile_y, self.region, self.selected
            )
            if self.message:
                lines.append(self.message)
            lines = [line for line in lines if line]
            line_h = font.get_height() + 1
            room = max(1, (ph - 12) // line_h)
            max_scroll = max(0, len(lines) - room)
            self.panel_scroll = int(clamp(self.panel_scroll, 0, max_scroll))
            visible = lines[self.panel_scroll:self.panel_scroll + room]
            y = 6
            for line in visible:
                colour = GOLD if line in ("Charter & Cinders", "Top groups:") else PARCHMENT
                text = font.render(line[: max(8, pw // 9)], True, colour)
                panel.blit(text, (10, y))
                y += line_h
            if max_scroll:
                hint = _font(12).render("Drag to scroll", True, GOLD)
                panel.blit(hint, (10, ph - 16))
            self.panel_surface = panel
            self.panel_key = key
        self.screen.blit(self.panel_surface, (px, py))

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

    def _show_start_error(self, step, detail):
        """Put the failing step and error on the boot overlay, with Retry."""
        if sys.platform != "emscripten":
            return
        try:
            import platform
            platform.window.ccFail(detail, step)
        except Exception as exc:
            print("start error overlay:", exc)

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
        if self.busy or self.phase == "loading":
            return
        if self.phase == "title":
            # A tap anywhere starts the game. New world is the only different choice.
            label = hit_button(self.title_button_list, x, y)
            # Start music without waiting. A slow or missing track must not hold the title.
            asyncio.create_task(self._start_music())
            seed = self.new_world() if label == "New world" else self.seed
            try:
                await self.start_world(seed)
            except Exception as exc:
                import traceback
                traceback.print_exc()
                self.busy = False
                self.phase = "loading"
                step = getattr(self, "loading_step", "Starting the world")
                detail = f"{type(exc).__name__}: {exc}"
                self.loading_text = "Could not start"
                self.loading_detail = f"{step}: {detail}"
                print("start failed:", step, detail)
                self._show_start_error(step, detail)
            return
        if self.phase != "play":
            return
        if self._mute_hit(x, y):
            self.audio.toggle_mute()
            return
        label = hit_button(self.buttons, x, y)
        if label:
            await self._activate_button(label)
            return
        self.select_at(x, y)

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
        elif key == pygame.K_r:
            return self.new_world()
        elif key == pygame.K_m:
            self.audio.toggle_mute()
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
            self.panel_scroll += int((old[1] - y) / 16)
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
                        if self.audio:
                            self.audio.play()
                        seed = self.new_world() if event.key == pygame.K_r else self.seed
                        await self.start_world(seed)
                    else:
                        new_seed = self.handle_keydown(event)
                        if new_seed is not None:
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
            if self.screen.get_size() != self.window_size:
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
