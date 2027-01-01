"""World generation for Charter & Cinders (step 1).

The `World` class holds the whole world as grids of tiles:
  * terrain       - a terrain number for every tile (see data/terrain.json)
  * continent     - which continent a tile belongs to (0-6), or -1 for ocean
  * elevation     - how high the land is, 0 (sea level) to 1 (highest peaks)
  * temperature   - 0 (freezing) to 1 (hot)
  * moisture      - 0 (dry) to 1 (wet)
  * river         - True where a river flows
  * lake          - True where a lake lies (these tiles have the "lake" terrain)
  * flow_to       - for every tile, the tile number its water flows into
                    (y * width + x), or -1 for the sea and the map edge

Later steps (settlements, population, empires...) can add more grids and
lists to this same class.
"""

import heapq
import json
import os
from collections import deque
from importlib.resources import files

import numpy as np

from charter_and_cinders.noise import fractal_noise, stretch

# Size of the world map, in tiles.
WORLD_WIDTH = 400
WORLD_HEIGHT = 250

# Each region covers this many world tiles across and down...
WORLD_TILES_PER_REGION = 10
# ...and each world tile is split into this many region tiles across and down.
REGION_TILES_PER_WORLD_TILE = 10
# So a region is 10 x 10 = 100 region tiles on each side.
REGION_SIZE = WORLD_TILES_PER_REGION * REGION_TILES_PER_WORLD_TILE

DATA_DIR = str(files("charter_and_cinders").joinpath("data"))

# Elevation thresholds for high ground (0 = sea level, 1 = highest peaks).
HILLS_FROM = 0.66
MOUNTAINS_FROM = 0.80
WASTELAND_FROM = 0.90

# The 8 neighbours of a tile (up, down, left, right and diagonals).
NEIGHBOURS = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def load_terrain_types():
    """Read the terrain list from data/terrain.json."""
    with open(os.path.join(DATA_DIR, "terrain.json"), encoding="utf-8") as f:
        return json.load(f)["terrains"]


def load_continent_data():
    """Read the continent outlines and name pieces from data/continents.json."""
    with open(os.path.join(DATA_DIR, "continents.json"), encoding="utf-8") as f:
        return json.load(f)


TERRAIN_TYPES = load_terrain_types()
# Look up a terrain's number from its id, e.g. TERRAIN_INDEX["woods"] == 7.
TERRAIN_INDEX = {t["id"]: i for i, t in enumerate(TERRAIN_TYPES)}


def terrain_name(index):
    return TERRAIN_TYPES[int(index)]["name"]


# ---------------------------------------------------------------------------
# Terrain rules (shared by the world map and the region maps)
# ---------------------------------------------------------------------------

def classify_terrain(land, elevation, temperature, moisture, coast_distance,
                     river_near, farmland_allowed, rng):
    """Choose a terrain for every tile from its elevation, temperature and moisture.

    All inputs are arrays of the same shape. `coast_distance` is how many
    tiles away the sea is, and `river_near` marks tiles next to a river.
    Returns an array of terrain numbers.
    """
    T = TERRAIN_INDEX
    terrain = np.full(land.shape, T["ocean"], dtype=np.int16)

    def put(name, mask):
        terrain[land & mask] = T[name]

    high = elevation >= HILLS_FROM
    low = ~high

    # Start with grassland everywhere on land, then paint over it.
    put("grassland", np.ones_like(land))

    # --- Lowlands: decided by temperature and moisture ---
    put("woods", low & (moisture >= 0.55))
    put("steppe", low & (moisture < 0.36) & (temperature >= 0.30) & (temperature < 0.55))
    put("savannah", low & (moisture >= 0.30) & (moisture < 0.50) & (temperature >= 0.62))
    put("deep_jungle", low & (moisture >= 0.70) & (temperature >= 0.68))

    dry_hot = low & (temperature >= 0.62) & (moisture < 0.30)
    put("desert", dry_hot)
    put("coastal_desert", dry_hot & (coast_distance <= 3))
    put("sandy_wasteland", low & (temperature >= 0.66) & (moisture < 0.17) & (coast_distance > 3))

    # --- Cold lands ---
    put("taiga", low & (temperature < 0.36))
    put("polar", temperature < 0.17)

    # --- High ground ---
    put("hills", (elevation >= HILLS_FROM) & (elevation < MOUNTAINS_FROM))
    put("mountains", elevation >= MOUNTAINS_FROM)
    put("mountainous_wasteland", elevation >= WASTELAND_FROM)

    # --- Farmland: rare, on fertile grassland near rivers or the coast,
    #     and only on the developed continents. ---
    fertile = (
        land
        & (terrain == T["grassland"])
        & farmland_allowed
        & (river_near | (coast_distance <= 2))
        & (temperature >= 0.35)
    )
    # Smooth noise makes farmland appear in small fields rather than single dots.
    farmland_noise = fractal_noise(rng, land.shape[0], land.shape[1], cell_size=3, octaves=2)
    terrain[fertile & (farmland_noise > 0.56)] = T["farmland"]
    return terrain


