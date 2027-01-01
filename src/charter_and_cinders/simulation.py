"""The monthly simulation for Charter & Cinders (step 2).

Each month, every settlement:
  1. produces food from farmers, fishermen and hunters, shaped by the land
     and by whether the local races are at home there,
  2. produces goods (ore, stone, timber) that can be swapped for food,
  3. trades spare food with hungry neighbours, mainly along rivers,
  4. lets hungry people move to a nearby settlement that still has food,
  5. grows if there is a surplus and room under the carrying capacity, or
     shrinks if there is still a shortage,
  6. slowly changes professions towards what the settlement needs,
  7. moves up or down a tier if it crosses a population threshold.

Carrying capacity comes from the surrounding land. Later steps can raise a
settlement's `capacity_bonus` with roads, canals and land reclamation.
Most tunables live in data/simulation.json.
"""

from charter_and_cinders.population import (
    FOOD_PROFESSIONS,
    RACE_BY_ID,
    SIMULATION_DATA,
    PopGroup,
    merge_groups,
    profession_demand,
)
from charter_and_cinders.settlements import (
    BUILDINGS,
    TIER_BY_ID,
    TIER_IDS,
    buildings_for_tier,
    load_json,
    place_settlements,
    tier_for_population,
)
from charter_and_cinders.world import World

MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July",
               "August", "September", "October", "November", "December"]
START_YEAR = 1000

# Keep a local copy of the data file so the rest of the module can read it easily.
SIM = SIMULATION_DATA if SIMULATION_DATA else load_json("simulation.json")
FOOD_PER_PERSON = SIM["food_per_person"]
FOOD_PER_WORKER = SIM["food_per_worker"]
GOODS_PER_WORKER = SIM["goods_per_worker"]
QUALITY = SIM["food_quality"]
CAPACITY = SIM["capacity"]
TRADE = SIM["trade"]
MIGRATION = SIM["migration"]

MAX_GROWTH = SIM["max_monthly_growth"]
MAX_DECLINE = SIM["max_monthly_decline"]
DECLINE_FROM_SHORTAGE = SIM["decline_from_shortage"]
CHANGE_SPEED = SIM["change_speed"]
HUNGRY_CHANGE_SPEED = SIM["hungry_change_speed"]
SMALLEST_GROUP = SIM["smallest_group"]


def food_quality(settlement):
    """How well each food profession does around this settlement (0 to 1).

    Polar and coastal land lean on fishing and hunting. Farming is weaker
    in the cold, but it is no longer the only way a place can eat.
    """
    a = settlement.surroundings
    q = QUALITY
    farm = (q["farm_base"]
            + q["farm_farmland"] * a.get("farmland", 0)
            + q["farm_grassland"] * a.get("grassland", 0)
            + q["farm_savannah"] * a.get("savannah", 0))
    water = (q["fish_base"]
             + q["fish_coast"] * a.get("coast", 0)
             + q["fish_river"] * a.get("river", 0)
             + q["fish_lake"] * a.get("lake", 0))
    game = (q["hunt_base"]
            + q["hunt_woods"] * a.get("woods", 0)
            + q["hunt_taiga"] * a.get("taiga", 0)
            + q["hunt_polar"] * a.get("polar", 0)
            + q["hunt_open"] * (a.get("savannah", 0) + a.get("steppe", 0))
            + q["hunt_hills"] * a.get("hills", 0)
            + q["hunt_mountains"] * a.get("mountains", 0)
            + q["hunt_coast"] * a.get("coast", 0))
    harsh = (q["farm_harsh_polar"] * a.get("polar", 0)
             + q["farm_harsh_desert"] * a.get("desert", 0)
             + q["farm_harsh_mountains"] * a.get("mountains", 0))
    farm *= 1.0 - min(0.7, harsh)
    if a.get("polar", 0) >= 0.2 and (a.get("coast") or a.get("river") or a.get("lake")):
        water = min(1.0, water + q["fish_polar_bonus"])
    return {
        "farming": min(1.0, max(0.05, farm)),
        "fisherman": min(1.0, max(0.05, water)),
        "hunter": min(1.0, max(0.08, game)),
    }


