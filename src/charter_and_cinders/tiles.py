"""Pixel-art tiles for the local and region maps.

The sheet is a 20 x 20 grid with no padding. Tiles are looked up by name
from tileset_20.json, never by hardcoded sheet coordinates. If the sheet
is missing, or a name is not on it, the caller keeps the old text glyph
for that cell.
"""

import json
from importlib.resources import files

import numpy as np
from PIL import Image

TILE_SIZE = 20
# Names the slice and the region map ask for. Aliases cover sheet names
# that differ from the short ids in the glyph data.
NAME_ALIASES = {
    "player": "creature.player",
    "building.workshop": "building.forge",
}
# Dark plate behind resources and enemies, matching the old text map.
PLATE_COLOUR = (24, 20, 18, 255)
# Cream ring around the player, matching the old @ colour.
PLAYER_RING = (255, 235, 180, 255)
# Thin red ring around nearby enemies.
ENEMY_RING = (215, 70, 55, 255)
# Local ground is drawn a little darker so sprites stand out.
GROUND_DARKEN = 0.85

_SHEET = None
_TILES = None
_LOAD_ERROR = None
_CACHE = {}
_ASKED_MISSING = set()
# Static local-map tiles: terrain, buildings and resources for one viewport.
_STATIC_LOCAL = {"key": None, "layer": None, "painted": None}


def tiles_dir():
    """Folder that holds tileset_20.png and tileset_20.json."""
    return files("charter_and_cinders").joinpath("assets", "tiles")


def reset_tiles():
    """Forget the loaded sheet. Tests use this after swapping files."""
    global _SHEET, _TILES, _LOAD_ERROR, _CACHE, _ASKED_MISSING
    _SHEET = None
    _TILES = None
    _LOAD_ERROR = None
    _CACHE = {}
    _ASKED_MISSING = set()
    _STATIC_LOCAL["key"] = None
    _STATIC_LOCAL["layer"] = None
    _STATIC_LOCAL["painted"] = None


def _valid_tile_entry(entry, sheet_w, sheet_h):
    """True when one JSON tile can be cut from the sheet."""
    if not isinstance(entry, dict):
        return False
    try:
        col = int(entry["col"])
        row = int(entry["row"])
        width = int(entry.get("w", 1))
        height = int(entry.get("h", 1))
    except (KeyError, TypeError, ValueError):
        return False
    if col < 0 or row < 0 or width < 1 or height < 1:
        return False
    if (col + width) * TILE_SIZE > sheet_w or (row + height) * TILE_SIZE > sheet_h:
        return False
    return True


def load_tiles(sheet_path=None, json_path=None):
    """Load the PNG and JSON once. Return True when both files work."""
    global _SHEET, _TILES, _LOAD_ERROR
    if _SHEET is not None and _TILES is not None and sheet_path is None and json_path is None:
        return True
    if _LOAD_ERROR is not None and sheet_path is None and json_path is None:
        return False
    try:
        folder = tiles_dir()
        png = sheet_path if sheet_path is not None else folder.joinpath("tileset_20.png")
        meta = json_path if json_path is not None else folder.joinpath("tileset_20.json")
        with open(meta, encoding="utf-8") as handle:
            data = json.load(handle)
        tiles = data.get("tiles")
        if not isinstance(tiles, dict) or not tiles:
            raise ValueError("tileset JSON has no tiles")
        tile_size = int(data.get("tile_size", TILE_SIZE))
        if tile_size != TILE_SIZE:
            raise ValueError(f"tile_size is {tile_size}, expected {TILE_SIZE}")
        image = Image.open(png).convert("RGBA")
        sheet = np.array(image, dtype=np.uint8)
        sheet_h, sheet_w = sheet.shape[:2]
        # Keep the sheet even if a few names are bad. Those names fall back to text.
        clean = {}
        for name, entry in tiles.items():
            if _valid_tile_entry(entry, sheet_w, sheet_h):
                clean[name] = entry
        if not clean:
            raise ValueError("tileset JSON has no usable tiles")
        _SHEET = sheet
        _TILES = clean
        _LOAD_ERROR = None
        _CACHE.clear()
        _STATIC_LOCAL["key"] = None
        return True
    except Exception as exc:
        _SHEET = None
        _TILES = None
        _LOAD_ERROR = str(exc)
        _CACHE.clear()
        return False


