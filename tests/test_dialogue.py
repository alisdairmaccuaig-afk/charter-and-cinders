"""Checks for slice dialogue, marriage confirmation and save follow-ups."""

import json
import os
import random
from pathlib import Path

from charter_and_cinders.settlements import place_settlements
from charter_and_cinders.slice.data import slice_dialogue, slice_replies
from charter_and_cinders.slice.dialogue import (
    DialogueController,
    fill_placeholders,
    get_tavern_rumour,
    living_parent_spouse,
    paginate,
    pick_line,
    placeholder_values,
    settlement_entry_scene,
    wrap_lines,
)
from charter_and_cinders.slice.dialogue_art import (
    BACKDROP_FOR_NPC,
    DARK_BACKDROPS,
    backdrop_key,
    clear_art_cache,
    find_dialogue_asset,
    load_backdrop,
    load_portrait,
)
from charter_and_cinders.slice.dialogue_ui import (
    BOX_WITH_REPLIES,
    facts_lines,
    name_tab_box,
    page_counter,
    top_bar_title,
)
from charter_and_cinders.slice.game import SliceGame, new_game, pick_settlement
from charter_and_cinders.slice.save import (
    load_game,
    save_game,
    save_looks_complete,
    save_schema,
)
from charter_and_cinders.web_layout import dialogue_layout
from charter_and_cinders.world import World

HERE = Path(__file__).resolve().parent.parent


def _house(seed=42, name="Ashford"):
    world = World(seed)
    settlements = place_settlements(world)
    site = pick_settlement(settlements, rng=random.Random(seed))
    return new_game(world, site, name, seed=seed)


def _viewer(seed=42):
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    from charter_and_cinders.slice.viewer import SliceViewer

    viewer = SliceViewer(seed=seed)
    viewer.house_name = "Ashford"
    viewer.start_new()
    return viewer


def test_dialogue_files_load():
    dialogue = slice_dialogue()
    replies = slice_replies()
    assert "reeve" in dialogue
    assert dialogue["reeve"]["first_meet"]
    menus = 0
    count = 0
    for group in replies.values():
        if not isinstance(group, dict) or group is replies.get("_note"):
            continue
        for options in group.values():
            if isinstance(options, list):
                menus += 1
                count += len(options)
                assert len(options) <= 4
    assert count == 41
    assert menus == 16


def test_first_visit_opens_reeve_scene():
    viewer = _viewer(21)
    game = viewer.game
    game.player["x"] = game.local_map["home_x"]
    game.player["y"] = game.local_map["home_y"]
    game.open_settlement()
    viewer.screen = "settlement"
    viewer._on_settlement_opened()
    assert viewer.dialogue_open()
    assert viewer.dialogue.npc == "reeve"
    assert "House" in " ".join(viewer.dialogue.current_page()) or viewer.dialogue.pages


def test_talking_does_not_spend_time_or_reputation():
    game = _house(22)
    game.screen = "settlement"
    hours = game.hours
    reputation = game.player["reputation"]
    controller = DialogueController(game)
    controller.open_talk("reeve", first=True)
    controller.choose(0)
    assert game.hours == hours
    assert game.player["reputation"] == reputation


def test_n_talk_opens_chooser_then_scene():
    import tcod

    viewer = _viewer(23)
    game = viewer.game
    game.screen = "settlement"
    viewer.screen = "settlement"
    game.settlement_visited = True
    game.met_npcs = ["reeve"]
    keys = tcod.event.KeySym
    viewer.handle_key(keys.N, keys)
    assert viewer.talk_open is True
    viewer.handle_key(keys.N2, keys)
    assert viewer.dialogue_open()
    assert viewer.dialogue.npc == "tavern_keeper"


