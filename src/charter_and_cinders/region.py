"""Region and local views for Charter & Cinders (step 1).

The world map is split into a grid of regions. Each region covers
10 x 10 world tiles, and is drawn as 100 x 100 smaller "region tiles"
(so each world tile becomes a 10 x 10 block of region tiles).

A region is generated from the world tiles it covers, plus a little
fine noise for extra detail. The same world and region always give
exactly the same result, because the random numbers come from the
world seed and the region's position.
"""

from dataclasses import dataclass

import numpy as np

from charter_and_cinders.noise import fractal_noise
from charter_and_cinders.world import (
    REGION_SIZE,
    REGION_TILES_PER_WORLD_TILE,
    TERRAIN_INDEX,
    TERRAIN_TYPES,
    WORLD_TILES_PER_REGION,
    classify_terrain,
    dilate,
    nearest_land_terrain,
)

# Which terrains belong to the same "family". Region detail may swap a tile
# for another terrain in the same family, but not for something unrelated.
TERRAIN_FAMILIES = {
    "ocean": "water",
    "lake": "water",
    "farmland": "green",
    "grassland": "green",
    "woods": "green",
    "savannah": "dry",
    "steppe": "dry",
    "desert": "dry",
    "coastal_desert": "dry",
    "sandy_wasteland": "dry",
    "deep_jungle": "jungle",
    "taiga": "cold",
    "polar": "cold",
    "hills": "high",
    "mountains": "high",
    "mountainous_wasteland": "high",
}
FAMILY_OF = np.array(
    [TERRAIN_FAMILIES[t["id"]] for t in TERRAIN_TYPES]
)


@dataclass
class Region:
    """A 100 x 100 region map."""

    region_x: int
    region_y: int
    seed: int
    terrain: np.ndarray      # terrain number per region tile
    elevation: np.ndarray
    river: np.ndarray        # True where a river flows
    continent: np.ndarray    # continent id per region tile (-1 = open ocean)
    world_terrain: np.ndarray  # the world tile each region tile came from

    @property
    def size(self):
        return self.terrain.shape[0]


def region_grid_size(world):
    """How many regions fit across and down the world: (columns, rows)."""
    columns = int(np.ceil(world.width / WORLD_TILES_PER_REGION))
    rows = int(np.ceil(world.height / WORLD_TILES_PER_REGION))
    return columns, rows


def region_of_world_tile(x, y):
    """Which region (region_x, region_y) contains the world tile (x, y)."""
    return int(x) // WORLD_TILES_PER_REGION, int(y) // WORLD_TILES_PER_REGION


def _upsample(grid, factor, out_h, out_w, offset_y=0, offset_x=0):
    """Smoothly enlarge a grid by `factor`, using straight-line blending.

    `offset_y`/`offset_x` say where the output starts, measured in world tiles.
    """
    h, w = grid.shape
    # Position of each output tile, measured in world-tile coordinates.
    ys = offset_y + (np.arange(out_h) + 0.5) / factor - 0.5
    xs = offset_x + (np.arange(out_w) + 0.5) / factor - 0.5
    ys = np.clip(ys, 0, h - 1)
    xs = np.clip(xs, 0, w - 1)
    y0 = np.floor(ys).astype(int)
    x0 = np.floor(xs).astype(int)
    y1 = np.minimum(y0 + 1, h - 1)
    x1 = np.minimum(x0 + 1, w - 1)
    fy = (ys - y0)[:, None]
    fx = (xs - x0)[None, :]
    g = grid.astype(float)
    top = g[y0][:, x0] * (1 - fx) + g[y0][:, x1] * fx
    bottom = g[y1][:, x0] * (1 - fx) + g[y1][:, x1] * fx
    return top * (1 - fy) + bottom * fy