def tiles_ready():
    """True when the sheet and JSON loaded."""
    return load_tiles()


def load_error():
    """Why the sheet failed, or None."""
    load_tiles()
    return _LOAD_ERROR


def resolve_name(name):
    """Turn a game name into a sheet name, following aliases."""
    if name is None:
        return None
    return NAME_ALIASES.get(name, name)


def sheet_has(name):
    """True when the name is on the sheet. Does not record a missing name.

    Optional art, such as terrain.hills.soft or ui.select, uses this so a
    missing extra tile does not count as a broken lookup.
    """
    if not load_tiles():
        return False
    return resolve_name(name) in _TILES


def has_tile(name):
    """True when this name (or its alias) is on the sheet."""
    if sheet_has(name):
        return True
    if load_tiles():
        _note_missing(name)
    return False


def tile_info(name):
    """Sheet entry for a name, or None if it is missing."""
    if not has_tile(name):
        _note_missing(name)
        return None
    return _TILES[resolve_name(name)]


def missing_names():
    """Names the game asked for that were not on the sheet."""
    return sorted(_ASKED_MISSING)


def _note_missing(name):
    if name:
        _ASKED_MISSING.add(str(name))


def _tile_hash(x, y, seed):
    """A stable number for one cell, used to pick a terrain variant."""
    n = (int(x) * 374761393 + int(y) * 668265263 + int(seed) * 1274126177) & 0xFFFFFFFF
    n = (n ^ (n >> 13)) * 1274126177 & 0xFFFFFFFF
    return n


def terrain_variant(x, y, seed, weighted=False):
    """Pick .1, .2 or .3 from the cell and the map seed.

    The same cell always gets the same variant, so the map does not flicker
    when the camera moves or the window redraws. The local map weights the
    pictures: about 80% variant 1, 15% variant 2 and 5% variant 3.
    """
    n = _tile_hash(x, y, seed)
    if not weighted:
        return 1 + (n % 3)
    roll = n % 100
    if roll < 80:
        return 1
    if roll < 95:
        return 2
    return 3


def terrain_tile_name(terrain_id, x, y, seed, weighted=False):
    """terrain.woods.2 and similar, from the terrain id and the cell."""
    variant = terrain_variant(x, y, seed, weighted=weighted)
    return f"terrain.{terrain_id}.{variant}"


def tile_rgba(name):
    """Cut one named tile out of the sheet as an RGBA array, or None."""
    info = tile_info(name)
    if info is None:
        return None
    resolved = resolve_name(name)
    cached = _CACHE.get(resolved)
    if cached is not None:
        return cached
    try:
        col = int(info["col"])
        row = int(info["row"])
        width = int(info.get("w", 1))
        height = int(info.get("h", 1))
    except (KeyError, TypeError, ValueError):
        return None
    x0 = col * TILE_SIZE
    y0 = row * TILE_SIZE
    x1 = (col + width) * TILE_SIZE
    y1 = (row + height) * TILE_SIZE
    sheet_h, sheet_w = _SHEET.shape[:2]
    if x0 < 0 or y0 < 0 or x1 > sheet_w or y1 > sheet_h or x1 <= x0 or y1 <= y0:
        return None
    cut = np.array(_SHEET[y0:y1, x0:x1], dtype=np.uint8, copy=True)
    if cut.size == 0:
        return None
    _CACHE[resolved] = cut
    return cut