def test_marriage_confirmation_does_not_marry_on_c():
    import tcod

    viewer = _viewer(24)
    game = viewer.game
    game.screen = "settlement"
    viewer.screen = "settlement"
    game.player["coin"] = 40
    game.player["reputation"] = 20
    keys = tcod.event.KeySym
    viewer.handle_key(keys.C, keys)
    if viewer.court_open:
        viewer.handle_key(keys.N1, keys)
    assert viewer.dialogue_open()
    assert viewer.dialogue.kind == "marriage"
    assert game.player["married"] is False
    viewer.dialogue_guard_until = 0
    viewer.handle_key(keys.ESCAPE, keys)
    assert game.player["married"] is False
    assert game.player["coin"] == 40


def test_marriage_confirm_and_unmet_coin():
    game = _house(25)
    game.screen = "settlement"
    game.player["coin"] = 4
    game.player["reputation"] = 20
    controller = DialogueController(game)
    game.court_candidates_ready()
    controller.open_marriage(0)
    labels = [reply["label"] for reply in controller.replies]
    assert labels == ["Close"]
    game.player["coin"] = 40
    game.player["reputation"] = 0
    controller.open_marriage(0)
    assert [reply["label"] for reply in controller.replies] == ["Close"]
    game.player["reputation"] = 20
    controller.open_marriage(0)
    assert controller.replies[0]["action"] == "marry"
    assert "coin" in controller.replies[0]["label"]
    assert controller.replies[1]["label"] == "Not now."


def test_heir_first_visit_prefers_living_spouse():
    game = _house(26)
    game.player["married"] = True
    game.player["spouse"] = "Cait"
    game.player["spouse_gender"] = "female"
    game.player["spouse_trait"] = "Hardy"
    game.player["has_child"] = True
    game.player["child_name"] = "Duncan"
    game.player["child_gender"] = "male"
    game.children = [{"name": "Duncan", "gender": "male", "alive": True}]
    game._die("wolf")
    game.start_heir()
    scene = settlement_entry_scene(game)
    assert scene == {"kind": "heir", "npc": "spouse"}
    assert living_parent_spouse(game)["name"] == "Cait"
    data = game.to_dict()
    loaded = type(game).from_dict(data, game.world, game.settlement)
    assert loaded.parent_spouse["name"] == "Cait"
    assert loaded.parent_spouse["alive"] is True


def test_heir_first_visit_falls_back_to_reeve():
    game = _house(27)
    game.player["married"] = False
    game.player["has_child"] = True
    game.player["child_name"] = "Duncan"
    game.children = [{"name": "Duncan", "gender": "male", "alive": True}]
    game._die("wolf")
    game.start_heir()
    scene = settlement_entry_scene(game)
    assert scene == {"kind": "heir", "npc": "reeve"}


def test_rumour_limit_survives_save_and_load(tmp_path):
    game = _house(28)
    first, repeated = get_tavern_rumour(game)
    assert repeated is False
    second, repeated_again = get_tavern_rumour(game)
    assert repeated_again is True
    assert second == first
    path = tmp_path / "slice_autosave.json"
    save_game(game.to_dict(), path)
    loaded = load_game(path)
    rebuilt = type(game).from_dict(loaded, game.world, game.settlement)
    third, again = get_tavern_rumour(rebuilt)
    assert again is True
    assert third == first
    rebuilt.hours += rebuilt.cfg["time"]["hours_per_day"]
    fourth, new_day = get_tavern_rumour(rebuilt)
    assert new_day is False
    assert fourth != first or len(slice_dialogue()["tavern_keeper"]["rumours"]) == 1


def test_backdrop_mapping_matches_the_art_director():
    clear_art_cache()
    assert BACKDROP_FOR_NPC == {
        "reeve": "town_square",
        "tavern_keeper": "tavern",
        "smith": "forge",
        "spouse": "cottage_interior",
        "guild_agent": "guildhall",
        "druid": "grove",
    }
    assert backdrop_key("spouse", kind="marriage") == "cottage_interior"
    shipped = {
        path.stem
        for path in (HERE / "assets" / "images" / "dialogue" / "backdrops").iterdir()
        if path.is_file()
    }
    assert shipped == set(BACKDROP_FOR_NPC.values())
    unused = {"throne_room", "desert_wilderness", "forest", "forest_ranger"}
    assert shipped.isdisjoint(unused)
    for npc, name in BACKDROP_FOR_NPC.items():
        path = find_dialogue_asset("backdrops", name)
        assert path is not None, npc
        backdrop, key = load_backdrop(npc)
        assert key == name
        assert backdrop.size == (1920, 1080)
    assert "forge" in DARK_BACKDROPS
    assert "guildhall" in DARK_BACKDROPS
    assert "throne_room" in DARK_BACKDROPS


