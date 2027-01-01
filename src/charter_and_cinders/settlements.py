"""Settlements for Charter & Cinders (step 2).

Places hamlets, villages, towns, cities and capitals on the world map.
Everything is worked out from the world seed, so the same seed always
gives exactly the same settlements.

Tier details (population thresholds, map symbols, colours and buildings)
live in data/settlements.json, so they can be changed without editing code.
"""

import json
import os
from dataclasses import dataclass, field

import numpy as np

from charter_and_cinders.world import DATA_DIR, TERRAIN_INDEX, TERRAIN_TYPES, dilate


def load_json(filename):
    """Read one of the JSON data files in the data/ folder."""
    with open(os.path.join(DATA_DIR, filename), encoding="utf-8") as f:
        return json.load(f)


SETTLEMENT_DATA = load_json("settlements.json")
TIERS = SETTLEMENT_DATA["tiers"]
TIER_IDS = [t["id"] for t in TIERS]
TIER_BY_ID = {t["id"]: t for t in TIERS}
MINIMUM_SPACING = SETTLEMENT_DATA["minimum_spacing"]
BUILDINGS = {b["id"]: b for b in load_json("buildings.json")["buildings"]}
NAME_DATA = load_json("names.json")

# How good each terrain is for a settlement (0 = impossible).
TERRAIN_SUITABILITY = {
    "farmland": 1.0,
    "grassland": 0.85,
    "woods": 0.6,
    "savannah": 0.55,
    "steppe": 0.45,
    "hills": 0.72,
    "taiga": 0.35,
    "coastal_desert": 0.25,
    "desert": 0.15,
    "mountains": 0.55,
    "polar": 0.12,
    # Water and the impassable wastelands can never hold a settlement.
    "ocean": 0.0,
    "lake": 0.0,
    "mountainous_wasteland": 0.0,
    "sandy_wasteland": 0.0,
    "deep_jungle": 0.0,
}

# Bonuses for being next to water.
RIVER_BONUS = 0.25
COAST_BONUS = 0.2
LAKE_BONUS = 0.15

# How many settlements each continent gets, per 1000 land tiles, and the
# spacing kept between them. Developed continents are denser.
DENSITY = {"developed": 6.0, "tribal": 2.5}
SPACING = {"developed": MINIMUM_SPACING, "tribal": MINIMUM_SPACING + 2}
MIN_SETTLEMENTS = 4  # every continent gets at least this many, if it has room


@dataclass
class Settlement:
    """One settlement on the world map."""

    id: int
    name: str
    x: int                      # world tile
    y: int
    continent: int              # continent id
    tier: str                   # "hamlet", "village", "town", "city" or "capital"
    buildings: list = field(default_factory=list)
    groups: list = field(default_factory=list)   # PopGroup objects (see population.py)
    food_produced: float = 0.0
    food_eaten: float = 0.0
    food_imported: float = 0.0
    food_exported: float = 0.0
    goods_produced: float = 0.0
    carrying_capacity: float = 0.0
    capacity_bonus: float = 0.0  # later raised by roads, canals and land reclamation
    surroundings: dict = field(default_factory=dict)  # nearby terrain, as fractions

    @property
    def population(self):
        return sum(g.size for g in self.groups)

    @property
    def food_balance(self):
        """Food available minus food eaten last month (positive = surplus).

        Includes food bought with goods and food traded with neighbours.
        """
        return (self.food_produced + self.food_imported - self.food_exported) - self.food_eaten

    @property
    def happiness(self):
        """Average happiness of the people here, weighted by group size."""
        total = self.population
        if total <= 0:
            return 0.0
        return sum(g.happiness * g.size for g in self.groups) / total

    @property
    def tier_name(self):
        return TIER_BY_ID[self.tier]["name"]


def tier_for_population(population):
    """The tier a settlement of this size belongs to (never returns 'capital')."""
    tier = "hamlet"
    for t in TIERS:
        if t["id"] == "capital":
            continue
        if population >= t["min_population"]:
            tier = t["id"]
    return tier


def buildings_for_tier(tier):
    return list(TIER_BY_ID[tier]["buildings"])


# ---------------------------------------------------------------------------
# Suitability
# ---------------------------------------------------------------------------