def blit_rgba(dest, sprite, pixel_x, pixel_y):
    """Alpha-blit a sprite onto an RGBA image, clipping at the edges."""
    if sprite is None or dest is None:
        return
    dest_h, dest_w = dest.shape[:2]
    src_h, src_w = sprite.shape[:2]
    x0 = int(pixel_x)
    y0 = int(pixel_y)
    src_x0 = 0
    src_y0 = 0
    if x0 < 0:
        src_x0 = -x0
        x0 = 0
    if y0 < 0:
        src_y0 = -y0
        y0 = 0
    x1 = min(dest_w, int(pixel_x) + src_w)
    y1 = min(dest_h, int(pixel_y) + src_h)
    if x1 <= x0 or y1 <= y0:
        return
    piece = sprite[src_y0:src_y0 + (y1 - y0), src_x0:src_x0 + (x1 - x0)]
    target = dest[y0:y1, x0:x1]
    alpha = piece[:, :, 3:4].astype(np.uint16)
    if np.all(alpha == 255):
        target[:, :, :] = piece
        return
    inv = 255 - alpha
    blended = (piece[:, :, :3].astype(np.uint16) * alpha + target[:, :, :3].astype(np.uint16) * inv) // 255
    target[:, :, :3] = blended.astype(np.uint8)
    out_alpha = alpha[:, :, 0] + (target[:, :, 3].astype(np.uint16) * inv[:, :, 0]) // 255
    target[:, :, 3] = np.clip(out_alpha, 0, 255).astype(np.uint8)


def draw_drop_shadow(dest, name, cell_x, cell_y, origin_x=0, origin_y=0):
    """Draw a 1 px shadow down and right of a sprite, at 40% alpha."""
    sprite = tile_rgba(name)
    if sprite is None:
        return False
    shadow = np.zeros_like(sprite)
    visible = sprite[:, :, 3] > 0
    shadow[visible] = (0, 0, 0, 102)
    pixel_x = origin_x + int(cell_x) * TILE_SIZE + 1
    pixel_y = origin_y + int(cell_y) * TILE_SIZE + 1
    blit_rgba(dest, shadow, pixel_x, pixel_y)
    return True


def draw_tile(dest, name, cell_x, cell_y, origin_x=0, origin_y=0):
    """Draw a named tile with its top-left on this grid cell.

    Multi-cell tiles (buildings, the standing stone) extend right and down
    from that cell. Returns False when the name is missing, so the caller
    can keep the text glyph.
    """
    sprite = tile_rgba(name)
    if sprite is None:
        return False
    pixel_x = origin_x + int(cell_x) * TILE_SIZE
    pixel_y = origin_y + int(cell_y) * TILE_SIZE
    blit_rgba(dest, sprite, pixel_x, pixel_y)
    return True


def draw_dark_ground(dest, name, cell_x, cell_y, origin_x=0, origin_y=0):
    """Draw a ground tile at 85% brightness. The sheet itself is not changed."""
    sprite = tile_rgba(name)
    if sprite is None:
        return False
    darkened = np.array(sprite, copy=True)
    darkened[:, :, 0:3] = (
        darkened[:, :, 0:3].astype(np.uint16) * int(GROUND_DARKEN * 100) // 100
    ).astype(np.uint8)
    pixel_x = origin_x + int(cell_x) * TILE_SIZE
    pixel_y = origin_y + int(cell_y) * TILE_SIZE
    blit_rgba(dest, darkened, pixel_x, pixel_y)
    return True


def draw_tile_ring(dest, cell_x, cell_y, colour, origin_x=0, origin_y=0):
    """Draw a 1 px outline around one map cell."""
    pixel_x = origin_x + int(cell_x) * TILE_SIZE
    pixel_y = origin_y + int(cell_y) * TILE_SIZE
    edge = np.zeros((TILE_SIZE, TILE_SIZE, 4), dtype=np.uint8)
    edge[0, :] = colour
    edge[-1, :] = colour
    edge[:, 0] = colour
    edge[:, -1] = colour
    blit_rgba(dest, edge, pixel_x, pixel_y)


def draw_player_mark(dest, cell_x, cell_y, origin_x=0, origin_y=0):
    """Draw the player, then ui.select and a cream edge so the tile is obvious."""
    draw_drop_shadow(dest, "player", cell_x, cell_y, origin_x, origin_y)
    drawn = draw_tile(dest, "player", cell_x, cell_y, origin_x, origin_y)
    if sheet_has("ui.select"):
        draw_tile(dest, "ui.select", cell_x, cell_y, origin_x, origin_y)
    draw_tile_ring(dest, cell_x, cell_y, PLAYER_RING, origin_x, origin_y)
    return drawn