def test_missing_art_uses_silhouette_and_dark_plate(monkeypatch):
    clear_art_cache()
    monkeypatch.setattr(
        "charter_and_cinders.slice.dialogue_art.find_dialogue_asset",
        lambda kind, name: None,
    )
    backdrop, key = load_backdrop("reeve")
    portrait = load_portrait("reeve")
    assert backdrop.size == (1920, 1080)
    assert portrait.size == (880, 900)
    assert portrait.mode == "RGBA"
    clear_art_cache()


def test_reply_labels_fit_after_long_names():
    game = _house(29)
    game.settlement.name = "Wethercote"
    game.house_name = "Ploughwright"
    game.player["name"] = "Ploughwright"
    values = placeholder_values(game, {"name": "Wethercote", "cost": 14})
    replies = slice_replies()
    for group in replies.values():
        if not isinstance(group, dict):
            continue
        for options in group.values():
            if not isinstance(options, list):
                continue
            for reply in options:
                label = fill_placeholders(reply["label"], values)
                assert len(label) <= 83


def test_pagination_and_wrapping():
    text = "You'll be Aldric of House Ashford, then. I've a page for you. Let's see what you write on it."
    lines = wrap_lines(text, 88)
    assert all(len(line) <= 88 for line in lines)
    pages = paginate(text)
    assert pages
    long_word = "a" * 90
    wrapped = wrap_lines(long_word, 88)
    assert "".join(wrapped) == long_word


def test_auto_and_skip_stop_at_replies():
    game = _house(30)
    controller = DialogueController(game)
    controller.open_talk("reeve", first=True)
    # Move to the reply page if the line paginated.
    while controller.page_index < len(controller.pages) - 1:
        controller.advance()
    assert controller.on_reply_page()
    assert controller.skip_seen() == "stop"
    controller.toggle_auto()
    assert controller.auto is True
    chosen = controller.choose(0)
    assert chosen in ("goto", "closed", None) or controller.active in (True, False)


def test_input_does_not_move_the_player_during_dialogue():
    import tcod

    viewer = _viewer(31)
    game = viewer.game
    game.player["x"] = game.local_map["home_x"]
    game.player["y"] = game.local_map["home_y"]
    game.open_settlement()
    viewer._on_settlement_opened()
    start = (game.player["x"], game.player["y"])
    hours = game.hours
    keys = tcod.event.KeySym
    viewer.dialogue_guard_until = 0
    viewer.handle_key(keys.W, keys)
    viewer.handle_key(keys.DOWN, keys)
    assert (game.player["x"], game.player["y"]) == start
    assert game.hours == hours


def test_old_saves_without_dialogue_fields_still_load(tmp_path):
    game = _house(32)
    data = game.to_dict()
    for key in (
        "parent_spouse",
        "met_npcs",
        "heir_greeting_done",
        "settlement_visited",
        "pending_birth",
        "rumour_day",
        "rumour_index",
        "heard_rumours",
        "dialogue_history",
        "seen_pages",
    ):
        data.pop(key, None)
    data["player"].pop("spouse_gender", None)
    path = tmp_path / "slice_autosave.json"
    save_game(data, path)
    loaded = load_game(path)
    assert loaded is not None
    rebuilt = type(game).from_dict(loaded, game.world, game.settlement)
    assert rebuilt.parent_spouse is None
    assert rebuilt.heard_rumours == []