def race_land_factor(race_id, settlement):
    """How well a race works this settlement's land (around 1.0 at home)."""
    race = RACE_BY_ID[race_id]
    around = settlement.surroundings
    home = race.get("home_terrain", [])
    fit = sum(around.get(terrain, 0.0) for terrain in home)
    if fit >= 0.28:
        factor = SIM["home_terrain_bonus"]
    else:
        factor = SIM["away_terrain_factor"] + (SIM["home_terrain_bonus"] - SIM["away_terrain_factor"]) * (fit / 0.28)
    cold = around.get("polar", 0.0) + around.get("taiga", 0.0)
    if race.get("cold_adapted") and cold >= 0.25:
        factor = max(factor, SIM["cold_adapted_bonus"])
    # Dwarves get no penalty in hills and mountains.
    if race_id == "dwarf" and (around.get("hills", 0) + around.get("mountains", 0)) >= 0.25:
        factor = max(factor, 1.0)
    return factor


def carrying_capacity(settlement):
    """How many people the surrounding land can support.

    The figure is based on nearby terrain and water. `capacity_bonus` is
    left at 0 for now so later roads, canals and reclamation can raise it.
    """
    a = settlement.surroundings
    cap = CAPACITY
    land = cap["base"]
    for terrain in ("farmland", "grassland", "savannah", "steppe", "woods",
                    "taiga", "hills", "mountains", "polar", "desert",
                    "coastal_desert"):
        land += cap[terrain] * a.get(terrain, 0.0)
    land += cap["coast"] * a.get("coast", 0.0)
    land += cap["river"] * a.get("river", 0.0)
    land += cap["lake"] * a.get("lake", 0.0)
    if a.get("kind") == "tribal":
        land *= cap["tribal_factor"]
    return max(80.0, land * (1.0 + settlement.capacity_bonus))


def goods_quality(settlement, profession):
    """How well a goods profession does on the nearby land (0 to 1)."""
    a = settlement.surroundings
    if profession in ("miner", "mason"):
        return min(1.0, 0.2 + 0.9 * a.get("hills", 0) + 1.0 * a.get("mountains", 0))
    if profession == "lumberjack":
        return min(1.0, 0.15 + 0.9 * (a.get("woods", 0) + a.get("taiga", 0)))
    if profession in ("smithing", "craftsman"):
        workshop = 0.35 if "workshop" in settlement.buildings else 0.1
        return min(1.0, workshop + 0.3 * (a.get("hills", 0) + a.get("mountains", 0)))
    return 0.2


def _move_towards(value, target, speed):
    return value + (target - value) * speed


def _clamp(value, low=0.0, high=100.0):
    return max(low, min(high, value))


def _distance(a, b):
    return ((a.x - b.x) ** 2 + (a.y - b.y) ** 2) ** 0.5


