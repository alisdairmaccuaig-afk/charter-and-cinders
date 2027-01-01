"""Checks for step 2 of Charter & Cinders: settlements and population.

Run with:  pytest tests/test_step2.py
"""

import math
import os
import subprocess
import sys
import time

import numpy as np

from charter_and_cinders.population import RACE_BY_ID, make_character
from charter_and_cinders.settlements import MINIMUM_SPACING
from charter_and_cinders.simulation import Simulation, population_by_race
from charter_and_cinders.world import TERRAIN_INDEX, World

SEEDS = [1, 2, 3, 7, 42, 100, 2027]
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FORBIDDEN = [TERRAIN_INDEX[k] for k in
             ("ocean", "lake", "mountainous_wasteland", "sandy_wasteland", "deep_jungle")]
URBAN = ("town", "city", "capital")


def snapshot(sim):
    """Everything about the settlements and groups, as a comparable list."""
    data = []
    for s in sim.settlements:
        groups = [(g.race, g.subrace, g.profession, g.social_class, round(g.size, 6),
                   round(g.wealth, 6), round(g.happiness, 6), g.faith, round(g.health, 6))
                  for g in s.groups]
        data.append((s.id, s.name, s.x, s.y, s.continent, s.tier, tuple(s.buildings), tuple(groups)))
    return data


def check_determinism():
    ok = True
    for seed in SEEDS:
        a = Simulation(seed)
        b = Simulation(seed)
        same = snapshot(a) == snapshot(b)
        a.run(24)
        b.run(24)
        same_after = snapshot(a) == snapshot(b) and a.date_text == b.date_text
        # The world itself must be unchanged by adding settlements.
        world = World(seed)
        same_world = np.array_equal(world.terrain, a.world.terrain) and np.array_equal(world.river, a.world.river)
        good = same and same_after and same_world
        ok &= good
        print(f"seed {seed:>4}: same settlements and groups={same}  same after 24 months={same_after}  "
              f"world unchanged={same_world}  -> {'OK' if good else 'FAIL'}")
    different = snapshot(Simulation(1)) != snapshot(Simulation(2))
    print("different seeds differ:", different)
    return ok and different


def check_placement():
    ok = True
    for seed in SEEDS:
        sim = Simulation(seed)
        world = sim.world
        bad = [s.name for s in sim.settlements
               if world.terrain[s.y, s.x] in FORBIDDEN or world.continent[s.y, s.x] != s.continent]
        closest = min(max(abs(a.x - b.x), abs(a.y - b.y))
                      for i, a in enumerate(sim.settlements) for b in sim.settlements[i + 1:])
        per_continent = [sum(1 for s in sim.settlements if s.continent == c["id"]) for c in world.continents]

        urban = {"developed": 0.0, "tribal": 0.0}
        capitals_ok = True
        for c in world.continents:
            mine = [s for s in sim.settlements if s.continent == c["id"]]
            urban[c["kind"]] += sum(s.population for s in mine if s.tier in URBAN)
            capitals = sum(1 for s in mine if s.tier == "capital")
            if c["kind"] == "developed" and capitals not in (1, 2):
                capitals_ok = False
            if c["kind"] == "tribal" and (capitals or any(s.tier == "city" for s in mine)):
                capitals_ok = False

        good = (not bad and closest >= MINIMUM_SPACING and min(per_continent) >= 3
                and urban["developed"] > urban["tribal"] and capitals_ok)
        ok &= good
        print(f"seed {seed:>4}: settlements={len(sim.settlements)}  on water/wasteland={len(bad)}  "
              f"closest pair={closest} (min {MINIMUM_SPACING})  per continent={per_continent}  "
              f"urban people developed={int(urban['developed']):,} tribal={int(urban['tribal']):,}  "
              f"capitals ok={capitals_ok}  -> {'OK' if good else 'FAIL'}")
    return ok