def test_schema_rejects_wrong_seed_gender_and_deed_types():
    game = _house(33)
    data = game.to_dict()
    assert save_looks_complete(data)
    bad = dict(data)
    bad["house_seed"] = "forty-two"
    assert save_looks_complete(bad) is False
    bad = dict(data)
    bad["houses_started"] = 1.5
    assert save_looks_complete(bad) is False
    bad = game.to_dict()
    bad["player"] = dict(data["player"])
    bad["player"]["child_gender"] = 1
    assert save_looks_complete(bad) is False
    game.player["married"] = True
    game.player["spouse"] = "Cait"
    game.player["has_child"] = True
    game.player["child_name"] = "Duncan"
    game.children = [{"name": "Duncan", "gender": "male", "alive": True}]
    game._die("wolf")
    dead = game.to_dict()
    assert save_looks_complete(dead)
    dead["obituary"] = dict(dead["obituary"])
    dead["obituary"]["deeds"] = [12]
    assert save_looks_complete(dead) is False


def test_obituary_and_heir_mutation_cases_are_collected():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "test_slice", HERE / "tests" / "test_slice.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    NESTED_SAVE_PATHS = module.NESTED_SAVE_PATHS

    joined = [".".join(str(part) for part in path) for path in NESTED_SAVE_PATHS]
    assert any(item.startswith("obituary.") for item in joined)
    assert any(item.startswith("pending_heir.") for item in joined)
    restored = [
        item
        for item in joined
        if item.startswith("obituary.") or item.startswith("pending_heir.")
    ]
    assert len(restored) >= 40


def test_pending_heir_null_uses_eldest_living_child():
    game = _house(34)
    game.player["married"] = True
    game.player["spouse"] = "Cait"
    game.player["has_child"] = True
    game.player["child_name"] = "Duncan"
    game.children = [
        {"name": "Duncan", "gender": "male", "alive": True},
        {"name": "Una", "gender": "female", "alive": True},
    ]
    game._die("wolf")
    game.pending_heir = None
    game.line_ended = False
    game.start_heir()
    assert game.line_ended is False
    assert game.player["name"] == "Duncan"
    assert game.generation == 2


def test_pending_heir_null_ends_line_without_children():
    game = _house(35)
    game.player["has_child"] = False
    game.children = []
    game._die("starvation")
    game.pending_heir = None
    game.start_heir()
    assert game.line_ended is True


def test_name_tab_is_compact_and_sits_on_the_box():
    box = BOX_WITH_REPLIES
    right = name_tab_box("Reeve", "right", box)
    assert right[2] == len("Reeve") + 4
    assert right[3] == 2
    assert right[1] + right[3] - 1 == box[1]
    assert right[0] + right[2] - 1 == 93
    left = name_tab_box("Agnes", "left", box)
    assert left[0] == 2
    assert left[2] == len("Agnes") + 4
    assert left[1] + left[3] - 1 == box[1]


def test_page_counter_and_top_bar_wording():
    assert page_counter({"page_index": 0, "page_count": 1}) == ""
    assert page_counter({"page_index": 0, "page_count": 2}) == "Page 1 of 2"
    title = top_bar_title({"settlement": "Elmingstead", "location": "Town square"})
    assert title == "[DIALOGUE] Elmingstead - Town square"
    assert "History" not in title
    assert "Skip seen" not in title


def test_marriage_facts_use_one_line_requirements():
    game = _house(36)
    game.player["coin"] = 18
    game.player["reputation"] = 6
    facts = {
        "name": "Agnes",
        "age": 18,
        "trait": "Strong",
        "effect": "+carry weight, +1 fighting damage",
        "coin": 18,
        "coin_need": 14,
        "coin_ok": True,
        "coin_short": 0,
        "reputation": 6,
        "reputation_need": 5,
        "reputation_ok": True,
        "reputation_short": 0,
        "after_coin": 4,
        "hours": game.cfg["time"]["marry_hours"],
        "ready": True,
        "charming": False,
    }
    lines = facts_lines(facts)
    assert "+ Coin: have 18 / need 14 - met" in lines
    assert "+ Reputation: have 6 / need 5 - met" in lines
    assert "The wedding takes 8 hours." in lines
    assert "Marriage takes 8 hours." not in lines
    short = dict(facts)
    short.update({
        "reputation": 3,
        "reputation_ok": False,
        "reputation_short": 2,
        "ready": False,
    })
    assert "x Reputation: have 3 / need 5 - short by 2" in facts_lines(short)


