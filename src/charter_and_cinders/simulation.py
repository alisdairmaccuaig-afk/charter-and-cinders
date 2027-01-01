"""The monthly simulation for Charter & Cinders (step 2).

Each month, every settlement:
  1. produces food from its farmers, fishermen and hunters,
  2. eats food,
  3. grows if there is a surplus, or shrinks (and becomes unhappier and
     less healthy) if there is a shortage,
  4. slowly changes professions towards what the settlement needs,
  5. moves up or down a tier if it crosses a population threshold.

There is no trade between settlements yet.
"""



from charter_and_cinders.population import (
    FOOD_PROFESSIONS,
    PopGroup,
    merge_groups,
    profession_demand,
)
from charter_and_cinders.settlements import (
    BUILDINGS,
    TIER_BY_ID,
    TIER_IDS,
    buildings_for_tier,
    place_settlements,
    tier_for_population,
)
from charter_and_cinders.world import World

MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July",
               "August", "September", "October", "November", "December"]
START_YEAR = 1000

# How much food one worker produces in a month on perfect land.
FOOD_PER_WORKER = {"farming": 4.0, "fisherman": 3.5, "hunter": 2.5}

# Growth and decline per month.
MAX_GROWTH = 0.006      # 0.6% a month at best
MAX_DECLINE = 0.02      # 2% a month at worst
CHANGE_SPEED = 0.02     # at most 2% of a group changes profession each month
SMALLEST_GROUP = 1.0    # groups smaller than this person disappear


def food_quality(settlement):
    """How well each food profession does around this settlement (0 to 1)."""
    a = settlement.surroundings
    farm = 0.25 + 1.2 * a.get("farmland", 0) + 0.6 * a.get("grassland", 0) + 0.35 * a.get("savannah", 0)
    water = 0.15 + 0.45 * a.get("coast", 0) + 0.3 * a.get("river", 0) + 0.25 * a.get("lake", 0)
    game = 0.2 + 0.8 * (a.get("woods", 0) + a.get("taiga", 0)) + 0.5 * (a.get("savannah", 0) + a.get("steppe", 0) + a.get("hills", 0))
    harsh = a.get("polar", 0) + 0.6 * a.get("desert", 0) + 0.4 * a.get("mountains", 0)
    farm *= 1.0 - 0.6 * min(1.0, harsh)
    return {
        "farming": min(1.0, farm),
        "fisherman": min(1.0, water),
        "hunter": min(1.0, game),
    }


def _move_towards(value, target, speed):
    return value + (target - value) * speed


def _clamp(value, low=0.0, high=100.0):
    return max(low, min(high, value))


class Simulation:
    """A world with settlements and population, and a date."""

    def __init__(self, seed=42):
        self.world = World(seed)
        self.settlements = place_settlements(self.world)
        self.year = START_YEAR
        self.month = 1
        self.months_passed = 0
        self.tier_changes = []  # (month number, settlement name, old tier, new tier)
        # Work out the starting food balance so the panel shows it straight away.
        for s in self.settlements:
            self._food(s)

    @property
    def seed(self):
        return self.world.seed

    @property
    def date_text(self):
        return f"{MONTH_NAMES[self.month - 1]} {self.year}"

    # -- food ---------------------------------------------------------------

    def _food(self, s):
        """Work out food produced and eaten in a settlement this month."""
        quality = food_quality(s)
        produced = 0.0
        for g in s.groups:
            if g.profession in FOOD_PER_WORKER:
                # Unhealthy or unhappy workers produce a little less.
                effort = 0.6 + 0.4 * (g.health / 100.0)
                produced += g.size * FOOD_PER_WORKER[g.profession] * quality[g.profession] * effort
        s.food_produced = produced
        s.food_eaten = s.population * 1.0
        return produced

    # -- one month ----------------------------------------------------------

    def step(self):
        """Advance the simulation by one month."""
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
        self._food(s)
        if s.food_eaten <= 0:
            return
        ratio = s.food_produced / s.food_eaten  # 1.0 = exactly enough

        if ratio >= 1.0:
            growth = min(MAX_GROWTH, (ratio - 1.0) * 0.01)
        else:
            growth = max(-MAX_DECLINE, (ratio - 1.0) * 0.03)

        building_bonus = sum(BUILDINGS[b]["happiness_bonus"] for b in s.buildings if b in BUILDINGS)
        target_happiness = _clamp(55 + (ratio - 1.0) * 40 + building_bonus, 5, 95)
        target_health = _clamp(75 + (ratio - 1.0) * 50, 10, 95)

        for g in s.groups:
            # Happy, healthy groups grow a little faster.
            factor = 0.5 + 0.5 * (g.happiness / 100.0) + 0.25 * (g.health / 100.0 - 0.7)
            change = growth * max(0.2, factor) if growth > 0 else growth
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
        if ratio < 1.0:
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
            movers = g.size * CHANGE_SPEED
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