def suitability_map(world):
    """Score every world tile for how good it is for a settlement (0 = impossible)."""
    scores_by_terrain = np.array(
        [TERRAIN_SUITABILITY.get(t["id"], 0.0) for t in TERRAIN_TYPES], dtype=float
    )
    score = scores_by_terrain[world.terrain]

    land = world.is_land()
    ocean = world.terrain == TERRAIN_INDEX["ocean"]
    lake = world.terrain == TERRAIN_INDEX["lake"]
    near_river = world.river | dilate(world.river)
    near_coast = dilate(ocean)
    near_lake = dilate(lake)

    score = score + RIVER_BONUS * (near_river & land)
    score = score + COAST_BONUS * (near_coast & land)
    score = score + LAKE_BONUS * (near_lake & land)
    score[~land] = 0.0
    score[world.continent < 0] = 0.0
    return score


def surroundings_of(world, x, y, radius=3):
    """Describe the land around a tile, as fractions used by population and food.

    Returns a dict with one entry per terrain id (the fraction of nearby land
    of that terrain), plus:
      "coast", "river", "lake" - 1 if that kind of water is nearby, else 0
      "terrain"               - the terrain id of the tile itself
      "kind"                  - "developed" or "tribal" (the continent)
    """
    y0, y1 = max(0, y - radius), min(world.height, y + radius + 1)
    x0, x1 = max(0, x - radius), min(world.width, x + radius + 1)
    terrain = world.terrain[y0:y1, x0:x1]
    rivers = world.river[y0:y1, x0:x1]
    land = world.is_land()[y0:y1, x0:x1]
    land_count = max(1, int(land.sum()))

    result = {}
    for i, t in enumerate(TERRAIN_TYPES):
        result[t["id"]] = float(((terrain == i) & land).sum()) / land_count
    result["coast"] = 1.0 if (terrain == TERRAIN_INDEX["ocean"]).any() else 0.0
    result["lake"] = 1.0 if (terrain == TERRAIN_INDEX["lake"]).any() else 0.0
    result["river"] = 1.0 if rivers.any() else 0.0
    result["terrain"] = TERRAIN_TYPES[int(world.terrain[y, x])]["id"]
    cid = int(world.continent[y, x])
    result["kind"] = world.continents[cid]["kind"] if cid >= 0 else "tribal"
    return result


# ---------------------------------------------------------------------------
# Names
# ---------------------------------------------------------------------------

def make_name(rng, used):
    """Make a settlement name from syllables, different from every name in `used`."""
    for _ in range(200):
        name = (rng.choice(NAME_DATA["starts"]) + rng.choice(NAME_DATA["middles"])
                + rng.choice(NAME_DATA["ends"]))
        if name not in used:
            used.add(name)
            return str(name)
    # Very unlikely: fall back to adding a number.
    name = f"Newstead {len(used) + 1}"
    used.add(name)
    return name


# ---------------------------------------------------------------------------
# Placement
# ---------------------------------------------------------------------------

def _too_close(y, x, placed, spacing):
    for py, px in placed:
        if max(abs(py - y), abs(px - x)) < spacing:
            return True
    return False


def place_settlements(world):
    """Place settlements on `world` and return a list of Settlement objects.

    Uses its own random generator, seeded from the world seed, so it never
    changes the world map itself.
    """
    rng = np.random.default_rng([world.seed, 2])  # "2" marks step 2
    score = suitability_map(world)
    settlements = []
    used_names = set()

    for c in world.continents:
        kind = c["kind"]
        mine = (world.continent == c["id"]) & (score > 0)
        land_tiles = int((world.continent == c["id"]).sum())
        target = int(round(land_tiles / 1000.0 * DENSITY[kind]))
        target = max(MIN_SETTLEMENTS, target)

        ys, xs = np.nonzero(mine)
        if len(ys) == 0:
            continue
        # Best tiles first. A tiny random nudge breaks ties differently per seed.
        order = np.argsort(-(score[ys, xs] + rng.uniform(0, 0.05, len(ys))), kind="stable")

        placed = []
        spacing = SPACING[kind]
        for i in order:
            if len(placed) >= target:
                break
            y, x = int(ys[i]), int(xs[i])
            if not _too_close(y, x, placed, spacing):
                placed.append((y, x))

        # If spacing left too few, try again with the smallest allowed spacing.
        if len(placed) < MIN_SETTLEMENTS and spacing > MINIMUM_SPACING:
            for i in order:
                if len(placed) >= MIN_SETTLEMENTS:
                    break
                y, x = int(ys[i]), int(xs[i])
                if (y, x) not in placed and not _too_close(y, x, placed, MINIMUM_SPACING):
                    placed.append((y, x))

        # Extra dwarf holds on hills and mountains, so high ground is lived in
        # even when farmland still wins most of the ordinary sites.
        placed = _add_dwarf_holds(world, c["id"], score, placed, rng)

        tiers = _choose_tiers(kind, len(placed), rng)
        # Large tiers go to the better-fed sites. Hills can hold a town, but
        # capitals and cities stay on farmland and grassland when those exist.
        placed, tiers = _assign_tiers_by_land(world, placed, tiers)
        for (y, x), tier in zip(placed, tiers):
            s = Settlement(
                id=len(settlements),
                name=make_name(rng, used_names),
                x=x,
                y=y,
                continent=c["id"],
                tier=tier,
                buildings=buildings_for_tier(tier),
            )
            s.surroundings = surroundings_of(world, x, y)
            settlements.append(s)

    # Fill each settlement with population groups.
    from charter_and_cinders.population import populate_settlements
    populate_settlements(world, settlements, rng)
    return settlements