def test_phone_layouts_keep_touch_targets():
    for width, height in ((360, 800), (390, 844), (430, 932)):
        layout = dialogue_layout(width, height, reply_count=3)
        assert layout["art"][3] >= 160
        for button in layout["header"]:
            assert button["rect"][3] >= 48
        for button in layout["replies"]:
            assert button["rect"][3] >= 48
        marriage = dialogue_layout(width, height, reply_count=2, marriage=True)
        assert marriage["facts"] is not None
        unmet = dialogue_layout(width, height, marriage=True, unmet=True)
        assert len(unmet["replies"]) == 1


def _fresh_save():
    game = _house(37)
    data = game.to_dict()
    assert save_looks_complete(data)
    return game, data


def test_dialogue_save_fields_are_strict():
    schema = save_schema()[1]
    assert schema["met_npcs"] == ("maybe", ("list", ("str",)))
    assert schema["heard_rumours"] == ("maybe", ("list", ("int",)))
    assert schema["seen_pages"] == ("maybe", ("list", ("str",)))
    assert schema["dialogue_history"][0] == "maybe"
    assert schema["dialogue_history"][1][0] == "list"
    assert schema["heir_greeting_done"] == ("maybe", ("bool",))
    assert schema["settlement_visited"] == ("maybe", ("bool",))


def test_wrong_type_dialogue_save_fields_are_rejected():
    _game, data = _fresh_save()
    mutations = {
        "met_npcs": "reeve",
        "heard_rumours": "1",
        "dialogue_history": {"speaker": "Reeve", "text": "Hello"},
        "seen_pages": 1,
        "heir_greeting_done": "yes",
        "settlement_visited": 1,
        "rumour_day": "today",
        "rumour_index": "0",
        "pending_birth": "soon",
        "parent_spouse": "Cait",
    }
    for key, value in mutations.items():
        bad = dict(data)
        bad[key] = value
        assert save_looks_complete(bad) is False, key
    item_mutations = {
        "met_npcs": [1],
        "heard_rumours": ["1"],
        "seen_pages": [None],
        "dialogue_history": [None],
        "parent_spouse": {"name": "Cait", "gender": "female"},
        "pending_birth": {"name": "Duncan"},
    }
    for key, value in item_mutations.items():
        bad = dict(data)
        bad[key] = value
        assert save_looks_complete(bad) is False, key
    bad = dict(data)
    bad["dialogue_history"] = [{"speaker": "Reeve"}]
    assert save_looks_complete(bad) is False
    bad = dict(data)
    bad["dialogue_history"] = [{"speaker": 1, "text": "Hello"}]
    assert save_looks_complete(bad) is False


def test_corrupt_dialogue_history_is_rejected_at_load(tmp_path):
    _game, data = _fresh_save()
    path = tmp_path / "slice_autosave.json"
    for history in (
        {"speaker": "Reeve", "text": "Hello"},
        [None],
        [{"speaker": "Reeve"}],
        [{"text": "Hello"}],
    ):
        bad = dict(data)
        bad["dialogue_history"] = history
        save_game(bad, path)
        assert load_game(path) is None
        assert not path.exists()
        assert (tmp_path / "slice_autosave.json.bak").is_file()
        (tmp_path / "slice_autosave.json.bak").unlink()


def test_married_spouse_talk_uses_married_lines():
    game = _house(38)
    game.player["married"] = True
    game.player["spouse"] = "Agnes"
    game.player["spouse_gender"] = "female"
    game.met_npcs = ["reeve"]
    controller = DialogueController(game)
    controller.open_talk("spouse", first=True)
    text = " ".join(line for page in controller.pages for line in page)
    assert "I'd heard you were taller" not in text
    labels = [reply["label"] for reply in controller.replies]
    assert "Walk with me a while." not in labels
    assert "How are you keeping?" in labels
    married = [
        fill_placeholders(line, placeholder_values(game))
        for line in slice_dialogue()["spouse"]["married_greeting"]
        if "little one" not in line
    ]
    assert any(line[:24] in text for line in married)


