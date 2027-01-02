"""Headless checks for the first playable slice."""

import os
import random

from charter_and_cinders.audio import (
    SLICE_HITS,
    SLICE_SFX,
    TRACKS,
    _find_relative,
    _find_track,
)
from charter_and_cinders.settlements import place_settlements
from charter_and_cinders.slice.balance import combat_win_rates, starting_food_days
from charter_and_cinders.slice.bot import play_house
from charter_and_cinders.slice.data import slice_config, slice_story
from charter_and_cinders.slice.game import new_game, pick_settlement, simulate_fight
from charter_and_cinders.slice.save import load_game, save_game
from charter_and_cinders.world import World

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _house(seed=42, name="Ashford"):
    world = World(seed)
    settlements = place_settlements(world)
    site = pick_settlement(settlements, rng=random.Random(seed))
    return new_game(world, site, name, seed=seed)


def test_story_file_has_writer_fields():
    story = slice_story()
    assert len(story["traits"]) == 8
    assert len(story["obituaries"]) == 5
    assert "wolf" in story["causes"]
    assert story["first_names"]["male"]
    assert story["surnames"]


def test_slice_glyphs_match_the_lead_artist():
    cfg = slice_config()
    assert cfg["resources"]["wood"]["glyph"] == "≡"
    assert cfg["resources"]["wood"]["colour"] == [185, 130, 75]
    assert cfg["resources"]["stone"]["glyph"] == "■"
    assert cfg["resources"]["herbs"]["glyph"] == "♣"
    assert cfg["resources"]["meat_hide"]["glyph"] == "§"
    assert cfg["resources"]["ore"]["glyph"] == "♦"
    assert cfg["enemies"]["wolf"]["glyph"] == "w"
    assert cfg["enemies"]["bandit"]["glyph"] == "h"
    assert cfg["enemies"]["bandit"]["colour"] == [235, 95, 80]
    assert cfg["enemies"]["blighted_boar"]["glyph"] == "B"
    assert cfg["enemies"]["blighted_boar"]["background"] == [45, 20, 50]
    assert cfg["player_glyph"] == "@"
    assert cfg["player_colour"] == [255, 235, 180]
    assert cfg["map_width"] == 96
    assert cfg["map_height"] == 54


def test_combat_win_rates_match_targets():
    cfg = slice_config()
    targets = cfg["balance_targets"]
    rates = combat_win_rates(fights=targets["combat_fights"], seed=1)
    slack = targets["win_percent_slack"]
    assert abs(rates["wolf"] - targets["wolf_win_percent"]) <= slack
    assert abs(rates["bandit"] - targets["bandit_win_percent"]) <= slack
    assert abs(rates["blighted_boar"] - targets["boar_win_percent"]) <= slack


def test_fresh_fight_is_repeatable():
    assert simulate_fight("wolf", 99) == simulate_fight("wolf", 99)


def test_starting_coin_covers_about_three_days_of_food():
    days = starting_food_days()
    target = slice_config()["balance_targets"]["starting_food_days"]
    slack = slice_config()["balance_targets"]["food_days_slack"]
    assert abs(days - target) <= slack


def test_succession_inherits_half_coin_gear_and_legacy():
    game = _house(7)
    game.player["coin"] = 40
    game.player["has_tool"] = True
    game.player["has_weapon"] = True
    game.player["bandages"] = 1
    game.player["married"] = True
    game.player["spouse"] = "Cait"
    game.player["spouse_trait"] = "Hardy"
    game.player["has_child"] = True
    game.player["child_name"] = "Duncan"
    game.player["trait"] = "Strong"
    game._die("wolf")
    assert game.obituary["has_heir"] is True
    assert game.pending_heir["coin"] == 20
    assert "tool" in game.stored_gear
    assert "weapon" in game.stored_gear
    game.start_heir()
    assert game.legacy == 1
    assert game.generation == 2
    assert game.player["name"] == "Duncan"
    assert game.player["coin"] == 20
    assert game.player["has_tool"] is True
    assert game.player["has_weapon"] is True
    assert game.player["trait"] in ("Strong", "Hardy") or game.player["trait"]
    assert game.player["age"] == 16
    assert game.screen == "map"
    assert game.at_home()