class Simulation:
    """A world with settlements and population, and a date."""

    def __init__(self, seed=42):
        self.world = World(seed)
        self.settlements = place_settlements(self.world)
        self.year = START_YEAR
        self.month = 1
        self.months_passed = 0
        self.tier_changes = []  # (month number, settlement name, old tier, new tier)
        self.by_id = {s.id: s for s in self.settlements}
        self._refresh_capacity()
        self.neighbours = self._build_neighbours()
        # Work out the starting food balance so the panel shows it straight away.
        for s in self.settlements:
            self._produce(s)

    @property
    def seed(self):
        return self.world.seed

    @property
    def date_text(self):
        return f"{MONTH_NAMES[self.month - 1]} {self.year}"

    def _refresh_capacity(self):
        """Recompute carrying capacity. Later steps may change capacity_bonus."""
        for s in self.settlements:
            s.carrying_capacity = carrying_capacity(s)

    def _build_neighbours(self):
        """Nearby settlements on the same continent, tagged as river or local links.

        River links reach further. Roads are not in the game yet; when they
        are added they can reuse the river range.
        """
        neighbours = {s.id: [] for s in self.settlements}
        river_range = TRADE["river_range"]
        local_range = TRADE["local_range"]
        for i, a in enumerate(self.settlements):
            for b in self.settlements[i + 1:]:
                if a.continent != b.continent:
                    continue
                dist = _distance(a, b)
                river_link = (a.surroundings.get("river") and b.surroundings.get("river")
                              and dist <= river_range)
                local_link = dist <= local_range
                if not river_link and not local_link:
                    continue
                kind = "river" if river_link else "local"
                neighbours[a.id].append((b.id, kind, dist))
                neighbours[b.id].append((a.id, kind, dist))
        for sid in neighbours:
            neighbours[sid].sort(key=lambda item: (item[2], item[0]))
        return neighbours

    # -- food and goods -----------------------------------------------------

    def _produce(self, s):
        """Work out food, goods and mouths in a settlement this month."""
        quality = food_quality(s)
        produced = 0.0
        goods = 0.0
        for g in s.groups:
            effort = 0.6 + 0.4 * (g.health / 100.0)
            land = race_land_factor(g.race, s)
            if g.profession in FOOD_PER_WORKER:
                produced += (g.size * FOOD_PER_WORKER[g.profession]
                             * quality[g.profession] * effort * land)
            if g.profession in GOODS_PER_WORKER:
                bonus = SIM["dwarf_goods_bonus"] if g.race == "dwarf" else 1.0
                goods += (g.size * GOODS_PER_WORKER[g.profession]
                          * goods_quality(s, g.profession) * effort * bonus)
        # Goods are swapped for food with the wider countryside.
        produced += goods * SIM["goods_food_value"]
        s.goods_produced = goods
        s.food_produced = produced
        s.food_imported = 0.0
        s.food_exported = 0.0
        s.food_eaten = s.population * FOOD_PER_PERSON
        return produced

    def _available_food(self, s):
        return s.food_produced + s.food_imported - s.food_exported

    def _trade_food(self):
        """Send spare food from surplus settlements to hungry neighbours."""
        # Hungriest first, then by id so the result is always the same.
        order = sorted(
            self.settlements,
            key=lambda s: (self._available_food(s) - s.food_eaten, s.id),
        )
        keep = TRADE["keep_surplus"]
        for hungry in order:
            deficit = hungry.food_eaten - self._available_food(hungry)
            if deficit <= 0:
                continue
            partners = sorted(
                self.neighbours[hungry.id],
                key=lambda item: (
                    -(self._available_food(self.by_id[item[0]]) - self.by_id[item[0]].food_eaten),
                    item[2],
                    item[0],
                ),
            )
            for nid, kind, _dist in partners:
                donor = self.by_id[nid]
                surplus = self._available_food(donor) - donor.food_eaten
                spare = surplus * (1.0 - keep)
                if spare <= 0:
                    continue
                efficiency = (TRADE["river_efficiency"] if kind == "river"
                              else TRADE["local_efficiency"])
                send = min(deficit, spare * efficiency)
                if send <= 0:
                    continue
                donor.food_exported += send
                hungry.food_imported += send
                deficit -= send
                if deficit <= 0:
                    break

    def _migrate(self):
        """Hungry people move to a nearby settlement that still has food and room."""
        threshold = MIGRATION["hunger_threshold"]
        max_share = MIGRATION["max_share"]
        reach = MIGRATION["range"]
        for s in self.settlements:
            if s.food_eaten <= 0:
                continue
            ratio = self._available_food(s) / s.food_eaten
            if ratio >= threshold:
                continue
            hunger = threshold - ratio
            wanted = s.population * min(max_share, max_share * hunger / threshold)
            if wanted < 1:
                continue
            destinations = []
            for nid, _kind, dist in self.neighbours[s.id]:
                if dist > reach:
                    continue
                other = self.by_id[nid]
                if other.food_eaten <= 0:
                    continue
                other_ratio = self._available_food(other) / other.food_eaten
                spare_room = other.carrying_capacity - other.population
                if other_ratio >= 1.0 and spare_room > 10:
                    destinations.append((other_ratio, spare_room, -dist, other))
            if not destinations:
                continue
            destinations.sort(key=lambda item: (-item[0], -item[1], item[2], item[3].id))
            dest = destinations[0][3]
            room = max(0.0, dest.carrying_capacity - dest.population)
            movers = min(wanted, room, s.population * max_share)
            if movers < 1:
                continue
            self._move_people(s, dest, movers)
            # The people who left no longer eat here; the newcomers eat there.
            s.food_eaten = s.population * FOOD_PER_PERSON
            dest.food_eaten = dest.population * FOOD_PER_PERSON

    def _move_people(self, source, dest, count):
        """Move a share of every group from one settlement to another."""
        if source.population <= 0 or count <= 0:
            return
        share = min(1.0, count / source.population)
        moving = []
        for g in source.groups:
            n = g.size * share
            g.size -= n
            if n <= 0:
                continue
            moving.append(PopGroup(
                race=g.race, subrace=g.subrace, profession=g.profession,
                social_class=g.social_class, size=n, wealth=g.wealth,
                happiness=g.happiness, faith=g.faith, health=g.health,
            ))
        source.groups = [g for g in source.groups if g.size >= SMALLEST_GROUP]
        dest.groups = merge_groups(dest.groups + moving)

    # -- one month ----------------------------------------------------------

    def step(self):
        """Advance the simulation by one month."""
        self._refresh_capacity()
        for s in self.settlements:
            self._produce(s)
        self._trade_food()
        self._migrate()
        for s in self.settlements:
            self._step_settlement(s)
        self.months_passed += 1
        self.month += 1
        if self.month > 12:
            self.month = 1
            self.year += 1

    def run(self, months):
        for _ in range(months):
            self.step()

    def _step_settlement(self, s):
        if s.food_eaten <= 0:
            s.food_eaten = s.population * FOOD_PER_PERSON
        if s.food_eaten <= 0:
            return
        ratio = self._available_food(s) / s.food_eaten  # 1.0 = exactly enough
        capacity = max(1.0, s.carrying_capacity)
        fill = s.population / capacity

        if ratio >= 1.0:
            # Growth slows as the settlement fills its land, and stops at capacity.
            room = max(0.0, 1.0 - fill)
            growth = MAX_GROWTH * room
        else:
            growth = max(-MAX_DECLINE, (ratio - 1.0) * DECLINE_FROM_SHORTAGE)
            # A crowded hungry place shrinks a little faster.
            if fill > 1.0:
                growth = max(-MAX_DECLINE, growth - 0.001 * (fill - 1.0))

        building_bonus = sum(BUILDINGS[b]["happiness_bonus"] for b in s.buildings if b in BUILDINGS)
        target_happiness = _clamp(55 + (ratio - 1.0) * 40 + building_bonus, 5, 95)
        target_health = _clamp(75 + (ratio - 1.0) * 50, 10, 95)

        for g in s.groups:
            # Happy, healthy groups grow a little faster, still inside the monthly cap.
            factor = 0.5 + 0.5 * (g.happiness / 100.0) + 0.25 * (g.health / 100.0 - 0.7)
            change = growth * max(0.2, min(1.15, factor)) if growth > 0 else growth
            # Keep one settlement from collapsing or booming far ahead of the rest.
            change = max(-MAX_DECLINE, min(MAX_GROWTH * 1.15, change))
            g.size = max(0.0, g.size * (1.0 + change))
            g.happiness = _clamp(_move_towards(g.happiness, target_happiness, 0.1))
            g.health = _clamp(_move_towards(g.health, target_health, 0.08))
            if ratio >= 1.0:
                g.wealth = _clamp(g.wealth + 0.05)
            else:
                g.wealth = _clamp(g.wealth - 0.2)

        s.groups = [g for g in s.groups if g.size >= SMALLEST_GROUP]
        if not s.groups:
            # A settlement never quite disappears: a few hardy souls remain.
            s.groups = [PopGroup(race="human", subrace="Lowlander", profession="hunter",
                                 social_class="peasant", size=SMALLEST_GROUP,
                                 happiness=20, health=30)]

        self._change_professions(s, ratio)
        self._update_tier(s)

    def _change_professions(self, s, ratio):
        """Slowly move people towards the professions the settlement needs."""
        demand = profession_demand(s)
        total_demand = sum(demand.values())
        population = s.population
        if population <= 0:
            return

        # How many people work in each profession now.
        current = {p: 0.0 for p in demand}
        for g in s.groups:
            current[g.profession] = current.get(g.profession, 0.0) + g.size

        # Which profession is most short of people, compared with demand?
        wanted = None
        biggest_gap = 0.0
        for p, weight in demand.items():
            gap = population * weight / total_demand - current.get(p, 0.0)
            if gap > biggest_gap:
                biggest_gap = gap
                wanted = p
        if wanted is None:
            return

        # If there is a food shortage, people turn to food work first.
        speed = CHANGE_SPEED
        if ratio < 1.0:
            speed = HUNGRY_CHANGE_SPEED
            food_gaps = {p: population * demand[p] / total_demand - current.get(p, 0.0)
                         for p in FOOD_PROFESSIONS}
            best_food = max(food_gaps, key=food_gaps.get)
            if food_gaps[best_food] > 0:
                wanted = best_food

        new_groups = []
        for g in s.groups:
            if g.profession == wanted:
                continue
            share = current.get(g.profession, 0.0) / population
            wanted_share = demand.get(g.profession, 0.0) / total_demand
            if share <= wanted_share:
                continue  # this profession is not overcrowded
            movers = g.size * speed
            movers = min(movers, biggest_gap)
            if movers < 0.5:
                continue
            g.size -= movers
            new_groups.append(PopGroup(
                race=g.race, subrace=g.subrace, profession=wanted,
                social_class=g.social_class, size=movers, wealth=g.wealth,
                happiness=g.happiness, faith=g.faith, health=g.health,
            ))
        s.groups = merge_groups([g for g in s.groups if g.size >= SMALLEST_GROUP] + new_groups)

    def _update_tier(self, s):
        """Move a settlement up or down a tier when it crosses a threshold."""
        population = s.population
        old = s.tier
        if old == "capital":
            # A capital stays a capital unless it shrinks below the city threshold.
            if population >= TIER_BY_ID["city"]["min_population"]:
                return
            new = tier_for_population(population)
        else:
            new = tier_for_population(population)
            # A city can grow into a capital only if its continent has none.
            if new == "city" and population >= TIER_BY_ID["capital"]["min_population"]:
                if not any(o.continent == s.continent and o.tier == "capital" for o in self.settlements):
                    new = "capital"
            # Tribal continents stay hamlets, villages and at most a town or two.
            if s.surroundings.get("kind") == "tribal" and new in ("city", "capital"):
                new = "town"
        if new != old:
            s.tier = new
            s.buildings = buildings_for_tier(new)
            self.tier_changes.append((self.months_passed + 1, s.name, old, new))


# ---------------------------------------------------------------------------
# Summaries
# ---------------------------------------------------------------------------

def tier_counts(sim):
    """{continent id: {tier: count}}"""
    counts = {c["id"]: {t: 0 for t in TIER_IDS} for c in sim.world.continents}
    for s in sim.settlements:
        counts[s.continent][s.tier] += 1
    return counts


def population_by_race(sim):
    totals = {}
    for s in sim.settlements:
        for g in s.groups:
            totals[g.race] = totals.get(g.race, 0.0) + g.size
    return totals


def biggest_settlements(sim, count=5):
    return sorted(sim.settlements, key=lambda s: -s.population)[:count]


def total_population(sim):
    return sum(s.population for s in sim.settlements)


def annual_growth_rate(start, end, years):
    """Average yearly growth from a start and end population."""
    if start <= 0 or years <= 0:
        return 0.0
    return (end / start) ** (1.0 / years) - 1.0