# ---------------------------------------------------------------------------
# Small helper functions on grids
# ---------------------------------------------------------------------------

def distance_to(mask, limit=None):
    """For every tile, how many steps to the nearest True tile in `mask`.

    Steps can go in all 8 directions, so this is the "chessboard" distance.
    It works outwards one ring at a time using whole-array numpy operations,
    which is much faster than visiting tiles one by one in Python.
    If `limit` is given, tiles further away than `limit` keep the value 9999.
    """
    height, width = mask.shape
    far = 9999
    dist = np.where(mask, 0, far).astype(np.int32)
    max_steps = height + width if limit is None else limit
    for _ in range(max_steps):
        best = dist.copy()
        for dy, dx in NEIGHBOURS:
            # Look at the neighbour in direction (dy, dx) for every tile at once.
            shifted = np.full_like(dist, far)
            ys = slice(max(dy, 0), height + min(dy, 0))
            xs = slice(max(dx, 0), width + min(dx, 0))
            src_ys = slice(max(-dy, 0), height + min(-dy, 0))
            src_xs = slice(max(-dx, 0), width + min(-dx, 0))
            shifted[ys, xs] = dist[src_ys, src_xs]
            np.minimum(best, shifted + 1, out=best)
        if np.array_equal(best, dist):
            break  # nothing changed, so every tile has its final distance
        dist = best
    return dist


def nearest_land_terrain(terrain, land):
    """For every tile, the terrain of the nearest land tile (land tiles keep their own).

    Used by the region view so that new coastal land takes the terrain of the
    nearest land, for example polar land next to a polar coast.
    """
    height, width = land.shape
    source_y = np.where(land, np.arange(height)[:, None], -1).astype(np.int32)
    source_x = np.where(land, np.arange(width)[None, :], -1).astype(np.int32)
    # Spread the "nearest land tile" outwards, one ring at a time.
    while (source_y < 0).any() and land.any():
        changed = False
        for dy, dx in NEIGHBOURS:
            ys = slice(max(dy, 0), height + min(dy, 0))
            xs = slice(max(dx, 0), width + min(dx, 0))
            src_ys = slice(max(-dy, 0), height + min(-dy, 0))
            src_xs = slice(max(-dx, 0), width + min(-dx, 0))
            from_y = np.full_like(source_y, -1)
            from_x = np.full_like(source_x, -1)
            from_y[ys, xs] = source_y[src_ys, src_xs]
            from_x[ys, xs] = source_x[src_ys, src_xs]
            fill = (source_y < 0) & (from_y >= 0)
            if fill.any():
                source_y[fill] = from_y[fill]
                source_x[fill] = from_x[fill]
                changed = True
        if not changed:
            break
    result = terrain.copy()
    known = source_y >= 0
    result[known] = terrain[source_y[known], source_x[known]]
    return result


def find_landmasses(land):
    """Label connected groups of land tiles.

    Returns (labels, sizes): labels[y, x] is the landmass number (0 = none),
    and sizes[i] is the number of tiles in landmass i.
    """
    height, width = land.shape
    labels = np.zeros((height, width), dtype=np.int32)
    sizes = [0]
    for start_y, start_x in zip(*np.nonzero(land)):
        if labels[start_y, start_x] != 0:
            continue
        label = len(sizes)
        labels[start_y, start_x] = label
        size = 0
        queue = deque([(start_y, start_x)])
        while queue:
            y, x = queue.popleft()
            size += 1
            for dy, dx in NEIGHBOURS:
                ny, nx = y + dy, x + dx
                if (0 <= ny < height and 0 <= nx < width
                        and land[ny, nx] and labels[ny, nx] == 0):
                    labels[ny, nx] = label
                    queue.append((ny, nx))
        sizes.append(size)
    return labels, sizes