def _add_dwarf_holds(world, continent_id, score, placed, rng):
    """Place a few extra mining settlements on hills and mountains.

    Holds keep the usual spacing. They are hamlets or villages later, because
    they are added after the best farmland sites have already been chosen.
    """
    hills = world.terrain == TERRAIN_INDEX["hills"]
    mountains = world.terrain == TERRAIN_INDEX["mountains"]
    high = (world.continent == continent_id) & (hills | mountains) & (score > 0)
    ys, xs = np.nonzero(high)
    if len(ys) == 0:
        return placed
    already = sum(
        1 for y, x in placed
        if world.terrain[y, x] in (TERRAIN_INDEX["hills"], TERRAIN_INDEX["mountains"])
    )
    # Two holds per continent, plus one more when the high ground is wide.
    wanted = 2 + int((hills | mountains)[world.continent == continent_id].sum() >= 400)
    need = max(0, wanted - already)
    if need <= 0:
        return placed
    order = np.argsort(-(score[ys, xs] + rng.uniform(0, 0.05, len(ys))), kind="stable")
    extra = list(placed)
    added = 0
    for i in order:
        if added >= need:
            break
        y, x = int(ys[i]), int(xs[i])
        if (y, x) in extra:
            continue
        if not _too_close(y, x, extra, MINIMUM_SPACING):
            extra.append((y, x))
            added += 1
    return extra


def _assign_tiers_by_land(world, placed, tiers):
    """Give the largest tiers to the most farmable sites.

    Hills and mountains still receive settlements, but a capital or city on
    cold high ground tends to starve. Those large tiers prefer farmland and
    grassland, then other lowlands, then high ground.
    """
    def land_rank(yx):
        y, x = yx
        terrain = int(world.terrain[y, x])
        if terrain == TERRAIN_INDEX["farmland"]:
            return 0
        if terrain == TERRAIN_INDEX["grassland"]:
            return 1
        if terrain in (TERRAIN_INDEX["hills"], TERRAIN_INDEX["mountains"]):
            return 3
        return 2

    ranked = sorted(placed, key=land_rank)
    return ranked, tiers


def _choose_tiers(kind, count, rng):
    """Pick a tier for each settlement of a continent, best sites first.

    Developed continents get 1 or 2 capitals, then some cities and towns.
    Tribal continents are mostly hamlets and villages, with at most one town.
    """
    if kind == "developed":
        capitals = 2 if count >= 20 and rng.random() < 0.5 else 1
        capitals = min(capitals, count)
        cities = max(1, int(round(count * 0.08))) if count >= 6 else 0
        towns = int(round(count * 0.2))
        villages = int(round(count * 0.35))
        tiers = (["capital"] * capitals + ["city"] * cities + ["town"] * towns
                 + ["village"] * villages)
    else:
        towns = 1 if count >= 6 else 0
        villages = int(round(count * 0.4))
        tiers = ["town"] * towns + ["village"] * villages
    tiers = tiers[:count]
    tiers += ["hamlet"] * (count - len(tiers))
    return tiers


def settlement_at(settlements, x, y):
    """The settlement on world tile (x, y), or None."""
    for s in settlements:
        if s.x == x and s.y == y:
            return s
    return None
