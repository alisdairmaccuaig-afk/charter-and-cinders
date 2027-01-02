"""Build one 96 x 54 local map from a world tile and its settlement.

The land follows the world tile's terrain, with a little of the
neighbouring tiles mixed in, and a river if the world tile has one.
"""

from charter_and_cinders.slice.data import slice_config
from charter_and_cinders.world import TERRAIN_TYPES

# Terrain that cannot be walked. Matches the world map's blocked land.
BLOCKED = {
    "ocean",
    "lake",
    "mountainous_wasteland",
    "sandy_wasteland",
    "deep_jungle",
}


def terrain_id_at(world, x, y):
    """Terrain id of a world tile, clamped to the map."""
    x = max(0, min(world.width - 1, int(x)))
    y = max(0, min(world.height - 1, int(y)))
    return TERRAIN_TYPES[int(world.terrain[y, x])]["id"]


def generate_local_map(world, settlement, rng):
    """Return a dict with terrain, river, resources and the home tile.

    `rng` is a random.Random so the same seed always builds the same map.
    """
    cfg = slice_config()
    width = cfg["map_width"]
    height = cfg["map_height"]
    mix = cfg["mapgen"]["neighbour_mix_percent"]
    river_chance = cfg["mapgen"]["river_percent_if_world_river"]
    clear = cfg["mapgen"]["settlement_clear_radius"]
    charges = cfg["gathering"]["tile_charges"]
    spawn = cfg["gathering"]["spawn_percent"]
    terrain_resources = cfg["terrain_resources"]

    home_terrain = terrain_id_at(world, settlement.x, settlement.y)
    neighbours = []
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            neighbours.append(terrain_id_at(world, settlement.x + dx, settlement.y + dy))

    world_has_river = bool(world.river[settlement.y, settlement.x])
    terrain = []
    river = []
    resources = []
    for _ in range(height):
        terrain_row = []
        river_row = []
        resource_row = []
        for x in range(width):
            if rng.randrange(100) < mix:
                tile = rng.choice(neighbours)
            else:
                tile = home_terrain
            # Keep the home ground walkable even if a neighbour is water.
            if tile in BLOCKED:
                tile = home_terrain if home_terrain not in BLOCKED else "grassland"
            terrain_row.append(tile)
            on_river = world_has_river and rng.randrange(100) < river_chance
            # A thin river down the middle of wet maps, so the feature is visible.
            if world_has_river and abs(x - width // 2) <= 1 and rng.randrange(100) < 70:
                on_river = True
            river_row.append(on_river)
            resource_row.append(None)
        terrain.append(terrain_row)
        river.append(river_row)
        resources.append(resource_row)

    home_x = width // 2
    home_y = height // 2
    for y in range(height):
        for x in range(width):
            if abs(x - home_x) <= clear and abs(y - home_y) <= clear:
                river[y][x] = False
                if terrain[y][x] in BLOCKED:
                    terrain[y][x] = "grassland"
                continue
            kind = _resource_for_tile(terrain[y][x], river[y][x], terrain_resources, spawn, rng)
            if kind is not None:
                resources[y][x] = {"kind": kind, "charges": charges}

    enemies = _place_enemies(width, height, home_x, home_y, terrain, rng, cfg)
    return {
        "width": width,
        "height": height,
        "terrain": terrain,
        "river": river,
        "resources": resources,
        "enemies": enemies,
        "home_x": home_x,
        "home_y": home_y,
        "home_terrain": home_terrain,
    }


def _resource_for_tile(terrain, on_river, terrain_resources, spawn, rng):
    """Pick a resource that belongs on this tile, or None."""
    options = list(terrain_resources.get(terrain, []))
    if on_river:
        options.extend(terrain_resources.get("river", []))
    if not options:
        return None
    kind = rng.choice(options)
    chance = spawn.get(kind, 0)
    if rng.randrange(100) < chance:
        return kind
    return None


def _place_enemies(width, height, home_x, home_y, terrain, rng, cfg):
    """Scatter the three enemy kinds away from the settlement."""
    enemies = []
    min_dist = cfg["mapgen"]["enemy_min_distance"]
    next_id = 1
    for kind, count in cfg["enemy_counts"].items():
        placed = 0
        attempts = 0
        while placed < count and attempts < count * 80:
            attempts += 1
            x = rng.randrange(width)
            y = rng.randrange(height)
            if terrain[y][x] in BLOCKED:
                continue
            if abs(x - home_x) + abs(y - home_y) < min_dist:
                continue
            if any(e["x"] == x and e["y"] == y for e in enemies):
                continue
            stats = cfg["enemies"][kind]
            enemies.append({
                "id": next_id,
                "kind": kind,
                "x": x,
                "y": y,
                "hp": stats["hp"],
            })
            next_id += 1
            placed += 1
    return enemies


def is_passable(local_map, x, y):
    """True when the player or an enemy may stand on this tile."""
    if not (0 <= x < local_map["width"] and 0 <= y < local_map["height"]):
        return False
    return local_map["terrain"][y][x] not in BLOCKED