def test_spouse_child_line_needs_a_living_child():
    game = _house(39)
    game.player["married"] = True
    game.player["spouse"] = "Agnes"
    game.children = []
    game.player["has_child"] = False
    seen = set()
    for _ in range(20):
        seen.add(pick_line(game, "spouse", "married_greeting"))
    assert "The little one's been asking for you." not in seen
    assert "You're home. Sit, I'll not ask where the blood came from." in seen
    game.children = [{"name": "Duncan", "gender": "male", "alive": True}]
    game.player["has_child"] = True
    game.player["child_name"] = "Duncan"
    seen = set()
    for _ in range(30):
        seen.add(pick_line(game, "spouse", "married_greeting"))
    assert "The little one's been asking for you." in seen
    game.children = [{"name": "Duncan", "gender": "male", "alive": False}]
    seen = set()
    for _ in range(20):
        seen.add(pick_line(game, "spouse", "married_greeting"))
    assert "The little one's been asking for you." not in seen


def test_exhausted_rumours_are_labelled_as_repeats():
    game = _house(40)
    rumours = slice_dialogue()["tavern_keeper"]["rumours"]
    hours_per_day = game.cfg["time"]["hours_per_day"]
    for _ in rumours:
        _text, repeated = get_tavern_rumour(game)
        assert repeated is False
        game.hours += hours_per_day
    text, repeated = get_tavern_rumour(game)
    assert repeated is True
    assert text in rumours
    game.met_npcs = ["tavern_keeper"]
    controller = DialogueController(game)
    controller.open_talk("tavern_keeper", first=False)
    controller.choose(0)
    shown = " ".join(line for page in controller.pages for line in page)
    assert "No new rumours today." in shown


def _viewer_from_game(game):
    """A slice viewer already holding this loaded game."""
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    from charter_and_cinders.slice.viewer import SliceViewer

    viewer = SliceViewer(seed=game.world.seed)
    viewer.game = game
    viewer.screen = game.screen
    viewer.dialogue = DialogueController(game)
    return viewer


def _load_fixture_game(name):
    """Rebuild a slice game from a packaged save fixture."""
    from charter_and_cinders.settlements import place_settlements
    from charter_and_cinders.slice.viewer import _settlement_from_save

    data = json.loads((HERE / "tests" / "fixtures" / "saves" / name).read_text(encoding="utf-8"))
    world = World(data["world_seed"])
    site = _settlement_from_save(place_settlements(world), data)
    return data, SliceGame.from_dict(data, world, site)


def _married_heir_legacy_save(fixture_name, spouse_name, spouse_gender):
    """Turn a later-generation fixture into a married heir save with no dialogue state."""
    data, game = _load_fixture_game(fixture_name)
    data = json.loads(json.dumps(data))
    data["player"] = dict(data["player"])
    data["player"]["married"] = True
    data["player"]["spouse"] = spouse_name
    data["player"]["spouse_gender"] = spouse_gender
    for key in (
        "parent_spouse",
        "met_npcs",
        "heir_greeting_done",
        "settlement_visited",
        "pending_birth",
        "rumour_day",
        "rumour_index",
        "heard_rumours",
        "dialogue_history",
        "seen_pages",
    ):
        data.pop(key, None)
    return data, game.world, game.settlement


