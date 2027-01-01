"""Multi-decade population balance checks for Charter & Cinders.

These tests run the monthly simulation for 30 years on several seeds and
check that growth stays near a medieval baseline: no continent or race
collapses or explodes, and tribal continents stay mostly hamlets and villages.
"""

from charter_and_cinders.population import RACE_BY_ID
from charter_and_cinders.simulation import (
    Simulation,
    annual_growth_rate,
    population_by_race,
    total_population,
)

# Several seeds, including the ones used in the step 2 checks.
SEEDS = [1, 7, 42, 100, 2027]
MONTHS = 360  # 30 years
YEARS = MONTHS / 12

# Target is about 0.2-0.5% a year. The band is a little wider so a seed can
# sit near either edge without making the test brittle.
MIN_ANNUAL_GROWTH = 0.0015
MAX_ANNUAL_GROWTH = 0.0060

# Over 30 years a continent may grow with the world, but must not boom or crash.
MIN_CONTINENT_CHANGE = -0.15
MAX_CONTINENT_CHANGE = 0.35

# No settled race should collapse or explode.
MIN_RACE_RATIO = 0.55
MAX_RACE_RATIO = 1.60


def _continent_population(sim, continent_id):
    return sum(s.population for s in sim.settlements if s.continent == continent_id)


def test_multi_decade_growth_targets():
    for seed in SEEDS:
        sim = Simulation(seed)
        start_total = total_population(sim)
        start_continents = {
            c["id"]: _continent_population(sim, c["id"]) for c in sim.world.continents
        }
        start_races = population_by_race(sim)

        sim.run(MONTHS)

        end_total = total_population(sim)
        annual = annual_growth_rate(start_total, end_total, YEARS)
        assert MIN_ANNUAL_GROWTH <= annual <= MAX_ANNUAL_GROWTH, (
            f"seed {seed}: yearly growth {annual * 100:.2f}% is outside "
            f"{MIN_ANNUAL_GROWTH * 100:.2f}-{MAX_ANNUAL_GROWTH * 100:.2f}%"
        )

        for continent in sim.world.continents:
            start = start_continents[continent["id"]]
            end = _continent_population(sim, continent["id"])
            change = (end / start) - 1.0 if start else 0.0
            assert MIN_CONTINENT_CHANGE <= change <= MAX_CONTINENT_CHANGE, (
                f"seed {seed}: {continent['name']} changed by {change * 100:.1f}%"
            )

            if continent["kind"] != "tribal":
                continue
            mine = [s for s in sim.settlements if s.continent == continent["id"]]
            cities = [s for s in mine if s.tier in ("city", "capital")]
            towns = [s for s in mine if s.tier == "town"]
            hamlets_villages = [s for s in mine if s.tier in ("hamlet", "village")]
            assert not cities, (
                f"seed {seed}: tribal continent {continent['name']} grew a city"
            )
            assert len(hamlets_villages) >= len(towns), (
                f"seed {seed}: tribal continent {continent['name']} is no longer "
                f"mostly hamlets and villages"
            )

        end_races = population_by_race(sim)
        for race, start in start_races.items():
            if start <= 0 or not RACE_BY_ID[race]["in_settlements"]:
                continue
            ratio = end_races.get(race, 0.0) / start
            assert MIN_RACE_RATIO <= ratio <= MAX_RACE_RATIO, (
                f"seed {seed}: {RACE_BY_ID[race]['name']} population ratio {ratio:.2f}"
            )


def test_carrying_capacity_leaves_room_for_later_improvements():
    sim = Simulation(42)
    settlement = sim.settlements[0]
    before = settlement.carrying_capacity
    settlement.capacity_bonus = 0.25
    sim._refresh_capacity()
    assert settlement.carrying_capacity > before
