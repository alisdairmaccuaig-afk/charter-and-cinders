"""Population groups and characters for Charter & Cinders (step 2).

Most people are not stored one by one. Instead each settlement holds a list
of population groups ("pops"), a bit like the population groups in Victoria.
A group is a number of people who share the same race, subrace, profession
and social class, for example "120 Goatfeet Halfling farmers, peasants".

When the game needs one real person from a group (someone the player talks
to, hires or fights), `make_character()` pulls out a named, detailed
Character.
"""

from dataclasses import dataclass, field

import numpy as np

from charter_and_cinders.settlements import TIER_IDS, load_json

RACE_DATA = load_json("races.json")
RACES = RACE_DATA["races"]
RACE_BY_ID = {r["id"]: r for r in RACES}
SETTLED_RACES = [r for r in RACES if r["in_settlements"]]
FAITHS = RACE_DATA["faiths"]

PROFESSIONS = load_json("professions.json")["professions"]
PROFESSION_BY_ID = {p["id"]: p for p in PROFESSIONS}
FOOD_PROFESSIONS = [p["id"] for p in PROFESSIONS if p["food"]]
SIMULATION_DATA = load_json("simulation.json")

SOCIAL_CLASSES = ["slave", "peasant", "burgher", "noble"]

# Starting population range for each tier: (smallest, largest).
START_POPULATION = {
    "hamlet": (60, 280),
    "village": (360, 1400),
    "town": (1600, 5600),
    "city": (6200, 11500),
    "capital": (12500, 22000),
}

# Share of people in each social class, by tier: (slave, peasant, burgher, noble).
CLASS_SHARES = {
    "hamlet": (0.15, 0.82, 0.025, 0.005),
    "village": (0.14, 0.79, 0.06, 0.01),
    "town": (0.12, 0.72, 0.14, 0.02),
    "city": (0.10, 0.66, 0.20, 0.04),
    "capital": (0.10, 0.62, 0.23, 0.05),
}

# Pieces for people's names.
PERSON_STARTS = ["Al", "Ber", "Cor", "Dor", "Ed", "Fen", "Gar", "Hal", "Ira", "Jor", "Kel",
                 "Lor", "Mar", "Nor", "Os", "Per", "Ros", "Sar", "Tor", "Wil"]
PERSON_ENDS = ["a", "an", "ic", "in", "o", "ric", "wen", "yn", "or", "eth", "us", "da"]

ATTRIBUTES = ["strength", "agility", "endurance", "intellect", "willpower", "charisma"]
TRAITS = ["brave", "cautious", "greedy", "generous", "curious", "stubborn", "cheerful",
          "gloomy", "loyal", "ambitious", "kind", "cruel", "honest", "cunning",
          "hardworking", "lazy", "pious", "proud"]


@dataclass
class PopGroup:
    """A group of similar people living in one settlement."""

    race: str
    subrace: str
    profession: str
    social_class: str
    size: float
    wealth: float = 20.0       # 0 (destitute) to 100 (very rich)
    happiness: float = 55.0    # 0 to 100
    faith: str = "Old Gods"
    health: float = 70.0       # 0 to 100


@dataclass
class Character:
    """One named person, pulled out of a population group."""

    name: str
    race: str
    subrace: str
    age: int
    profession: str
    social_class: str
    attributes: dict = field(default_factory=dict)   # each 1 to 10
    traits: list = field(default_factory=list)       # 3 personality traits
    faith: str = "Old Gods"
    settlement: str = ""


# ---------------------------------------------------------------------------
# Continent race mixes
# ---------------------------------------------------------------------------

def continent_terrain_fractions(world, cid):
    """How much of a continent's land is each terrain, as fractions."""
    from charter_and_cinders.world import TERRAIN_TYPES
    mine = world.continent == cid
    total = max(1, int(mine.sum()))
    return {t["id"]: float((world.terrain[mine] == i).sum()) / total
            for i, t in enumerate(TERRAIN_TYPES)}


def race_mixes(world, rng):
    """For each continent, how common each settled race is there.

    Each continent gets 2 to 4 dominant races, chosen by how well the races
    like the continent's terrain, plus a sprinkle of the other races.
    Returns a list (one per continent) of dicts {race id: share}.
    """
    mixes = []
    for c in world.continents:
        fractions = continent_terrain_fractions(world, c["id"])
        likes = []
        for race in SETTLED_RACES:
            fit = sum(fractions.get(t, 0.0) * v for t, v in race["terrain"].items())
            likes.append(race["weight"] * (0.05 + fit))
        likes = np.array(likes)

        dominant_count = int(rng.integers(2, 5))
        chances = likes / likes.sum()
        dominant = rng.choice(len(SETTLED_RACES), size=dominant_count, replace=False, p=chances)

        shares = likes * 0.15  # small numbers of every other race
        for i in dominant:
            shares[i] += likes[i] * 3.0
        shares = shares / shares.sum()
        mixes.append({SETTLED_RACES[i]["id"]: float(shares[i]) for i in range(len(SETTLED_RACES))})
    return mixes