def _nearest(grid, factor, out_h, out_w, offset_y=0, offset_x=0):
    """Enlarge a grid by copying each tile into a block (no blending)."""
    ys = np.clip(((offset_y * factor + np.arange(out_h)) // factor), 0, grid.shape[0] - 1)
    xs = np.clip(((offset_x * factor + np.arange(out_w)) // factor), 0, grid.shape[1] - 1)
    return grid[ys][:, xs]


def generate_region(world, region_x, region_y):
    """Generate the 100 x 100 region at (region_x, region_y) of `world`."""
    columns, rows = region_grid_size(world)
    if not (0 <= region_x < columns and 0 <= region_y < rows):
        raise ValueError(f"Region ({region_x}, {region_y}) is outside the world.")

    factor = REGION_TILES_PER_WORLD_TILE
    size = REGION_SIZE
    start_x = region_x * WORLD_TILES_PER_REGION
    start_y = region_y * WORLD_TILES_PER_REGION
    # Regions at the right or bottom edge may be smaller if the world doesn't divide evenly.
    out_w = min(size, (world.width - start_x) * factor)
    out_h = min(size, (world.height - start_y) * factor)

    # A random generator that depends only on the seed and the region position.
    rng = np.random.default_rng([world.seed, 7919, region_x, region_y])

    # Work on a slightly bigger area (a border of world tiles) so the blending
    # at the region's edges matches the neighbouring regions.
    border = 2
    wy0 = max(0, start_y - border)
    wx0 = max(0, start_x - border)
    wy1 = min(world.height, start_y + WORLD_TILES_PER_REGION + border)
    wx1 = min(world.width, start_x + WORLD_TILES_PER_REGION + border)
    off_y = start_y - wy0
    off_x = start_x - wx0

    def crop(grid):
        return grid[wy0:wy1, wx0:wx1]

    land = world.is_land()
    T = TERRAIN_INDEX

    # --- Coastlines: blend the land/sea mask, then add fine noise. ---
    land_soft = _upsample(crop(land), factor, out_h, out_w, off_y, off_x)
    coast_noise = fractal_noise(rng, out_h, out_w, cell_size=factor * 0.8, octaves=3) - 0.5
    region_land = (land_soft + 0.30 * coast_noise) > 0.5
    # Well inland and far out at sea, trust the world map completely, so
    # the noise only reshapes the coastline itself.
    world_land_big = _nearest(crop(land), factor, out_h, out_w, off_y, off_x)
    far_from_coast = np.abs(land_soft - 0.5) > 0.2
    region_land = np.where(far_from_coast, world_land_big, region_land)

    # --- Climate and elevation, blended and given fine detail. ---
    elevation = _upsample(crop(world.elevation), factor, out_h, out_w, off_y, off_x)
    elevation += 0.10 * (fractal_noise(rng, out_h, out_w, cell_size=factor, octaves=3) - 0.5)
    elevation = np.clip(elevation, 0, 1)
    temperature = _upsample(crop(world.temperature), factor, out_h, out_w, off_y, off_x)
    moisture = _upsample(crop(world.moisture), factor, out_h, out_w, off_y, off_x)
    moisture += 0.08 * (fractal_noise(rng, out_h, out_w, cell_size=factor * 1.2, octaves=3) - 0.5)
    moisture = np.clip(moisture, 0, 1)

    # --- Rivers: enlarge the world rivers into thin lines. ---
    # Rivers are drawn from each river tile to the tile it flows into, so they
    # carry on into the sea or a lake. They are not removed over water.
    river = _draw_rivers(world, wy0, wx0, wy1, wx1, factor, out_h, out_w, off_y, off_x)

    # Distance from the sea, in region tiles, turned into world-tile units.
    coast_distance = _distance_from_sea(region_land) / factor

    # Continents: each region tile takes the continent of the nearest world tile.
    continent_big = _nearest(crop(world.continent), factor, out_h, out_w, off_y, off_x)
    owner_big = _nearest(crop(world.ocean_owner), factor, out_h, out_w, off_y, off_x)
    continent = np.where(region_land, np.where(continent_big >= 0, continent_big, owner_big), -1)

    developed = np.zeros_like(region_land)
    for c in world.continents:
        if c["kind"] == "developed":
            developed |= continent == c["id"]

    terrain = classify_terrain(
        region_land, elevation, temperature, moisture,
        coast_distance, dilate(river), developed, rng,
    )

    # --- Keep the detail in the same terrain family as the world map. ---
    parent = _nearest(crop(world.terrain), factor, out_h, out_w, off_y, off_x)
    same_family = FAMILY_OF[terrain] == FAMILY_OF[parent]
    keep_parent = region_land & (parent != T["ocean"]) & ~same_family
    terrain[keep_parent] = parent[keep_parent]
    # --- Small patches of detail inside the same terrain family. ---
    patch_noise = fractal_noise(rng, out_h, out_w, cell_size=factor * 0.7, octaves=2)
    terrain[(terrain == T["grassland"]) & (patch_noise > 0.66)] = T["woods"]
    # Detail patches may only turn a tile into grassland if the world map has
    # grassland on the parent tile or one of its neighbours. Otherwise cold
    # inland places (polar, taiga) could sprout grassland.
    grassland_near = _nearest(crop(dilate(world.terrain == T["grassland"]) | (world.terrain == T["grassland"])),
                             factor, out_h, out_w, off_y, off_x)
    terrain[(terrain == T["woods"]) & (patch_noise < 0.34) & grassland_near] = T["grassland"]
    terrain[(terrain == T["savannah"]) & (patch_noise > 0.68)] = T["steppe"]
    terrain[(terrain == T["hills"]) & (patch_noise > 0.72)] = T["mountains"]
    terrain[(terrain == T["taiga"]) & (patch_noise < 0.32) & grassland_near] = T["grassland"]

    # Farmland only stays where the world map has farmland or grassland.
    farmland_ok = (parent == T["farmland"]) | (parent == T["grassland"])
    # Where farmland is not allowed, go back to the world map's own terrain.
    bad_farmland = (terrain == T["farmland"]) & ~farmland_ok
    terrain[bad_farmland] = parent[bad_farmland]
    # Sea tiles that became land take the terrain of the nearest land on the
    # world map (so a polar coast gets polar land, not always grassland),
    # and new sea tiles are ocean.
    terrain[~region_land] = T["ocean"]
    new_land = region_land & ((parent == T["ocean"]) | (parent == T["lake"]))
    if new_land.any():
        # Cache the world-wide nearest-land terrain: it is the same for every region.
        if getattr(world, "_nearest_land_terrain", None) is None:
            world._nearest_land_terrain = nearest_land_terrain(world.terrain, world.is_land())
        nearest = _nearest(crop(world._nearest_land_terrain),
                           factor, out_h, out_w, off_y, off_x)
        terrain[new_land] = nearest[new_land]

    # Grassland may only appear where the world map has grassland on the
    # parent tile or next to it. Otherwise any grassland that the climate
    # rules or detail patches produced goes back to the parent terrain.
    stray_grass = (region_land & (terrain == T["grassland"]) & (parent != T["ocean"])
                   & (parent != T["lake"]) & ~grassland_near)
    terrain[stray_grass] = parent[stray_grass]

    # Lakes: keep the world map's lakes, but let the smoothed coast eat into
    # lakes that touch the sea.
    lake_big = _nearest(crop(world.lake), factor, out_h, out_w, off_y, off_x)
    terrain[region_land & lake_big & (parent == T["lake"])] = T["lake"]
    terrain[~region_land & lake_big] = T["lake"]

    # Lakes (and any other inland water) belong to the continent of the land
    # around them, just like on the world map.
    lake_tiles = terrain == T["lake"]
    lake_owner = np.where(continent_big >= 0, continent_big, owner_big)
    continent = np.where(lake_tiles, lake_owner, continent)

    return Region(
        region_x=region_x,
        region_y=region_y,
        seed=world.seed,
        terrain=terrain.astype(np.int16),
        elevation=elevation,
        river=river,
        continent=continent.astype(np.int16),
        world_terrain=parent.astype(np.int16),
    )


def _distance_from_sea(land):
    """Distance (in tiles) from each land tile to the nearest sea tile."""
    from charter_and_cinders.world import distance_to
    if land.all():
        return np.full(land.shape, 99.0)
    return distance_to(~land, limit=60).astype(float)


def _draw_rivers(world, wy0, wx0, wy1, wx1, factor, out_h, out_w, off_y, off_x):
    """Draw the world's rivers as thin lines on the region map.

    Each river tile on the world map becomes a point in the middle of its
    10 x 10 block of region tiles. A straight line joins it to the one tile
    it flows into (its downstream tile), which may be another river tile, the
    sea or a lake. Drawing only these downstream links means rivers never
    form loops, and a river that reaches the coast carries on into the sea.
    """
    river = np.zeros((out_h, out_w), dtype=bool)

    def centre(wy, wx):
        return ((wy - wy0 - off_y) * factor + factor // 2, (wx - wx0 - off_x) * factor + factor // 2)

    def plot(y, x):
        # A river is 2 region tiles wide.
        for dy in (0, 1):
            for dx in (0, 1):
                if 0 <= y + dy < out_h and 0 <= x + dx < out_w:
                    river[y + dy, x + dx] = True

    def line(y0, x0, y1, x1):
        steps = int(max(abs(y1 - y0), abs(x1 - x0)))
        for i in range(steps + 1):
            t = i / max(steps, 1)
            plot(int(round(y0 + (y1 - y0) * t)), int(round(x0 + (x1 - x0) * t)))

    # Include river tiles just outside the crop, because a river in the next
    # region may flow into this one (or the other way round).
    for wy in range(max(0, wy0 - 1), min(world.height, wy1 + 1)):
        for wx in range(max(0, wx0 - 1), min(world.width, wx1 + 1)):
            if not world.river[wy, wx]:
                continue
            y0, x0 = centre(wy, wx)
            plot(y0, x0)
            nxt = world.downstream(wy, wx)
            if nxt is None:
                continue
            ny, nx = nxt
            # Only draw the link if the water flows into a river, the sea or a lake.
            target_is_water = (not world.is_land()[ny, nx]) or world.lake[ny, nx]
            if world.river[ny, nx] or target_is_water:
                y1, x1 = centre(ny, nx)
                line(y0, x0, y1, x1)
    return river


def region_tile_info(world, region, rx, ry):
    """Describe one region tile for the side panel."""
    rx = int(np.clip(rx, 0, region.terrain.shape[1] - 1))
    ry = int(np.clip(ry, 0, region.terrain.shape[0] - 1))
    t = TERRAIN_TYPES[region.terrain[ry, rx]]
    c = int(region.continent[ry, rx])
    info = {
        "x": rx,
        "y": ry,
        "terrain": t["name"],
        "passable": t["passable"],
        "movement_cost": t["movement_cost"],
        "river": bool(region.river[ry, rx]),
        "continent": None,
        "kind": None,
    }
    if c >= 0:
        info["continent"] = world.continents[c]["name"]
        info["kind"] = world.continents[c]["kind"]
    return info


def generate_local(world, region, rx, ry):
    """Placeholder for the local (1 x 1) zoom level.

    Later steps will turn one region tile into a roguelike map with
    streets, dungeons, characters and combat. For now it just returns a
    description of the tile you are standing on.
    """
    info = region_tile_info(world, region, rx, ry)
    info["note"] = "Local view (1 x 1) coming in a later step."
    return info
