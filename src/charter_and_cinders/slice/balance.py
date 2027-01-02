"""Print a short balance report for the first playable slice.

Run from the repository root:
  python -m charter_and_cinders.slice.balance
"""

from charter_and_cinders.settlements import place_settlements
from charter_and_cinders.slice.bot import play_house
from charter_and_cinders.slice.data import slice_config
from charter_and_cinders.slice.game import new_game, pick_settlement, simulate_fight
from charter_and_cinders.world import World


def combat_win_rates(fights=None, seed=1):
    """Win percent for a fresh character against each enemy."""
    cfg = slice_config()
    fights = fights or cfg["balance_targets"]["combat_fights"]
    rates = {}
    for kind in ("wolf", "bandit", "blighted_boar"):
        wins = 0
        for i in range(fights):
            if simulate_fight(kind, seed + i * 17 + len(kind)):
                wins += 1
        rates[kind] = 100.0 * wins / fights
    return rates


def starting_food_days():
    """How many days of food the starting purse can buy, plus food in the pack."""
    cfg = slice_config()
    price = cfg["economy"]["food_price"]
    coin = cfg["player"]["start_coin"]
    meals = coin // price + cfg["hunger"]["starting_food"]
    hours_per_meal = cfg["hunger"]["food_restore"] / cfg["hunger"]["drain_per_hour"]
    hours = meals * hours_per_meal + cfg["player"]["start_hunger"] / cfg["hunger"]["drain_per_hour"]
    return hours / cfg["time"]["hours_per_day"]


def bot_balance(seed=42, runs=None):
    """Play several houses and summarise life length and heirs."""
    cfg = slice_config()
    runs = runs or cfg["balance_targets"]["bot_runs"]
    world = World(seed)
    settlements = place_settlements(world)
    reports = []
    for i in range(runs):
        site = pick_settlement(settlements, rng=__import__("random").Random(seed + i))
        game = new_game(world, site, "Ashford", seed=seed + 100 + i)
        reports.append(play_house(game))
    lives = [life for report in reports for life in report["lives"]]
    heir_lives = sum(1 for life in lives if life["had_heir"])
    avg_turns = sum(life["turns"] for life in lives) / max(1, len(lives))
    avg_minutes = sum(life["minutes"] for life in lives) / max(1, len(lives))
    reached = sum(1 for report in reports if report["family_size"] >= 3)
    causes = {}
    for life in lives:
        causes[life["cause"]] = causes.get(life["cause"], 0) + 1
    return {
        "runs": runs,
        "lives": len(lives),
        "heir_percent": 100.0 * heir_lives / max(1, len(lives)),
        "avg_turns": avg_turns,
        "avg_minutes": avg_minutes,
        "houses_reaching_3": reached,
        "causes": causes,
        "reports": reports,
    }


def multi_seed_balance(seeds=None, runs=None):
    """Run the bot report on several world seeds."""
    cfg = slice_config()
    seeds = seeds or cfg["balance_targets"].get("balance_seeds", [42])
    results = []
    for seed in seeds:
        results.append((seed, bot_balance(seed=seed, runs=runs)))
    return results


def format_report(seed=42):
    """Build the printable balance report."""
    cfg = slice_config()
    targets = cfg["balance_targets"]
    rates = combat_win_rates()
    food_days = starting_food_days()
    bot = bot_balance(seed=seed)
    lines = [
        "Charter & Cinders slice balance report",
        f"Seed {seed}",
        "",
        "Combat win rates for a fresh character "
        f"({targets['combat_fights']} fights, target ±{targets['win_percent_slack']}):",
        f"  Wolf          {rates['wolf']:.1f}%   target {targets['wolf_win_percent']}%",
        f"  Bandit        {rates['bandit']:.1f}%   target {targets['bandit_win_percent']}%",
        f"  Blighted Boar {rates['blighted_boar']:.1f}%   target {targets['boar_win_percent']}%",
        "",
        f"Starting coin covers about {food_days:.1f} days of food "
        f"(target about {targets['starting_food_days']}).",
        "",
        f"Bot houses: {bot['runs']}, lives: {bot['lives']}",
        f"  Average life: {bot['avg_turns']:.0f} turns, about {bot['avg_minutes']:.1f} minutes",
        f"  Lives with an heir: {bot['heir_percent']:.0f}%",
        f"  Houses reaching 3 generations: {bot['houses_reaching_3']} / {bot['runs']}",
        "  Causes of death:",
    ]
    for cause in ("wolf", "bandit", "blighted_boar", "starvation", "old_age", "still alive"):
        if cause in bot["causes"]:
            lines.append(f"    {cause}: {bot['causes'][cause]}")
    lines.append("")
    lines.append("Several seeds:")
    for seed_value, result in multi_seed_balance(runs=8):
        causes = ", ".join(
            f"{cause} {result['causes'][cause]}"
            for cause in ("wolf", "bandit", "blighted_boar", "starvation", "old_age", "still alive")
            if cause in result["causes"]
        )
        lines.append(
            f"  Seed {seed_value}: heir {result['heir_percent']:.0f}%, "
            f"{result['avg_minutes']:.1f} min, "
            f"3+ generations {result['houses_reaching_3']} / {result['runs']}"
        )
        if causes:
            lines.append(f"    deaths: {causes}")
    return "\n".join(lines)


def main():
    print(format_report())


if __name__ == "__main__":
    main()