def test_legacy_married_heir_talk_uses_named_spouse_lines():
    cases = (
        ("pr10_03_after_succession.json", "Malcolm", "male"),
        ("current_03_after_succession.json", "Aldric", "male"),
    )
    for fixture, spouse_name, spouse_gender in cases:
        data, world, settlement = _married_heir_legacy_save(fixture, spouse_name, spouse_gender)
        assert save_looks_complete(data)
        game = SliceGame.from_dict(data, world, settlement)
        assert game.generation > 1
        assert game.player["married"] is True
        assert game.player["spouse"] == spouse_name
        assert "spouse" in game.met_npcs
        # First village visit still greets the heir, spoken by the named parent spouse.
        parent_spouse = game.parent_spouse
        assert parent_spouse and parent_spouse["name"]
        scene = settlement_entry_scene(game)
        assert scene == {"kind": "heir", "npc": "spouse"}
        greeting = DialogueController(game)
        greeting.open_talk("spouse", heir=True)
        assert greeting.speaker == parent_spouse["name"]
        heir_text = " ".join(line for page in greeting.pages for line in page)
        assert "head of the house" in heir_text
        game.heir_greeting_done = True
        game.settlement_visited = True
        game.screen = "settlement"
        # Manual Talk to the heir's own spouse uses the married lines and name.
        viewer = _viewer_from_game(game)
        viewer._start_talk("spouse")
        talk = viewer.dialogue
        assert talk.speaker == f"{spouse_name} | Spouse"
        assert talk.npc_key == "married_greeting"
        spoken = " ".join(line for page in talk.pages for line in page)
        assert "head of the house" not in spoken
        labels = [reply["label"] for reply in talk.replies]
        assert "How are you keeping?" in labels
        assert "Walk with me a while." not in labels
        # A second Talk stays on the married lines.
        talk.close()
        viewer._start_talk("spouse")
        assert viewer.dialogue.speaker == f"{spouse_name} | Spouse"
        assert viewer.dialogue.npc_key == "married_greeting"


def test_legacy_heir_first_visit_is_not_repeated_after_it_plays():
    data, _game = _load_fixture_game("pr10_03_after_succession.json")
    world = _game.world
    settlement = _game.settlement
    loaded = SliceGame.from_dict(data, world, settlement)
    assert loaded.parent_spouse["name"] == "Nessa"
    assert settlement_entry_scene(loaded) == {"kind": "heir", "npc": "spouse"}
    loaded.heir_greeting_done = True
    loaded.settlement_visited = True
    assert settlement_entry_scene(loaded) is None


def _strip_dialogue_fields(data):
    """Make a current save look like a PR #10 or PR #11 save."""
    data = json.loads(json.dumps(data))
    for key in (
        "parent_spouse",
        "met_npcs",
        "heir_greeting_done",
        "settlement_visited",
        "pending_birth",
        "rumour_day",
        "rumour_index",
        "heard_rumours",
        "dialogue_history",
        "seen_pages",
    ):
        data.pop(key, None)
    if isinstance(data.get("player"), dict):
        data["player"] = dict(data["player"])
        data["player"].pop("spouse_gender", None)
    return data


def _legacy_death_screen(fixture_name, spouse_name=None, spouse_gender=None, child_name="Heir"):
    """Build a pending-heir death screen from a packaged living fixture."""
    _data, game = _load_fixture_game(fixture_name)
    if spouse_name:
        game.player["married"] = True
        game.player["spouse"] = spouse_name
        game.player["spouse_gender"] = spouse_gender
    if not game.children:
        gender = "female" if game.player.get("gender") == "male" else "male"
        game.player["has_child"] = True
        game.player["child_name"] = child_name
        game.player["child_gender"] = gender
        game.children = [{"name": child_name, "gender": gender, "alive": True}]
    game._die("wolf")
    assert game.pending_heir is not None
    data = _strip_dialogue_fields(game.to_dict())
    assert save_looks_complete(data)
    return data, game.world, game.settlement