def local_race_shares(world, settlement, mix):
    """Adjust a continent's race mix for the terrain right around a settlement.

    Dwarves are pulled strongly towards hills and mountains, and kept scarce
    on farmland, so their home terrain actually decides where they live.
    """
    around = settlement.surroundings
    high = around.get("hills", 0.0) + around.get("mountains", 0.0)
    tile = around.get("terrain")
    dwarf_home = tile in ("hills", "mountains") or high >= 0.28
    shares = {}
    for race_id, share in mix.items():
        prefs = RACE_BY_ID[race_id]["terrain"]
        fit = sum(around.get(t, 0.0) * v for t, v in prefs.items())
        if race_id == "dwarf":
            if dwarf_home:
                shares[race_id] = share * (2.4 + 3.0 * fit + 2.0 * high)
            else:
                shares[race_id] = share * (0.03 + 0.25 * fit)
        else:
            shares[race_id] = share * (0.2 + fit)
    total = sum(shares.values())
    return {k: v / total for k, v in shares.items()}


# ---------------------------------------------------------------------------
# Professions
# ---------------------------------------------------------------------------

def profession_demand(settlement):
    """How much each profession is wanted in a settlement, from its surroundings and tier.

    Returns a dict {profession id: weight}.
    """
    around = settlement.surroundings
    tier_level = TIER_IDS.index(settlement.tier)  # 0 hamlet ... 4 capital
    demand = {}
    for p in PROFESSIONS:
        needs = p["needs"]
        if needs:
            fit = sum(around.get(t, 0.0) for t in needs)
            # Fishing depends on water being present, not on how much land there is.
            if p["id"] == "fisherman":
                fit = 0.75 * fit
            weight = 0.05 + fit
        else:
            weight = 0.3
        # Cold and coastal places lean on hunting and fishing, not farming.
        polar = around.get("polar", 0.0)
        if p["id"] == "hunter":
            weight += 0.8 * polar + 0.25 * around.get("coast", 0.0)
        if p["id"] == "fisherman" and (around.get("coast") or around.get("river") or around.get("lake")):
            weight += 0.35 + 0.4 * polar
        if p["id"] == "farming":
            weight *= 1.0 - 0.55 * min(1.0, polar + 0.5 * around.get("desert", 0.0))
        if p.get("building") in settlement.buildings:
            weight *= 1.5
        if p["food"]:
            weight *= 3.0  # most people in a medieval world grow or catch food
        if p["specialist"]:
            weight *= 0.08 + 0.25 * tier_level  # specialists gather in towns and cities
        # Hill and mountain settlements lean on mining and masonry.
        high = around.get("hills", 0.0) + around.get("mountains", 0.0)
        if p["id"] in ("miner", "mason") and high >= 0.25:
            weight *= 1.8 + high
        demand[p["id"]] = weight
    return demand


def _pick(rng, weights):
    """Pick a key from a dict of weights."""
    keys = list(weights)
    values = np.array([weights[k] for k in keys], dtype=float)
    return keys[int(rng.choice(len(keys), p=values / values.sum()))]


# ---------------------------------------------------------------------------
# Filling settlements with people
# ---------------------------------------------------------------------------

def populate_settlements(world, settlements, rng):
    """Give every settlement its starting population groups."""
    mixes = race_mixes(world, rng)
    continent_faith = {c["id"]: str(rng.choice(FAITHS)) for c in world.continents}
    for c in world.continents:
        c["races"] = mixes[c["id"]]
        c["faith"] = continent_faith[c["id"]]

    for s in settlements:
        low, high = START_POPULATION[s.tier]
        population = float(rng.integers(low, high + 1))
        kind = s.surroundings.get("kind", "tribal")
        shares = local_race_shares(world, s, mixes[s.continent])
        demand = profession_demand(s)
        class_shares = dict(zip(SOCIAL_CLASSES, CLASS_SHARES[s.tier]))

        # Split the people into a handful of groups.
        group_count = {"hamlet": 3, "village": 4, "town": 6, "city": 8, "capital": 9}[s.tier]
        pieces = rng.dirichlet(np.ones(group_count) * 1.5)
        groups = []
        for piece in pieces:
            size = population * float(piece)
            if size < 1:
                continue
            race = _pick(rng, shares)
            subrace = str(rng.choice(RACE_BY_ID[race]["subraces"]))
            profession = _pick(rng, demand)
            social_class = _class_for(rng, profession, class_shares, kind)
            wealth = {"slave": 5, "peasant": 20, "burgher": 45, "noble": 80}[social_class]
            wealth += float(rng.uniform(-3, 8))
            if kind == "developed":
                wealth += 5
            groups.append(PopGroup(
                race=race,
                subrace=subrace,
                profession=profession,
                social_class=social_class,
                size=size,
                wealth=wealth,
                happiness=float(rng.uniform(50, 65)),
                faith=continent_faith[s.continent] if rng.random() < 0.8 else str(rng.choice(FAITHS)),
                health=float(rng.uniform(65, 80)),
            ))
        s.groups = merge_groups(groups)
        ensure_food_workers(s)


