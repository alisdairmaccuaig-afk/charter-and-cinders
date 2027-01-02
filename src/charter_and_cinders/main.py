"""Charter & Cinders - world map, settlements and population.

Examples:
  python main.py                       open the interactive map (seed 42)
  python main.py --seed 7              open the interactive map with seed 7
  python main.py --export --seed 42    save PNG pictures to output-images/
  python main.py --simulate 120 --seed 42   run 120 months and print a summary
  python main.py --minigames           open the three minigames
  python main.py --slice               play one life on a local map
"""

import argparse
import sys

from charter_and_cinders.region import region_grid_size
from charter_and_cinders.world import TERRAIN_TYPES


def seed_number(text):
    """Check that --seed is a whole number, 0 or more."""
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{text}' is not a whole number") from None
    if value < 0:
        raise argparse.ArgumentTypeError("the seed must be 0 or more")
    return value


def month_count(text):
    """Check that --simulate is a whole number of months, 0 or more."""
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{text}' is not a whole number of months") from None
    if value < 0:
        raise argparse.ArgumentTypeError("the number of months must be 0 or more")
    return value


def region_position(text):
    """Check that --region looks like X,Y, for example 10,7."""
    parts = text.split(",")
    if len(parts) != 2:
        raise argparse.ArgumentTypeError(f"'{text}' should be two numbers separated by a comma, like 10,7")
    try:
        rx, ry = int(parts[0]), int(parts[1])
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{text}' should be two whole numbers, like 10,7") from None
    return rx, ry


def print_summary(world):
    """Print a short report about the generated world."""
    print(f"Seed {world.seed}: world of {world.width} x {world.height} tiles")
    print(f"Separate large landmasses: {world.count_continents()}")
    print("Continents:")
    for c in world.continents:
        size = int((world.continent == c["id"]).sum())
        print(f"  {c['id'] + 1}. {c['name']:<14} {c['kind']:<10} {size:>6} tiles")
    print("Terrain:")
    for i, t in enumerate(TERRAIN_TYPES):
        print(f"  {t['name']:<22} {int((world.terrain == i).sum()):>6} tiles")


def _rank(tier):
    from charter_and_cinders.settlements import TIER_IDS
    return TIER_IDS.index(tier)


def main():
    parser = argparse.ArgumentParser(description="Charter & Cinders world map generator")
    parser.add_argument("--seed", type=seed_number, default=42, help="world seed (same seed = same world)")
    parser.add_argument("--export", action="store_true", help="save PNG images instead of opening a window")
    parser.add_argument("--region", type=region_position, default=None,
                        help="region to export, as X,Y (default: pick a varied one)")
    parser.add_argument("--out", type=str, default="output-images", help="folder for exported images")
    parser.add_argument("--simulate", type=month_count, default=None, metavar="MONTHS",
                        help="run this many months without a window and print a summary")
    parser.add_argument("--minigames", action="store_true",
                        help="open the minigame launcher instead of the world map")
    parser.add_argument("--slice", action="store_true",
                        help="play a life on a local map (the first playable slice)")
    parser.add_argument("--map", action="store_true",
                        help="open the world map")
    args = parser.parse_args()

    # Double-clicking the frozen Windows exe has no flags, so start the slice.
    frozen_slice = (
        getattr(sys, "frozen", False)
        and not args.map
        and not args.minigames
        and args.simulate is None
        and not args.export
    )
    if args.slice or frozen_slice:
        from charter_and_cinders.slice.viewer import run_slice
        run_slice(args.seed)
    elif args.minigames:
        from charter_and_cinders.minigames.launcher import run as run_minigames
        run_minigames()
    elif args.simulate is not None:
        from charter_and_cinders.export import settlement_summary
        from charter_and_cinders.simulation import Simulation
        sim = Simulation(args.seed)
        print(f"Before: {sim.date_text}")
        print(settlement_summary(sim))
        before = {s.id: s.tier for s in sim.settlements}
        sim.run(args.simulate)
        print()
        print(f"After {args.simulate} months: {sim.date_text}")
        print(settlement_summary(sim))
        up = sum(1 for _, _, old, new in sim.tier_changes if _rank(new) > _rank(old))
        down = sum(1 for _, _, old, new in sim.tier_changes if _rank(new) < _rank(old))
        changed = sum(1 for s in sim.settlements if s.tier != before[s.id])
        print()
        print(f"Tier changes: {len(sim.tier_changes)} ({up} up, {down} down); "
              f"{changed} settlements ended in a different tier from where they started.")
        for month, name, old, new in sim.tier_changes[:12]:
            print(f"  month {month:>3}: {name} {old} -> {new}")
        if len(sim.tier_changes) > 12:
            print(f"  ... and {len(sim.tier_changes) - 12} more")
    elif args.export:
        from charter_and_cinders.export import (
            export_images,
            export_settlements,
            settlement_summary,
        )
        from charter_and_cinders.simulation import Simulation
        sim = Simulation(args.seed)
        world = sim.world
        print_summary(world)
        print()
        print(settlement_summary(sim))
        region_xy = args.region
        if region_xy is not None:
            columns, rows = region_grid_size(world)
            rx, ry = region_xy
            if not (0 <= rx < columns and 0 <= ry < rows):
                parser.error(f"region ({rx}, {ry}) is outside the world. "
                             f"X must be 0 to {columns - 1} and Y must be 0 to {rows - 1}.")
        world_path, region_path = export_images(world, args.out, region_xy)
        print(f"Saved {world_path}")
        print(f"Saved {region_path}")
        for path in export_settlements(sim, args.out, region_xy):
            print(f"Saved {path}")
    else:
        from charter_and_cinders.viewer import run_viewer
        run_viewer(args.seed)


if __name__ == "__main__":
    main()