def check_simulation():
    ok = True
    grew = shrank = False
    for seed in [1, 42, 2027]:
        sim = Simulation(seed)
        start_pop = sum(s.population for s in sim.settlements)
        error = None
        try:
            sim.run(120)
        except Exception as exc:  # report, don't crash the test
            error = repr(exc)
        sizes = [g.size for s in sim.settlements for g in s.groups]
        values = sizes + [g.happiness for s in sim.settlements for g in s.groups] + \
                 [g.health for s in sim.settlements for g in s.groups]
        positive = all(v > 0 for v in sizes) and all(s.population > 0 for s in sim.settlements)
        finite = all(math.isfinite(v) for v in values)
        happy_range = all(0 <= g.happiness <= 100 for s in sim.settlements for g in s.groups)
        ups = [c for c in sim.tier_changes if _rank(c[3]) > _rank(c[2])]
        downs = [c for c in sim.tier_changes if _rank(c[3]) < _rank(c[2])]
        grew |= bool(ups)
        shrank |= bool(downs)
        end_pop = sum(s.population for s in sim.settlements)
        good = error is None and positive and finite and happy_range and sim.date_text == "January 1010"
        ok &= good
        print(f"seed {seed:>4}: 120 months error={error}  date={sim.date_text}  population {int(start_pop):,} -> "
              f"{int(end_pop):,}  all positive={positive}  all finite={finite}  happiness in 0-100={happy_range}  "
              f"tier ups={len(ups)} downs={len(downs)}  -> {'OK' if good else 'FAIL'}")
    print(f"some settlement grew a tier={grew}  some settlement shrank a tier={shrank}")
    return ok and grew and shrank


def _rank(tier):
    from charter_and_cinders.settlements import TIER_IDS
    return TIER_IDS.index(tier)


def check_races_and_characters():
    subraces = RACE_BY_ID["halfling"]["subraces"]
    halflings_ok = "Goatfeet" in subraces and "Earthroots" in subraces
    names = sorted(RACE_BY_ID)
    races_ok = names == sorted(["human", "elf", "dwarf", "halfling", "gnome", "kobold", "goblin", "orc", "dragon"])
    sim = Simulation(42)
    dragons = population_by_race(sim).get("dragon", 0)
    s = max(sim.settlements, key=lambda s: s.population)
    person = make_character(s.groups[0], 42, 0, s.name)
    again = make_character(s.groups[0], 42, 0, s.name)
    person_ok = (person == again and len(person.traits) == 3 and len(person.attributes) == 6
                 and all(1 <= v <= 10 for v in person.attributes.values()))
    print(f"halfling subraces={subraces}  -> {'OK' if halflings_ok else 'FAIL'}")
    print(f"9 races present={races_ok}  dragons in settlements={int(dragons)}  "
          f"character repeatable and complete={person_ok}  example: {person.name}, {person.subrace}, {person.profession}")
    return halflings_ok and races_ok and dragons == 0 and person_ok


def check_speed_and_cli():
    start = time.perf_counter()
    Simulation(42)
    seconds = time.perf_counter() - start
    fast = seconds < 3.0
    print(f"world + settlements for seed 42: {seconds:.2f} s  -> {'OK' if fast else 'FAIL'}")

    ok = True
    for args in (["--simulate", "-5"], ["--simulate", "abc"]):
        result = subprocess.run([sys.executable, os.path.join(HERE, "main.py"), *args],
                                cwd=HERE, capture_output=True, text=True)
        friendly = result.returncode == 2 and "Traceback" not in result.stderr and "error:" in result.stderr
        print(f"cli {' '.join(args)}: exit={result.returncode}  friendly error={friendly}  -> {'OK' if friendly else 'FAIL'}")
        ok &= friendly
    result = subprocess.run([sys.executable, os.path.join(HERE, "main.py"), "--simulate", "120", "--seed", "42"],
                            cwd=HERE, capture_output=True, text=True)
    works = result.returncode == 0 and "After 120 months" in result.stdout and "Population by race" in result.stdout
    print(f"cli --simulate 120 --seed 42: exit={result.returncode}  summary printed={works}  -> {'OK' if works else 'FAIL'}")
    return ok and fast and works


def test_determinism():
    assert check_determinism()


def test_placement():
    assert check_placement()


def test_simulation():
    assert check_simulation()


def test_races_and_characters():
    assert check_races_and_characters()


def test_speed_and_cli():
    assert check_speed_and_cli()


def main():
    results = {
        "determinism": check_determinism(),
        "placement": check_placement(),
        "120-month simulation": check_simulation(),
        "races and characters": check_races_and_characters(),
        "speed and command line": check_speed_and_cli(),
    }
    for name, ok in results.items():
        print(f"{name}: {'OK' if ok else 'FAIL'}")
    print("ALL OK" if all(results.values()) else "SOME CHECKS FAILED")
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