def draw_enemy_mark(dest, cell_x, cell_y, origin_x=0, origin_y=0):
    """ui.target plus a thin red edge, or the edge alone if the sprite is missing."""
    if sheet_has("ui.target"):
        draw_tile(dest, "ui.target", cell_x, cell_y, origin_x, origin_y)
    draw_tile_ring(dest, cell_x, cell_y, ENEMY_RING, origin_x, origin_y)
    return True


def _neighbour_bits(mask, x, y):
    """Which of N, E, S, W are set on a boolean grid."""
    height, width = mask.shape
    north = y > 0 and bool(mask[y - 1, x])
    south = y + 1 < height and bool(mask[y + 1, x])
    west = x > 0 and bool(mask[y, x - 1])
    east = x + 1 < width and bool(mask[y, x + 1])
    return north, east, south, west


def river_tile_name(river, x, y):
    """Pick a river piece from the neighbouring river cells."""
    north, east, south, west = _neighbour_bits(river, x, y)
    count = int(north) + int(east) + int(south) + int(west)
    if count == 4:
        return "water.river.cross"
    if count == 3:
        if not north:
            return "water.river.fork.n"
        if not east:
            return "water.river.fork.e"
        if not south:
            return "water.river.fork.s"
        return "water.river.fork.w"
    if count == 2:
        if north and south:
            return "water.river.ns"
        if east and west:
            return "water.river.ew"
        if north and east:
            return "water.river.bend.ne"
        if east and south:
            return "water.river.bend.es"
        if south and west:
            return "water.river.bend.sw"
        return "water.river.bend.wn"
    if count == 1:
        if north:
            return "water.river.end.n"
        if east:
            return "water.river.end.e"
        if south:
            return "water.river.end.s"
        return "water.river.end.w"
    return "water.river.ns"


def _hills_interior(local_map, x, y):
    """True when north, east, south and west are all hills."""
    height = local_map["height"]
    width = local_map["width"]
    for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
        nx, ny = x + dx, y + dy
        if not (0 <= nx < width and 0 <= ny < height):
            return False
        if local_map["terrain"][ny][nx] != "hills":
            return False
    return True


def local_ground_name(local_map, x, y, seed):
    """Ground tile for one slice local-map cell."""
    if local_map["river"][y][x]:
        river = np.array(local_map["river"], dtype=bool)
        return river_tile_name(river, x, y)
    terrain_id = local_map["terrain"][y][x]
    # Soft hills fill the inside of a patch. Rocky hills stay on edges and peaks.
    # If the soft tiles are missing, every hill cell keeps the rocky art.
    if terrain_id == "hills" and _hills_interior(local_map, x, y):
        variant = terrain_variant(x, y, seed, weighted=True)
        soft = f"terrain.hills.soft.{variant}"
        if sheet_has(soft):
            return soft
    return terrain_tile_name(terrain_id, x, y, seed, weighted=True)


def region_terrain_id(region, x, y):
    """Terrain id string for one region cell."""
    from charter_and_cinders.world import TERRAIN_TYPES
    return TERRAIN_TYPES[int(region.terrain[y, x])]["id"]


def region_water_mask(region):
    """True on ocean, lake and river cells."""
    from charter_and_cinders.world import TERRAIN_INDEX
    water = np.zeros(region.terrain.shape, dtype=bool)
    water |= region.terrain == TERRAIN_INDEX["ocean"]
    water |= region.terrain == TERRAIN_INDEX["lake"]
    water |= region.river
    return water


def region_ground_name(region, x, y, seed, water=None):
    """Ground tile for one region cell, including rivers and shores."""
    if water is None:
        water = region_water_mask(region)
    if water[y, x]:
        shore = shore_tile_name(water, x, y)
        if shore is not None:
            return shore
        # Region rivers are two tiles wide, so the 1-tile river pieces look
        # broken. Open river water uses the lake tiles instead.
        if region.river[y, x] and region_terrain_id(region, x, y) not in ("ocean", "lake"):
            return terrain_tile_name("lake", x, y, seed)
        return terrain_tile_name(region_terrain_id(region, x, y), x, y, seed)
    return terrain_tile_name(region_terrain_id(region, x, y), x, y, seed)