def _class_for(rng, profession, class_shares, kind):
    """Choose a social class. Most people are peasants or slaves."""
    usual = PROFESSION_BY_ID[profession]["class"]
    if usual == "noble":
        return "noble" if rng.random() < 0.6 else "burgher"
    if usual == "burgher" and rng.random() < 0.4:
        return "burgher"
    shares = dict(class_shares)
    if kind == "tribal":
        shares["slave"] *= 0.6  # fewer slaves on the tribal continents
    shares["burgher"] *= 0.5
    shares["noble"] *= 0.3
    return _pick(rng, shares)


def best_food_profession(settlement):
    """The food job that suits this settlement's land best."""
    around = settlement.surroundings
    polar = around.get("polar", 0.0)
    water = around.get("coast", 0.0) or around.get("river", 0.0) or around.get("lake", 0.0)
    farmland = around.get("farmland", 0.0) + around.get("grassland", 0.0)
    if polar >= 0.25:
        return "fisherman" if water else "hunter"
    if water and farmland < 0.35:
        return "fisherman"
    if farmland >= 0.3:
        return "farming"
    return "hunter"


def ensure_food_workers(settlement):
    """Make sure a settlement starts with enough farmers, fishers or hunters.

    Groups are filled at random, so a small hamlet can otherwise begin with
    nobody growing or catching food.
    """
    population = settlement.population
    if population <= 0:
        return
    minimum = SIMULATION_DATA["minimum_food_share"] * population
    farmland = settlement.surroundings.get("farmland", 0.0) + settlement.surroundings.get("grassland", 0.0)
    # Poor farmland needs more hunters or fishers, especially on hills and in the cold.
    if farmland < 0.20:
        minimum = max(minimum, 0.55 * population)
    food = sum(g.size for g in settlement.groups if g.profession in FOOD_PROFESSIONS)
    shortage = minimum - food
    if shortage <= 0:
        return

    target = best_food_profession(settlement)
    movers = []
    # Convert the largest non-food groups first, so the change is deterministic.
    for g in sorted(settlement.groups, key=lambda group: -group.size):
        if shortage <= 0 or g.profession in FOOD_PROFESSIONS:
            continue
        take = min(g.size, shortage)
        if take < 1:
            continue
        g.size -= take
        shortage -= take
        movers.append(PopGroup(
            race=g.race, subrace=g.subrace, profession=target,
            social_class=g.social_class, size=take, wealth=g.wealth,
            happiness=g.happiness, faith=g.faith, health=g.health,
        ))
    settlement.groups = merge_groups(
        [g for g in settlement.groups if g.size >= 1.0] + movers
    )


def merge_groups(groups):
    """Join groups that share race, subrace, profession and class."""
    merged = {}
    for g in groups:
        if g.size <= 0:
            continue
        key = (g.race, g.subrace, g.profession, g.social_class)
        if key in merged:
            other = merged[key]
            total = other.size + g.size
            # Averages weighted by size.
            for attr in ("wealth", "happiness", "health"):
                setattr(other, attr, (getattr(other, attr) * other.size + getattr(g, attr) * g.size) / total)
            other.size = total
        else:
            merged[key] = g
    return list(merged.values())


# ---------------------------------------------------------------------------
# Named characters
# ---------------------------------------------------------------------------

def make_character(group, seed=0, number=0, settlement_name=""):
    """Pull one named, detailed person out of a population group.

    The same group, seed and number always give the same person.
    """
    rng = np.random.default_rng([int(seed), 5, int(number),
                                 sum(ord(ch) for ch in group.race + group.profession + group.subrace)])
    name = str(rng.choice(PERSON_STARTS)) + str(rng.choice(PERSON_ENDS))
    if rng.random() < 0.4:
        name += str(rng.choice(PERSON_ENDS))
    attributes = {a: int(rng.integers(1, 11)) for a in ATTRIBUTES}
    traits = [str(t) for t in rng.choice(TRAITS, size=3, replace=False)]
    return Character(
        name=name,
        race=RACE_BY_ID[group.race]["name"],
        subrace=group.subrace,
        age=int(rng.integers(16, 71)),
        profession=PROFESSION_BY_ID[group.profession]["name"],
        social_class=group.social_class,
        attributes=attributes,
        traits=traits,
        faith=group.faith,
        settlement=settlement_name,
    )
