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

    # The first pass still uses the same random rolls as before. Two
    # neighbour votes then pull scattered cells into patches of 6+ tiles.
    terrain = _smooth_terrain_patches(terrain, passes=2, minimum=6)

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

    # The spawn rolls stay the same, then the nodes are packed into lumps
    # so stone and ore read as quarries rather than salt-and-pepper.
    resources = _cluster_resources(resources, terrain, home_x, home_y, clear)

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


def _smooth_terrain_patches(terrain, passes=2, minimum=6):
    """Turn salt-and-pepper terrain into lumps, without new random rolls.

    Each pass lets a lone cell join the terrain most of its neighbours
    already have. After that, leftover specks smaller than `minimum`
    tiles merge into the surrounding ground.
    """
    height = len(terrain)
    width = len(terrain[0]) if height else 0
    grid = [row[:] for row in terrain]
    for _ in range(passes):
        nxt = [row[:] for row in grid]
        for y in range(height):
            for x in range(width):
                counts = {}
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        if dx == 0 and dy == 0:
                            continue
                        nx, ny = x + dx, y + dy
                        if 0 <= nx < width and 0 <= ny < height:
                            kind = grid[ny][nx]
                            counts[kind] = counts.get(kind, 0) + 1
                if not counts:
                    continue
                best = max(counts, key=lambda kind: (counts[kind], kind))
                same = counts.get(grid[y][x], 0)
                # Only lone cells join a neighbour. A stricter vote ate whole
                # woods patches and changed how much the player could gather.
                if same <= 1 and counts[best] >= 5:
                    nxt[y][x] = best
        grid = nxt
    return _merge_small_patches(grid, minimum)


def _merge_small_patches(terrain, minimum):
    """Replace connected patches smaller than `minimum` with nearby terrain.

    One pass can leave a new speck behind, so the merge repeats until every
    patch is large enough or the map stops changing.
    """
    grid = [row[:] for row in terrain]
    for _ in range(8):
        grid, changed = _merge_small_patches_once(grid, minimum)
        if not changed:
            break
    return grid


def _merge_small_patches_once(terrain, minimum):
    """One pass of small-patch merging. Returns the grid and whether it changed."""
    height = len(terrain)
    width = len(terrain[0]) if height else 0
    grid = [row[:] for row in terrain]
    seen = [[False] * width for _ in range(height)]
    changed = False
    for y in range(height):
        for x in range(width):
            if seen[y][x]:
                continue
            kind = grid[y][x]
            cells = []
            stack = [(x, y)]
            seen[y][x] = True
            while stack:
                cx, cy = stack.pop()
                cells.append((cx, cy))
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < width and 0 <= ny < height and not seen[ny][nx]:
                        if grid[ny][nx] == kind:
                            seen[ny][nx] = True
                            stack.append((nx, ny))
            if len(cells) >= minimum:
                continue
            votes = {}
            for cx, cy in cells:
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < width and 0 <= ny < height and grid[ny][nx] != kind:
                        other = grid[ny][nx]
                        votes[other] = votes.get(other, 0) + 1
            if not votes:
                continue
            replacement = max(votes, key=lambda name: (votes[name], name))
            for cx, cy in cells:
                grid[cy][cx] = replacement
            changed = True
    return grid, changed


def _cluster_resources(resources, terrain, home_x, home_y, clear):
    """Pull isolated resource nodes next to a neighbour of the same kind.

    The node count stays the same, and a node only moves a short way, so
    gathering stays close to the old map while the sprites read as groups.
    """
    height = len(resources)
    width = len(resources[0]) if height else 0

    def free(x, y):
        if not (0 <= x < width and 0 <= y < height):
            return False
        if resources[y][x] is not None:
            return False
        if abs(x - home_x) <= clear and abs(y - home_y) <= clear:
            return False
        return terrain[y][x] not in BLOCKED

    def same_neighbour(x, y, kind):
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < width and 0 <= ny < height:
                node = resources[ny][nx]
                if node is not None and node["kind"] == kind:
                    return True
        return False

    for _ in range(4):
        moved = False
        for y in range(height):
            for x in range(width):
                node = resources[y][x]
                if node is None or same_neighbour(x, y, node["kind"]):
                    continue
                best = None
                best_dist = 99
                for ny in range(max(0, y - 3), min(height, y + 4)):
                    for nx in range(max(0, x - 3), min(width, x + 4)):
                        other = resources[ny][nx]
                        if other is None or other["kind"] != node["kind"]:
                            continue
                        dist = abs(nx - x) + abs(ny - y)
                        if 0 < dist < best_dist:
                            best = (nx, ny)
                            best_dist = dist
                if best is None:
                    continue
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    tx, ty = best[0] + dx, best[1] + dy
                    if free(tx, ty):
                        resources[ty][tx] = node
                        resources[y][x] = None
                        moved = True
                        break
        if not moved:
            break
    return resources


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