def shore_tile_name(is_water, x, y):
    """Shore piece for a water cell, or None when the cell is open water.

    The letter is the side the land is on, matching the tile sheet notes.
    """
    height, width = is_water.shape
    if not is_water[y, x]:
        return None

    def water_at(nx, ny):
        if 0 <= nx < width and 0 <= ny < height:
            return bool(is_water[ny, nx])
        return True

    land_n = not water_at(x, y - 1)
    land_e = not water_at(x + 1, y)
    land_s = not water_at(x, y + 1)
    land_w = not water_at(x - 1, y)
    land_count = int(land_n) + int(land_e) + int(land_s) + int(land_w)
    if land_count == 1:
        if land_n:
            return "water.shore.n"
        if land_e:
            return "water.shore.e"
        if land_s:
            return "water.shore.s"
        return "water.shore.w"
    if land_n and land_w and land_count == 2:
        return "water.shore.outer.nw"
    if land_n and land_e and land_count == 2:
        return "water.shore.outer.ne"
    if land_s and land_w and land_count == 2:
        return "water.shore.outer.sw"
    if land_s and land_e and land_count == 2:
        return "water.shore.outer.se"
    # Water only in one corner: land on the other three sides.
    if land_count == 0:
        corner_nw = not water_at(x - 1, y - 1)
        corner_ne = not water_at(x + 1, y - 1)
        corner_sw = not water_at(x - 1, y + 1)
        corner_se = not water_at(x + 1, y + 1)
        corners = int(corner_nw) + int(corner_ne) + int(corner_sw) + int(corner_se)
        if corners == 1:
            if corner_nw:
                return "water.shore.inner.nw"
            if corner_ne:
                return "water.shore.inner.ne"
            if corner_sw:
                return "water.shore.inner.sw"
            return "water.shore.inner.se"
    return None


def building_tile_name(settlement):
    """Cottage, church or forge for a settlement, from its buildings and tier."""
    buildings = list(getattr(settlement, "buildings", []) or [])
    if "church" in buildings:
        return "building.church"
    if "workshop" in buildings:
        return "building.forge"
    return "building.cottage"


def building_origin(settlement_x, settlement_y, name):
    """Top-left cell so the building sits on the settlement tile."""
    info = tile_info(name) or {"w": 1, "h": 1}
    width = int(info.get("w", 1))
    height = int(info.get("h", 1))
    left = int(settlement_x) - width // 2
    top = int(settlement_y) - height // 2
    return left, top


def game_tile_names():
    """Every tile name the current game data can ask the sheet for."""
    from charter_and_cinders.slice.data import slice_config
    from charter_and_cinders.world import TERRAIN_TYPES

    names = []
    for terrain in TERRAIN_TYPES:
        for variant in (1, 2, 3):
            names.append(f"terrain.{terrain['id']}.{variant}")
    cfg = slice_config()
    for kind in cfg["resources"]:
        names.append(f"resource.{kind}")
    for kind in cfg["enemies"]:
        names.append(f"enemy.{kind}")
    names.extend([
        "player",
        "creature.player",
        "building.cottage",
        "building.church",
        "building.forge",
        "building.workshop",
        "terrain.hills.soft.1",
        "terrain.hills.soft.2",
        "terrain.hills.soft.3",
        "ui.select",
        "ui.target",
    ])
    return names


# Background used on map cells while tiles are on, so later UI can cover them.
TILE_MAP_BG = (8, 8, 12)


def using_tiles():
    """True when the player wants tiles and the sheet loaded."""
    from charter_and_cinders.settings import tiles_chosen
    return tiles_chosen() and tiles_ready()


def _resource_signature(local):
    """Cells that still have a resource. A depleted node changes this."""
    found = []
    for y, row in enumerate(local["resources"]):
        for x, node in enumerate(row):
            if node is not None:
                found.append((x, y, node["kind"]))
    return tuple(found)