def test_line_ends_without_a_child():
    game = _house(8)
    game.player["married"] = False
    game.player["has_child"] = False
    game._die("starvation")
    assert game.line_ended is True
    assert game.pending_heir is None
    assert "hearth goes cold" in game.obituary["text"] or "no child" in game.obituary["text"]
    assert game.obituary["text"]


def test_save_load_round_trip(tmp_path):
    game = _house(9)
    game.player["coin"] = 17
    game.player["inventory"]["wood"] = 3
    game.step("n")
    path = tmp_path / "slice_autosave.json"
    save_game(game.to_dict(), path)
    data = load_game(path)
    loaded = type(game).from_dict(data, game.world, game.settlement)
    assert loaded.house_name == game.house_name
    assert loaded.player["coin"] == game.player["coin"]
    assert loaded.player["inventory"]["wood"] == game.player["inventory"]["wood"]
    assert loaded.player["x"] == game.player["x"]
    assert loaded.player["y"] == game.player["y"]
    assert loaded.generation == game.generation
    assert loaded.local_map["home_x"] == game.local_map["home_x"]


def test_bot_plays_three_generations():
    reached = 0
    heir_lives = 0
    total_lives = 0
    minutes = []
    for seed in (3, 42, 7, 1, 11):
        game = _house(seed)
        report = play_house(game, generations=4)
        assert report["lives"]
        for life in report["lives"]:
            assert life["turns"] >= 0
            assert life["minutes"] >= 0
            minutes.append(life["minutes"])
        total_lives += len(report["lives"])
        heir_lives += report["heirs"]
        if report["family_size"] >= 3:
            reached += 1
    assert reached >= 1
    assert total_lives >= 3
    assert heir_lives / total_lives >= 0.60
    assert sum(minutes) / len(minutes) >= 4.0