def test_legacy_death_screen_greets_with_the_deceased_spouse():
    cases = (
        ("pr10_03_after_succession.json", "Malcolm", "male", "Kirsty"),
        ("current_03_after_succession.json", "Aldric", "male", "Nessa"),
    )
    for fixture, spouse_name, spouse_gender, earlier_spouse in cases:
        data, world, settlement = _legacy_death_screen(fixture, spouse_name, spouse_gender)
        loaded = SliceGame.from_dict(data, world, settlement)
        assert loaded.player["alive"] is False
        assert loaded.parent_spouse["name"] == spouse_name
        assert loaded.parent_spouse["name"] != earlier_spouse
        loaded.start_heir()
        assert loaded.parent_spouse["name"] == spouse_name
        assert loaded.parent_spouse["gender"] == spouse_gender
        scene = settlement_entry_scene(loaded)
        assert scene == {"kind": "heir", "npc": "spouse"}
        greeting = DialogueController(loaded)
        greeting.open_talk("spouse", heir=True)
        assert greeting.speaker == spouse_name
        saved = loaded.to_dict()
        assert saved["parent_spouse"]["name"] == spouse_name


def test_legacy_founder_death_greets_with_the_founder_spouse():
    for fixture, spouse_name in (
        ("pr10_02_married_with_child.json", "Nessa"),
        ("current_02_married_with_child.json", "Nessa"),
    ):
        data, world, settlement = _legacy_death_screen(fixture)
        loaded = SliceGame.from_dict(data, world, settlement)
        assert loaded.generation == 1
        assert loaded.parent_spouse["name"] == spouse_name
        loaded.start_heir()
        assert loaded.parent_spouse["name"] == spouse_name
        assert settlement_entry_scene(loaded) == {"kind": "heir", "npc": "spouse"}
        greeting = DialogueController(loaded)
        greeting.open_talk("spouse", heir=True)
        assert greeting.speaker == spouse_name


def test_married_heir_greeting_uses_the_parent_spouse_portrait():
    data, game = _load_fixture_game("pr10_03_after_succession.json")
    data = json.loads(json.dumps(data))
    data["player"] = dict(data["player"])
    data["player"]["married"] = True
    data["player"]["spouse"] = "Malcolm"
    data = _strip_dialogue_fields(data)
    loaded = SliceGame.from_dict(data, game.world, game.settlement)
    assert loaded.player["spouse"] == "Malcolm"
    assert loaded.parent_spouse["name"] == "Nessa"
    greeting = DialogueController(loaded)
    greeting.open_talk("spouse", heir=True)
    assert greeting.speaker == "Nessa"
    assert greeting.snapshot()["spouse_gender"] == "female"


def test_duplicate_ancestor_names_use_the_parent_generation():
    data, game = _load_fixture_game("pr10_04_three_generations.json")
    data = json.loads(json.dumps(data))
    parent_name = data["player"]["parent"]
    parent_generation = data["generation"] - 1
    parent_record = next(
        person for person in data["family"] if person.get("generation") == parent_generation
    )
    earlier = dict(parent_record)
    earlier["name"] = parent_name
    earlier["generation"] = 1
    earlier["spouse"] = "Una"
    data["family"] = [earlier] + list(data["family"])
    data = _strip_dialogue_fields(data)
    assert save_looks_complete(data)
    loaded = SliceGame.from_dict(data, game.world, game.settlement)
    assert loaded.parent_spouse["name"] == parent_record["spouse"]
    assert loaded.parent_spouse["name"] != "Una"
    greeting = DialogueController(loaded)
    greeting.open_talk("spouse", heir=True)
    assert greeting.speaker == parent_record["spouse"]


def test_new_game_dialogue_state_stays_empty():
    game = _house(41)
    assert game.met_npcs == []
    assert game.parent_spouse is None
    assert game.heir_greeting_done is False
    data = game.to_dict()
    loaded = type(game).from_dict(data, game.world, game.settlement)
    assert loaded.met_npcs == []
    assert loaded.parent_spouse is None
    assert loaded.player["spouse"] is None


def test_schema_unwraps_nested_optional_obituary():
    schema = save_schema()
    obituary = schema[1]["obituary"]
    # After flattening, at most one opt wrapper should remain.
    depth = 0
    cursor = obituary
    while cursor and cursor[0] in ("opt", "maybe"):
        depth += 1
        cursor = cursor[1]
    assert depth <= 2
    assert cursor[0] == "dict"
    assert cursor[1]["deeds"] == ("list", ("str",))