def _static_local_key(game, cam_x, cam_y, map_width, map_height):
    local = game.local_map
    seed = getattr(game, "house_seed", 0) or 0
    building = building_tile_name(game.settlement)
    return (
        id(local),
        cam_x,
        cam_y,
        map_width,
        map_height,
        seed,
        building,
        _resource_signature(local),
    )


def _paint_local_static(layer, game, cam_x, cam_y, map_width, map_height):
    """Draw terrain, the home building and resource sprites into a map layer."""
    local = game.local_map
    seed = getattr(game, "house_seed", 0) or 0
    painted = set()

    def screen_cell(x, y):
        return x - cam_x, y - cam_y

    def on_view(sx, sy):
        return 0 <= sx < map_width and 0 <= sy < map_height

    for row in range(map_height):
        for col in range(map_width):
            x = cam_x + col
            y = cam_y + row
            if not (0 <= x < local["width"] and 0 <= y < local["height"]):
                continue
            name = local_ground_name(local, x, y, seed)
            if draw_dark_ground(layer, name, col, row):
                painted.add((col, row))

    home_x = local["home_x"]
    home_y = local["home_y"]
    building = building_tile_name(game.settlement)
    left, top = building_origin(home_x, home_y, building)
    sx, sy = screen_cell(left, top)
    if has_tile(building):
        draw_tile(layer, building, sx, sy)
        info = tile_info(building) or {"w": 1, "h": 1}
        for dy in range(int(info.get("h", 1))):
            for dx in range(int(info.get("w", 1))):
                cell = (sx + dx, sy + dy)
                if on_view(*cell):
                    painted.add(cell)

    for y in range(local["height"]):
        for x in range(local["width"]):
            node = local["resources"][y][x]
            if node is None:
                continue
            sx, sy = screen_cell(x, y)
            if not on_view(sx, sy):
                continue
            name = f"resource.{node['kind']}"
            if has_tile(name):
                draw_drop_shadow(layer, name, sx, sy)
                draw_tile(layer, name, sx, sy)
                painted.add((sx, sy))
    return painted


def paint_local_tiles(pixels, game, cam_x, cam_y, map_left, map_top, map_width, map_height):
    """Draw the slice local map tiles into an RGBA picture.

    Terrain, buildings and resources are cached for this map and viewport.
    Enemies, rings, shadows and the player are drawn again every frame.
    The cache is rebuilt when the camera moves or a resource is used up.
    """
    local = game.local_map
    origin_x = map_left * TILE_SIZE
    origin_y = map_top * TILE_SIZE
    key = _static_local_key(game, cam_x, cam_y, map_width, map_height)
    dest = pixels[origin_y:origin_y + map_height * TILE_SIZE, origin_x:origin_x + map_width * TILE_SIZE]
    if _STATIC_LOCAL["key"] != key or _STATIC_LOCAL["layer"] is None:
        # Start from the console picture so cells with no tile keep their text.
        layer = np.array(dest, copy=True)
        painted = _paint_local_static(layer, game, cam_x, cam_y, map_width, map_height)
        _STATIC_LOCAL["key"] = key
        _STATIC_LOCAL["layer"] = layer
        _STATIC_LOCAL["painted"] = painted
    layer = _STATIC_LOCAL["layer"]
    painted = set(_STATIC_LOCAL["painted"])
    if dest.shape == layer.shape:
        dest[:, :, :] = layer

    def screen_cell(x, y):
        return x - cam_x, y - cam_y

    def on_view(sx, sy):
        return 0 <= sx < map_width and 0 <= sy < map_height

    for enemy in local["enemies"]:
        if enemy["hp"] <= 0:
            continue
        sx, sy = screen_cell(enemy["x"], enemy["y"])
        if not on_view(sx, sy):
            continue
        name = f"enemy.{enemy['kind']}"
        if has_tile(name):
            draw_drop_shadow(pixels, name, sx, sy, origin_x, origin_y)
            draw_tile(pixels, name, sx, sy, origin_x, origin_y)
            near = max(abs(enemy["x"] - game.player["x"]), abs(enemy["y"] - game.player["y"])) <= 8
            if near:
                draw_enemy_mark(pixels, sx, sy, origin_x, origin_y)
            painted.add((sx, sy))

    px, py = screen_cell(game.player["x"], game.player["y"])
    if on_view(px, py) and has_tile("player"):
        draw_player_mark(pixels, px, py, origin_x, origin_y)
        painted.add((px, py))
    return painted