def dilate(mask):
    """Grow a True/False mask by one tile in every direction."""
    out = mask.copy()
    height, width = mask.shape
    for dy, dx in NEIGHBOURS:
        shifted = np.zeros_like(mask)
        ys = slice(max(dy, 0), height + min(dy, 0))
        xs = slice(max(dx, 0), width + min(dx, 0))
        src_ys = slice(max(-dy, 0), height + min(-dy, 0))
        src_xs = slice(max(-dx, 0), width + min(-dx, 0))
        shifted[ys, xs] = mask[src_ys, src_xs]
        out |= shifted
    return out


# ---------------------------------------------------------------------------
# The World class
# ---------------------------------------------------------------------------

class World:
    """A generated world: terrain, continents, climate and rivers."""

    def __init__(self, seed=0, width=WORLD_WIDTH, height=WORLD_HEIGHT):
        self.seed = int(seed)
        self.width = width
        self.height = height
        self.rng = np.random.default_rng(self.seed)
        self.continents = []  # list of dicts: id, name, kind ("developed"/"tribal")

        self.generate()

    # -- public helpers -----------------------------------------------------

    def is_land(self):
        """True on land tiles. Lakes count as water, not land."""
        return (self.terrain != TERRAIN_INDEX["ocean"]) & (self.terrain != TERRAIN_INDEX["lake"])

    def tile_info(self, x, y):
        """A dictionary describing one world tile (used by the side panel)."""
        x = int(np.clip(x, 0, self.width - 1))
        y = int(np.clip(y, 0, self.height - 1))
        t = TERRAIN_TYPES[self.terrain[y, x]]
        c = int(self.continent[y, x])
        info = {
            "x": x,
            "y": y,
            "terrain": t["name"],
            "passable": t["passable"],
            "movement_cost": t["movement_cost"],
            "river": bool(self.river[y, x]),
            "elevation": float(self.elevation[y, x]),
            "temperature": float(self.temperature[y, x]),
            "moisture": float(self.moisture[y, x]),
            "continent": None,
            "kind": None,
        }
        if c >= 0:
            info["continent"] = self.continents[c]["name"]
            info["kind"] = self.continents[c]["kind"]
        elif self.ocean_owner[y, x] >= 0:
            info["continent"] = self.continents[int(self.ocean_owner[y, x])]["name"] + " (waters)"
        return info

    def count_continents(self, min_size=150):
        """Count separate landmasses of at least `min_size` tiles."""
        _, sizes = find_landmasses(self.is_land())
        return sum(1 for s in sizes[1:] if s >= min_size)

    # -- generation ---------------------------------------------------------

    def generate(self):
        rng = self.rng
        h, w = self.height, self.width

        self._make_continents()
        land = self.continent >= 0

        # Elevation: higher inland, with noise for mountain ranges.
        inland = distance_to(~land).astype(float)
        inland_norm = np.clip(inland / 14.0, 0, 1)
        mountains = fractal_noise(rng, h, w, cell_size=w / 12, octaves=5)
        ridges = 1.0 - np.abs(2.0 * fractal_noise(rng, h, w, cell_size=w / 9, octaves=4) - 1.0)
        self.elevation = 0.30 * inland_norm + 0.40 * mountains + 0.30 * ridges
        self.elevation = np.where(land, self.elevation, 0.0)
        # Stretch land elevations to fill 0..1 so thresholds behave the same every seed.
        if land.any():
            land_elev = self.elevation[land]
            lo, hi = np.percentile(land_elev, 1), np.percentile(land_elev, 99.5)
            self.elevation = np.where(land, np.clip((self.elevation - lo) / (hi - lo), 0, 1), 0.0)

        # Temperature: hot at the equator (middle row), cold at the poles,
        # and colder on high ground.
        rows = np.arange(h)[:, None]
        latitude = np.abs(rows - (h - 1) / 2) / ((h - 1) / 2)  # 0 at equator, 1 at poles
        latitude = np.broadcast_to(latitude, (h, w))
        temp_noise = fractal_noise(rng, h, w, cell_size=w / 8, octaves=3) - 0.5
        self.temperature = 1.0 - latitude ** 1.3 + 0.12 * temp_noise - 0.30 * self.elevation
        self.temperature = np.clip(self.temperature, 0, 1)

        # Moisture: mostly noise, a bit drier far inland.
        wet = fractal_noise(rng, h, w, cell_size=w / 9, octaves=5)
        self.moisture = stretch(wet)
        coast_distance = distance_to(~land, limit=40)
        self.moisture = np.clip(self.moisture - 0.10 * np.clip(coast_distance / 25.0, 0, 1), 0, 1)
        # Stretch again so moisture always spans 0..1 and the terrain rules behave the same every seed.
        self.moisture = stretch(self.moisture)

        # Rivers run downhill from high ground to the sea.
        self.river = self._make_rivers(land)

        river_near = dilate(self.river)
        developed = np.zeros((h, w), dtype=bool)
        for c in self.continents:
            if c["kind"] == "developed":
                developed |= self.continent == c["id"]

        self.terrain = classify_terrain(
            land, self.elevation, self.temperature, self.moisture,
            coast_distance, river_near, developed, rng,
        )
        self._ensure_every_terrain(land, developed, coast_distance)
        # Lakes fill the dips that rivers run into.
        self.terrain[self.lake] = TERRAIN_INDEX["lake"]

    def _make_continents(self):
        """Draw the 7 continents from the outlines in data/continents.json."""
        rng = self.rng
        h, w = self.height, self.width
        data = load_continent_data()
        outlines = data["continents"]

        coast_noise = fractal_noise(rng, h, w, cell_size=w / 25, octaves=4) - 0.5
        big_noise = fractal_noise(rng, h, w, cell_size=w / 8, octaves=3) - 0.5

        ys = (np.arange(h)[:, None] + 0.5) / h
        xs = (np.arange(w)[None, :] + 0.5) / w

        self.continent = np.full((h, w), -1, dtype=np.int16)
        for cid, outline in enumerate(outlines):
            shape = np.zeros((h, w))
            for cx, cy, rx, ry in outline["blobs"]:
                # Slightly move and resize each blob so every seed looks different.
                cx = cx + rng.uniform(-0.012, 0.012)
                cy = cy + rng.uniform(-0.012, 0.012)
                rx = rx * rng.uniform(0.92, 1.08)
                ry = ry * rng.uniform(0.92, 1.08)
                blob = 1.0 - ((xs - cx) / rx) ** 2 - ((ys - cy) / ry) ** 2
                shape = np.maximum(shape, blob)

            left, top, right, bottom = outline["zone"]
            in_zone = (xs >= left) & (xs < right) & (ys >= top) & (ys < bottom)
            # Fade the land out near the edge of the zone, so coasts are never
            # cut off in a straight line along the zone border.
            edge = np.minimum(np.minimum(xs - left, right - xs) * 1.6, np.minimum(ys - top, bottom - ys) * 2.5)
            fade = np.clip(edge / 0.05, 0, 1)
            land = (shape + 1.1 * coast_noise + 0.5 * big_noise - 1.2 * (1 - fade) > 0.05) & in_zone
            self.continent[land] = cid

        self._clean_up_land(len(outlines))
        self._name_continents(outlines, data)

    def _clean_up_land(self, count):
        """Make sure each continent is one solid piece of land.

        Keeps only the largest piece of each continent, turns tiny lakes into
        land, and gives every sea tile the id of the nearest continent
        (stored in `ocean_owner`) so the side panel can name coastal waters.
        """
        land = self.continent >= 0
        labels, sizes = find_landmasses(land)
        for cid in range(count):
            mine = labels[self.continent == cid]
            if len(mine) == 0:
                continue
            counts = np.bincount(mine)
            biggest = int(np.argmax(counts))
            # Remove pieces of this continent that are not its main body.
            remove = (self.continent == cid) & (labels != biggest)
            self.continent[remove] = -1

        # Fill lakes (water areas completely surrounded by land) smaller than 40 tiles.
        water = self.continent < 0
        water_labels, water_sizes = find_landmasses(water)
        for label in range(1, len(water_sizes)):
            if water_sizes[label] >= 40:
                continue
            lake = water_labels == label
            touches_edge = lake[0].any() or lake[-1].any() or lake[:, 0].any() or lake[:, -1].any()
            if touches_edge:
                continue
            around = self.continent[dilate(lake) & ~lake]
            around = around[around >= 0]
            if len(around):
                self.continent[lake] = np.bincount(around).argmax()

        # Which continent is each sea tile closest to?
        self.ocean_owner = np.full(self.continent.shape, -1, dtype=np.int16)
        best = np.full(self.continent.shape, 9999, dtype=np.int32)
        for cid in range(count):
            d = distance_to(self.continent == cid, limit=60)
            closer = d < best
            best[closer] = d[closer]
            self.ocean_owner[closer] = cid
        self.ocean_owner[self.continent >= 0] = self.continent[self.continent >= 0]

    def _name_continents(self, outlines, data):
        """Give each continent a made-up name, and pick 3 developed continents."""
        rng = self.rng
        names = set()
        self.continents = []
        for cid, outline in enumerate(outlines):
            while True:
                name = (rng.choice(data["name_starts"]) + rng.choice(data["name_middles"])
                        + rng.choice(data["name_ends"]))
                if name not in names:
                    names.add(name)
                    break
            self.continents.append({
                "id": cid,
                "key": outline["key"],
                "based_on": outline["based_on"],
                "name": str(name),
                "kind": "tribal",
            })

        # Pick 3 developed continents, favouring those with a higher weight.
        weights = np.array([o["developed_weight"] for o in outlines], dtype=float)
        chosen = []
        for _ in range(3):
            chances = weights / weights.sum()
            pick = int(rng.choice(len(outlines), p=chances))
            chosen.append(pick)
            weights[pick] = 0
        for cid in chosen:
            self.continents[cid]["kind"] = "developed"

    def _fill_depressions(self, land):
        """Work out which way water flows from every land tile (priority-flood).

        Real height maps have dips with no way downhill, and the old rivers got
        stuck in them. This "priority-flood" method starts at the sea and the
        map edge and visits land tiles from lowest to highest, like water
        rising. Each tile remembers the tile it was reached from, which is the
        tile its water flows into (its "downstream" tile). Dips are treated as
        filled up to the level where they would spill over, so water always
        finds a way out.

        Returns (flow_to, lake):
          flow_to - tile number (y * width + x) of the downstream tile, -1 at outlets
          lake    - True on land tiles that sit inside a dip (they become lakes)
        """
        h, w = self.height, self.width
        elevation = self.elevation
        flow_to = np.full(h * w, -1, dtype=np.int32)
        visited = np.zeros((h, w), dtype=bool)
        lake = np.zeros((h, w), dtype=bool)
        queue = []
        order = 0  # tie-breaker so equal heights are handled in a fixed order

        # Outlets: every sea tile, and any land on the edge of the map.
        for y in range(h):
            for x in range(w):
                if not land[y, x] or y in (0, h - 1) or x in (0, w - 1):
                    visited[y, x] = True
                    heapq.heappush(queue, (float(elevation[y, x]), order, y, x))
                    order += 1

        while queue:
            height_here, _, y, x = heapq.heappop(queue)
            for dy, dx in NEIGHBOURS:
                ny, nx = y + dy, x + dx
                if not (0 <= ny < h and 0 <= nx < w) or visited[ny, nx]:
                    continue
                visited[ny, nx] = True
                neighbour_height = float(elevation[ny, nx])
                if neighbour_height < height_here:
                    # The neighbour is lower than the water level here, so it is
                    # inside a dip. Water fills the dip up to this level.
                    neighbour_height = height_here
                    lake[ny, nx] = land[ny, nx]
                # Water on the neighbour flows back towards the tile we came from.
                flow_to[ny * w + nx] = y * w + x
                heapq.heappush(queue, (neighbour_height, order, ny, nx))
                order += 1
        return flow_to, lake

    def downstream(self, y, x):
        """The tile (y, x) that water on tile (y, x) flows into, or None at the sea."""
        target = int(self.flow_to[y * self.width + x])
        if target < 0:
            return None
        return divmod(target, self.width)

    def _make_rivers(self, land):
        """Trace rivers from high ground downhill until they reach the sea or a lake.

        Because every land tile has a downstream tile (see _fill_depressions),
        every river ends in the sea, in a lake, or by joining another river.
        """
        rng = self.rng
        h, w = self.height, self.width
        river = np.zeros((h, w), dtype=bool)
        self.flow_to, self.lake = self._fill_depressions(land)
        self.lake &= ~self._tiny_lakes(self.lake)
        if not land.any():
            return river

        # River sources: high land tiles, picked at random.
        candidates = np.argwhere(land & ~self.lake & (self.elevation > MOUNTAINS_FROM - 0.05))
        if len(candidates) == 0:
            return river
        rng.shuffle(candidates)
        sources = candidates[: min(len(candidates), 70)]

        for sy, sx in sources:
            y, x = int(sy), int(sx)
            path = []
            visited = set()
            while True:
                if not land[y, x] or self.lake[y, x]:
                    break  # reached the sea or a lake
                if (y, x) in visited:
                    break
                visited.add((y, x))
                if river[y, x] and path:
                    break  # joined an existing river
                path.append((y, x))
                nxt = self.downstream(y, x)
                if nxt is None:
                    break  # reached the edge of the map
                y, x = nxt

            if len(path) >= 6:
                for py, px in path:
                    river[py, px] = True
        river &= land & ~self.lake
        return river

    def _tiny_lakes(self, lake):
        """Lakes smaller than 3 tiles are just left as ordinary land."""
        labels, sizes = find_landmasses(lake)
        tiny = np.zeros_like(lake)
        for label in range(1, len(sizes)):
            if sizes[label] < 3:
                tiny |= labels == label
        return tiny

    def _ensure_every_terrain(self, land, developed, coast_distance):
        """Safety net: if a terrain type is missing, add a small patch of it.

        The normal rules almost always produce every terrain, but this keeps
        every seed complete.
        """
        T = TERRAIN_INDEX
        h, w = self.height, self.width
        rows = np.broadcast_to(np.arange(h)[:, None], (h, w))

        def missing(name):
            return not np.any(self.terrain == T[name])

        def patch(name, candidates, size=12):
            spots = np.argwhere(candidates)
            if len(spots) == 0:
                return
            cy, cx = spots[len(spots) // 2]
            for y, x in spots:
                if (y - cy) ** 2 + (x - cx) ** 2 <= size:
                    if candidates[y, x]:
                        self.terrain[y, x] = T[name]

        low_land = land & (self.elevation < HILLS_FROM)
        if missing("polar"):
            patch("polar", low_land & (rows > h * 0.85))
        if missing("taiga"):
            patch("taiga", low_land & (rows < h * 0.2))
        if missing("sandy_wasteland"):
            patch("sandy_wasteland", low_land & (coast_distance > 3) & (np.abs(rows - h / 2) < h * 0.15), 6)
        if missing("coastal_desert"):
            patch("coastal_desert", low_land & (coast_distance <= 3) & (np.abs(rows - h / 2) < h * 0.2), 6)
        if missing("desert"):
            patch("desert", low_land & (np.abs(rows - h / 2) < h * 0.2))
        if missing("deep_jungle"):
            patch("deep_jungle", low_land & (np.abs(rows - h / 2) < h * 0.12))
        if missing("savannah"):
            patch("savannah", low_land & (np.abs(rows - h / 2) < h * 0.25))
        if missing("steppe"):
            patch("steppe", low_land)
        if missing("woods"):
            patch("woods", low_land)
        if missing("grassland"):
            patch("grassland", low_land)
        if missing("hills"):
            patch("hills", land & (self.elevation >= 0.5))
        if missing("mountains"):
            patch("mountains", land & (self.elevation >= 0.6))
        if missing("mountainous_wasteland"):
            spots = np.argwhere(land)
            if len(spots):
                top = spots[np.argmax(self.elevation[land])]
                self.terrain[top[0], top[1]] = T["mountainous_wasteland"]
        if missing("farmland"):
            patch("farmland", (self.terrain == T["grassland"]) & developed, 4)