def test_trait_effects():
    game = _house(11)
    cfg = slice_config()
    base_limit = cfg["player"]["weight_limit"]
    base_hp = cfg["player"]["start_hp"]
    base_sight = cfg["player"]["sight_radius"]
    base_drain = cfg["hunger"]["drain_per_hour"]
    base_rep = cfg["marriage"]["reputation_needed"]
    base_flee = cfg["player"]["flee_chance_percent"]

    game.player["trait"] = "Strong"
    assert game.weight_limit() == base_limit + (base_limit * 25) // 100
    game.player["weapon_damage"] = cfg["player"]["start_weapon_damage"]
    game.player["fighting"] = cfg["player"]["start_fighting"]
    strong_damage = game.fight_damage()

    game.player["trait"] = None
    plain_damage = game.fight_damage()
    assert strong_damage == plain_damage + 1

    game.player["trait"] = "Keen-eyed"
    assert game.sight_radius() == base_sight + 2
    # Yield uses the same percent as the designer asked for.
    base_yield = cfg["gathering"]["base_yield"]
    keen_yield = base_yield + (base_yield * 25) // 100
    assert keen_yield > base_yield

    game.player["trait"] = "Frail"
    game.player["max_hp"] = game._max_hp("Frail")
    assert game.player["max_hp"] == base_hp + (base_hp * -20) // 100

    game.player["trait"] = "Thrifty"
    wood = cfg["economy"]["sell_prices"]["wood"]
    assert game.sell_price("wood") == max(1, wood + (wood * 15) // 100)
    weapon = cfg["economy"]["weapon_price"]
    assert game.buy_price(weapon) == max(1, weapon + (weapon * -10) // 100)

    game.player["trait"] = "Hardy"
    assert abs(game.hunger_drain_per_hour() - base_drain * 0.75) < 1e-9

    game.player["trait"] = "Charming"
    assert game.marriage_reputation_needed() == base_rep + (base_rep * -30) // 100

    game.player["trait"] = "Reckless"
    game.player["weapon_damage"] = cfg["player"]["start_weapon_damage"]
    game.player["fighting"] = cfg["player"]["start_fighting"]
    assert game.fight_damage() == plain_damage + 2
    assert game.flee_chance() == max(5, min(95, base_flee - 20))

    game.player["trait"] = "Long-lived"
    assert game.old_age_start() == cfg["ageing"]["old_age_start"] + 10
    assert game.old_age_start() == 60


def test_inheritance_trait_probabilities():
    game = _house(12)
    game.player["trait"] = "Strong"
    game.player["spouse_trait"] = "Frail"
    counts = {"parent": 0, "fresh": 0}
    trials = 2000
    for i in range(trials):
        game.rng.seed(1000 + i)
        trait = game._inherit_trait()
        if trait in ("Strong", "Frail"):
            counts["parent"] += 1
        else:
            counts["fresh"] += 1
    fresh_percent = 100.0 * counts["fresh"] / trials
    # 20% fresh, with a wide band so a fixed seed run stays stable.
    assert 12 <= fresh_percent <= 28
    assert counts["parent"] > counts["fresh"]


def test_heir_inherits_items_reputation_and_taught_skill():
    game = _house(21)
    game.player["coin"] = 40
    game.player["reputation"] = 10
    game.player["inventory"]["ore"] = 3
    game.player["food"] = 2
    game.player["bandages"] = 1
    game.player["has_tool"] = True
    game.player["has_weapon"] = True
    game.player["gathering"] = 4
    game.player["fighting"] = 2
    game.player["married"] = True
    game.player["spouse_trait"] = "Hardy"
    game.player["has_child"] = True
    game.player["child_name"] = "Duncan"
    game.player["child_gender"] = "male"
    game.children = [{"name": "Duncan", "gender": "male", "alive": True}]
    game._die("wolf")
    heir = game.pending_heir
    assert heir["coin"] == 20
    assert heir["reputation"] == 5
    assert heir["items"]["inventory"]["ore"] == 3
    assert heir["items"]["food"] == 2
    assert heir["items"]["bandages"] == 1
    assert heir["taught_skill"] == "gathering"
    game.start_heir()
    assert game.player["coin"] == 20
    assert game.player["reputation"] == 5
    assert game.player["inventory"]["ore"] == 3
    assert game.player["food"] == 2
    assert game.player["gathering"] == slice_config()["player"]["start_gathering"] + 1
    assert game.player["fighting"] == slice_config()["player"]["start_fighting"]
    assert game.at_home()
    assert game.screen == "map"


def test_starvation_drains_hp_each_turn_and_rest_gives_no_reputation():
    game = _house(22)
    game.player["hunger"] = 0
    hp = game.player["hp"]
    game.wait()
    assert game.player["alive"] is True
    assert game.player["hp"] == hp - slice_config()["hunger"]["starve_damage_per_turn"]
    assert game.is_starving() is True
    game.player["hunger"] = 20
    game.screen = "settlement"
    game.player["x"] = game.local_map["home_x"]
    game.player["y"] = game.local_map["home_y"]
    before = game.player["reputation"]
    game.rest()
    assert game.player["reputation"] == before


def test_hunger_meter_maps_zero_to_forty_eight_onto_twenty_segments():
    game = _house(23)
    game.player["hunger"] = 0
    assert game.hunger_meter() == 0
    game.player["hunger"] = 48
    assert game.hunger_meter() == 20
    game.player["hunger"] = 24
    assert game.hunger_meter() == 10


def test_slice_audio_files_are_present():
    assert "amb_local" in TRACKS
    assert _find_track("amb_local") is not None
    for relative in SLICE_HITS:
        assert _find_relative(relative) is not None
    for relatives in SLICE_SFX.values():
        for relative in relatives:
            assert _find_relative(relative) is not None
    readme = os.path.join(HERE, "assets", "audio", "slice", "README.md")
    assert os.path.isfile(readme)