def paint_region_tiles(pixels, region, settlements, cam_x, cam_y, map_left, map_top, map_width, map_height, seed):
    """Draw region terrain, rivers, shores and settlement buildings."""
    from charter_and_cinders.settlement_ui import (
        region_settlements,
        settlement_region_pos,
    )

    origin_x = map_left * TILE_SIZE
    origin_y = map_top * TILE_SIZE
    water = region_water_mask(region)
    painted = set()
    height, width = region.terrain.shape
    for row in range(map_height):
        for col in range(map_width):
            x = cam_x + col
            y = cam_y + row
            if not (0 <= x < width and 0 <= y < height):
                continue
            name = region_ground_name(region, x, y, seed, water)
            if draw_tile(pixels, name, col, row, origin_x, origin_y):
                painted.add((col, row))

    for settlement in region_settlements(settlements, region.region_x, region.region_y):
        mx, my = settlement_region_pos(settlement)
        building = building_tile_name(settlement)
        left, top = building_origin(mx, my, building)
        sx, sy = left - cam_x, top - cam_y
        if not has_tile(building):
            continue
        draw_tile(pixels, building, sx, sy, origin_x, origin_y)
        info = tile_info(building) or {"w": 1, "h": 1}
        for dy in range(int(info.get("h", 1))):
            for dx in range(int(info.get("w", 1))):
                cell = (sx + dx, sy + dy)
                if 0 <= cell[0] < map_width and 0 <= cell[1] < map_height:
                    painted.add(cell)
        # Extra forge beside a town church, when the settlement has a workshop.
        if "workshop" in (settlement.buildings or []) and building != "building.forge":
            forge_left = mx + 2
            forge_top = my - 1
            fx, fy = forge_left - cam_x, forge_top - cam_y
            if has_tile("building.forge"):
                draw_tile(pixels, "building.forge", fx, fy, origin_x, origin_y)
    return painted


def compose_map_tiles(console, tileset, paint_fn):
    """Render the text console, then paint tiles under labels and panels."""
    console_pixels = np.array(tileset.render(console), dtype=np.uint8)
    pixels = np.array(console_pixels, copy=True)
    paint_fn(pixels)
    bg = console.rgb["bg"]
    chars = console.ch
    height, width = chars.shape
    for y in range(height):
        for x in range(width):
            cell_bg = (int(bg[y, x][0]), int(bg[y, x][1]), int(bg[y, x][2]))
            if int(chars[y, x]) == ord(" ") and cell_bg == TILE_MAP_BG:
                continue
            y0 = y * TILE_SIZE
            x0 = x * TILE_SIZE
            pixels[y0:y0 + TILE_SIZE, x0:x0 + TILE_SIZE] = console_pixels[y0:y0 + TILE_SIZE, x0:x0 + TILE_SIZE]
    return pixels


def present_pixels(context, pixels):
    """Show an RGBA picture in the tcod window, letterboxed like the console."""
    window = context.sdl_window
    renderer = context.sdl_renderer
    win_w, win_h = window.size
    img_h, img_w = pixels.shape[:2]
    scale = min(win_w / img_w, win_h / img_h)
    dest_w = img_w * scale
    dest_h = img_h * scale
    dest_x = (win_w - dest_w) * 0.5
    dest_y = (win_h - dest_h) * 0.5
    texture = renderer.upload_texture(np.ascontiguousarray(pixels))
    texture.scale_mode = 0  # nearest neighbour, so the pixels stay sharp
    renderer.copy(texture, dest=(dest_x, dest_y, dest_w, dest_h))
    renderer.present()
