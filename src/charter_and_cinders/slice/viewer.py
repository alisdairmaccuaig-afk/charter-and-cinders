"""tcod screens for the first playable slice.

Drawing and keys live here. Rules stay in game.py so tests can run
without a window.
"""

import os
import time

import tcod
import tcod.event

from charter_and_cinders import audio
from charter_and_cinders.settings import set_tiles_chosen, tiles_chosen
from charter_and_cinders.settlement_ui import (
    FOOTER_ROW,
    HEADING,
    LOG_ROWS,
    LOG_TOP,
    MAP_HEIGHT,
    MAP_LEFT,
    MAP_TOP,
    MAP_WIDTH,
    MUTED,
    PANEL_BG,
    PANEL_LEFT,
    PANEL_WIDTH,
    STATUS_BG,
    TEXT,
    WINDOW_COLUMNS,
    WINDOW_ROWS,
    clip,
)
from charter_and_cinders.settlements import place_settlements, settlement_at
from charter_and_cinders.slice import save as slice_save
from charter_and_cinders.slice.data import slice_config, slice_story, trait_by_name
from charter_and_cinders.slice.dialogue import (
    INPUT_GUARD_SECONDS,
    DialogueController,
    pick_line,
    settlement_entry_scene,
)
from charter_and_cinders.slice.dialogue_ui import (
    draw_bark,
    draw_dialogue,
    present_dialogue,
)
from charter_and_cinders.slice.game import (
    SliceGame,
    new_game,
    next_house_seed,
    pick_settlement,
    terrain_colour,
    terrain_glyph,
)
from charter_and_cinders.slice.save import load_game, save_game
from charter_and_cinders.tiles import (
    TILE_MAP_BG,
    building_origin,
    building_tile_name,
    compose_map_tiles,
    has_tile,
    local_ground_name,
    paint_local_tiles,
    present_pixels,
    tile_info,
    tiles_ready,
)
from charter_and_cinders.viewer import (
    load_tileset,
    mouse_cell,
    present_console,
    starting_window_size,
)
from charter_and_cinders.world import World


class SliceViewer:
    """Window state for one slice session."""

    def __init__(self, seed=42, settlement=None, world=None, settlements=None):
        self.seed = seed
        self.world = world if world is not None else World(seed)
        self.settlements = settlements if settlements is not None else place_settlements(self.world)
        self.settlement = pick_settlement(self.settlements, settlement, seed=self.seed)
        self.game = None
        self.screen = "start"
        self.house_name = ""
        self.show_help = False
        self.show_inventory = False
        self.panel_mode = "overview"
        self.settlement_index = 0
        self.family_index = 0
        self.court_open = False
        self.court_index = 0
        self.talk_open = False
        self.talk_index = 0
        self.buy_open = False
        self.buy_index = 0
        self.dialogue = None
        self.bark = None
        self.bark_until = 0.0
        self.dialogue_guard_until = 0.0
        self._visit_dialogue_pending = False
        self.confirm_quit = False
        # First house uses --seed N. Each later house in this session rolls
        # a fresh seed so the founder, map and RNG are not a replay.
        self.houses_started = 0
        # After succession, keep the title theme until the first move or a
        # few seconds have passed, then switch to the local ambience.
        self.title_hold_until = None
        self.message = "Name your house, then press Enter."
        self.save_data = load_game()
        self.use_tiles = tiles_chosen()
        if self.save_data is None and slice_save.LAST_LOAD_WARNING:
            self.message = "The autosave was unreadable. Start a new house."
        surnames = slice_story_surnames()
        self.house_name = surnames[0] if surnames else ""

    def house_seed(self):
        """First house uses the launch seed. Later houses get seed + count."""
        return next_house_seed(self.seed, self.houses_started)

    def start_new(self):
        name = self.house_name.strip() or self.settlement.name
        house_seed = self.house_seed()
        self.houses_started += 1
        self.game = new_game(self.world, self.settlement, name, seed=house_seed)
        self.game.houses_started = self.houses_started
        self.screen = "map"
        self.dialogue = DialogueController(self.game)
        self._show_start_hints()
        self.message = self.game.log[-1]
        self._autosave()
        audio.play_music("amb_local", fade_ms=0)

    def continue_save(self):
        data = self.save_data
        if not data:
            return
        site = _settlement_from_save(self.settlements, data)
        if site is None:
            self.message = "The saved settlement is missing. Start a new house."
            return
        self.settlement = site
        try:
            self.game = SliceGame.from_dict(data, self.world, site)
            self.houses_started = int(self.game.houses_started or 1)
            alive = bool(self.game.player and self.game.player["alive"])
        except (KeyError, TypeError, ValueError):
            slice_save._quarantine_save(slice_save.default_save_path())
            self.save_data = None
            self.game = None
            self.screen = "start"
            self.message = "The autosave was unreadable. Start a new house."
            return
        self.screen = self.game.screen
        self.dialogue = DialogueController(self.game)
        self.message = "Loaded the saved house."
        if alive:
            audio.play_music("amb_local", fade_ms=0)
        elif self.game.screen == "obituary":
            audio.play_slice_sfx("death")

    def dialogue_open(self):
        return bool(self.dialogue and self.dialogue.active)

    def draw(self, console):
        console.clear()
        if self.dialogue_open():
            draw_dialogue(console, self.dialogue.snapshot())
            if self.show_help:
                self._draw_help(console)
            return
        if self.screen == "start":
            self._draw_start(console)
        elif self.game is None:
            self._draw_start(console)
        elif self.game.screen == "settlement":
            self._draw_map(console)
            self._draw_settlement_panel(console)
        elif self.game.screen == "obituary":
            self._draw_map(console)
            self._draw_obituary(console)
        elif self.game.screen == "family":
            self._draw_family(console)
        else:
            self._draw_map(console)
        if self.bark and self.game and self.game.screen != "obituary":
            draw_bark(console, self.bark)
        if self.show_help:
            self._draw_help(console)
        if self.confirm_quit:
            self._draw_confirm_quit(console)

    def handle_key(self, key, keys):
        """Handle one key. Return False to leave the slice."""
        if self.show_help:
            if key in (keys.F1, keys.ESCAPE):
                self.show_help = False
            return True
        if self.confirm_quit:
            return self._key_confirm_quit(key, keys)
        if self.dialogue_open():
            return self._key_dialogue(key, keys)
        if key == keys.F1:
            self.show_help = True
            return True
        if key == keys.M:
            audio.toggle_mute()
            return True
        if self.screen == "start":
            return self._key_start(key, keys)
        if self.game is None:
            return True
        if self.game.screen == "obituary":
            return self._key_obituary(key, keys)
        if self.game.screen == "family":
            if key in (keys.ESCAPE, keys.H, keys.RETURN):
                self.game.close_family()
                self.screen = self.game.screen
            elif key == keys.UP:
                self.family_index = max(0, self.family_index - 1)
            elif key == keys.DOWN:
                people = family_tree_people(self.game)
                self.family_index = min(self.family_index + 1, max(0, len(people) - 1))
            return True
        if self.game.screen == "settlement":
            return self._key_settlement(key, keys)
        return self._key_map(key, keys)

    def handle_text(self, text):
        if self.screen == "start" and text and text.isprintable():
            if len(self.house_name) < 16:
                self.house_name += text

    def _key_start(self, key, keys):
        if key == keys.ESCAPE:
            return False
        if key == keys.BACKSPACE:
            self.house_name = self.house_name[:-1]
            return True
        if key in (keys.RETURN, keys.KP_ENTER):
            if not self.house_name.strip():
                self.message = "Enter a house name first."
                return True
            self.start_new()
            return True
        if key == keys.C and self.save_data:
            self.continue_save()
            return True
        if key == keys.F5:
            names = slice_story_surnames()
            if names:
                current = self.house_name if self.house_name in names else names[0]
                self.house_name = names[(names.index(current) + 1) % len(names)]
            return True
        return True

    def _key_map(self, key, keys):
        game = self.game
        direction = _direction_for_key(key, keys)
        if direction:
            self._finish_succession_music()
            game.step(direction)
            if game.screen == "settlement":
                self._visit_dialogue_pending = True
            self._after_action()
            return True
        if key == keys.G:
            if game.gather():
                audio.play_slice_sfx("pickup")
            self._after_action()
            return True
        if key == keys.E:
            game.eat()
            self._after_action()
            return True
        if key == keys.I:
            self.panel_mode = "inventory" if self.panel_mode != "inventory" else "overview"
            self.show_inventory = self.panel_mode == "inventory"
            return True
        if key == keys.C:
            self.panel_mode = "details" if self.panel_mode != "details" else "overview"
            return True
        if key == keys.F:
            game.flee()
            self._after_action()
            return True
        if key == keys.H:
            game.show_family()
            self.screen = "family"
            return True
        if key in (keys.RETURN, keys.KP_ENTER, keys.SPACE):
            opened = game.open_settlement()
            self.screen = game.screen
            if opened:
                self._on_settlement_opened()
            return True
        if key == keys.B:
            game.use_bandage()
            self._after_action()
            return True
        if key == keys.T:
            # T is free on the local map. In the village it still buys a tool.
            self.toggle_tiles()
            return True
        if key == keys.ESCAPE:
            if self.show_inventory:
                self.show_inventory = False
                return True
            self.confirm_quit = True
            self.message = "Quit to title? Autosave is kept. Y / N"
            return True
        if key == keys.PERIOD:
            game.wait()
            self._after_action()
        return True

    def _key_settlement(self, key, keys):
        game = self.game
        if self.court_open:
            return self._key_court(key, keys)
        if self.talk_open:
            return self._key_talk(key, keys)
        if self.buy_open:
            return self._key_buy(key, keys)
        if key == keys.ESCAPE:
            game.leave_settlement()
            self.screen = "map"
            return True
        if key == keys.UP:
            self.settlement_index = (self.settlement_index - 1) % 6
            return True
        if key == keys.DOWN:
            self.settlement_index = (self.settlement_index + 1) % 6
            return True
        if key in (keys.RETURN, keys.KP_ENTER):
            self._activate_settlement_choice()
            return True
        if key == keys.S:
            self._sell()
            return True
        if key == keys.D:
            self._buy("food")
            return True
        if key == keys.T:
            self._buy("tool")
            return True
        if key == keys.W:
            self._buy("weapon")
            return True
        if key == keys.B:
            self._buy("bandage")
            return True
        if key == keys.R:
            game.rest()
            self._after_action()
            return True
        if key == keys.C:
            self._open_court()
            return True
        if key == keys.N:
            self._open_talk()
            return True
        if key == keys.H:
            game.show_family()
            self.screen = "family"
            return True
        if key == keys.E:
            game.eat()
            self._after_action()
        return True

    def _activate_settlement_choice(self):
        choice = self.settlement_index
        game = self.game
        if choice == 0:
            self._sell()
            return
        elif choice == 1:
            self.buy_open = True
            self.buy_index = 0
            return
        elif choice == 2:
            game.rest()
        elif choice == 3:
            self._open_court()
            return
        elif choice == 4:
            self._open_talk()
            return
        else:
            game.leave_settlement()
            self.screen = "map"
            return
        self._after_action()

    def _key_obituary(self, key, keys):
        if key == keys.H:
            self.game.show_family()
            self.screen = "family"
            return True
        if key in (keys.RETURN, keys.KP_ENTER, keys.ESCAPE):
            if self.game.line_ended:
                kept = self.game.house_name or self.house_name
                self.screen = "start"
                self.game = None
                self.house_name = kept or (slice_story_surnames()[0] if slice_story_surnames() else "")
                self.message = "Your line has ended. Name a new house."
                audio.play_music("title")
                return True
            self.game.start_heir()
            self.screen = "map"
            audio.play_music("title")
            # Let the title theme sit for the succession moment.
            self.title_hold_until = time.monotonic() + 3.0
            self._autosave()
            return True
        return True

    def _show_start_hints(self):
        if self.game is None:
            return
        self.game.maybe_show_hints()

    def _ensure_dialogue(self):
        if self.game is None:
            return None
        if self.dialogue is None or self.dialogue.game is not self.game:
            self.dialogue = DialogueController(self.game)
        return self.dialogue

    def _on_settlement_opened(self):
        """Open the right scene or bark when the player enters the village."""
        self._visit_dialogue_pending = False
        game = self.game
        if game is None or not game.player or not game.player["alive"]:
            return
        if game.screen == "obituary":
            return
        dialogue = self._ensure_dialogue()
        scene = settlement_entry_scene(game)
        game.settlement_visited = True
        if scene is None:
            greeting = pick_line(game, "reeve", "greeting")
            self.bark = dialogue.show_bark("reeve", greeting)
            self.bark_until = time.monotonic() + self.bark["seconds"]
            return
        if scene["kind"] == "heir":
            game.heir_greeting_done = True
            dialogue.open_talk(scene["npc"], heir=True)
        elif scene["kind"] == "birth":
            dialogue.open_birth()
        else:
            dialogue.open_talk(scene["npc"], first=True)
        self.dialogue_guard_until = time.monotonic() + INPUT_GUARD_SECONDS
        self.bark = None

    def _open_talk(self):
        game = self.game
        if game.player["married"]:
            self.talk_open = True
            self.talk_index = 0
            return
        self.talk_open = True
        self.talk_index = 0

    def _talk_choices(self):
        choices = ["reeve", "tavern_keeper", "smith"]
        if self.game.player.get("married"):
            choices.append("spouse")
        return choices

    def _key_talk(self, key, keys):
        choices = self._talk_choices()
        if key == keys.ESCAPE:
            self.talk_open = False
            return True
        if key == keys.UP:
            self.talk_index = (self.talk_index - 1) % max(1, len(choices))
            return True
        if key == keys.DOWN:
            self.talk_index = (self.talk_index + 1) % max(1, len(choices))
            return True
        number_keys = {
            keys.N1: 0, keys.N2: 1, keys.N3: 2, keys.N4: 3,
            keys.KP_1: 0, keys.KP_2: 1, keys.KP_3: 2, keys.KP_4: 3,
        }
        if key in number_keys and number_keys[key] < len(choices):
            self.talk_index = number_keys[key]
            self._start_talk(choices[self.talk_index])
            return True
        if key in (keys.RETURN, keys.KP_ENTER):
            self._start_talk(choices[self.talk_index])
            return True
        return True

    def _start_talk(self, npc):
        self.talk_open = False
        dialogue = self._ensure_dialogue()
        hours = self.game.hours
        reputation = self.game.player["reputation"]
        met = npc in (self.game.met_npcs or [])
        married_spouse = npc == "spouse" and bool(self.game.player.get("married"))
        # A married player's own spouse is never the heir-visit greeting.
        heir_line = self.game.generation > 1 and not met and not married_spouse
        dialogue.open_talk(npc, first=not met and not heir_line, heir=heir_line)
        self.dialogue_guard_until = time.monotonic() + INPUT_GUARD_SECONDS
        # Talking spends no time and never changes reputation.
        self.game.hours = hours
        self.game.player["reputation"] = reputation

    def _open_marriage_confirm(self, candidate_index, came_from="settlement"):
        dialogue = self._ensure_dialogue()
        dialogue.open_marriage(candidate_index, came_from=came_from)
        self.dialogue_guard_until = time.monotonic() + INPUT_GUARD_SECONDS

    def _key_dialogue(self, key, keys, repeat=False):
        dialogue = self.dialogue
        if dialogue.history_open:
            if key in (keys.L, keys.ESCAPE, keys.RETURN, keys.KP_ENTER):
                dialogue.history_open = False
            return True
        if self.show_help:
            if key in (keys.F1, keys.ESCAPE):
                self.show_help = False
            return True
        if key == keys.F1:
            self.show_help = True
            dialogue.auto_paused = True
            return True
        if key == keys.L:
            dialogue.history_open = True
            dialogue.auto_paused = True
            return True
        if key == keys.A:
            dialogue.toggle_auto()
            return True
        if repeat:
            return True
        if time.monotonic() < self.dialogue_guard_until and key not in (
            keys.L, keys.A, keys.F1, keys.M,
        ):
            return True
        if key == keys.X:
            dialogue.skip_seen()
            return True
        if dialogue.kind == "marriage":
            return self._key_marriage_dialogue(key, keys)
        if key == keys.ESCAPE:
            self._close_dialogue()
            return True
        if dialogue.on_reply_page():
            if key in (keys.UP, keys.W):
                dialogue.move_reply(-1)
                dialogue.auto_paused = True
                return True
            if key in (keys.DOWN, keys.S):
                dialogue.move_reply(1)
                dialogue.auto_paused = True
                return True
            number_keys = {
                keys.N1: 0, keys.N2: 1, keys.N3: 2, keys.N4: 3,
                keys.KP_1: 0, keys.KP_2: 1, keys.KP_3: 2, keys.KP_4: 3,
            }
            if key in number_keys:
                self._activate_reply(number_keys[key])
                return True
            if key in (keys.RETURN, keys.KP_ENTER):
                self._activate_reply(dialogue.reply_index)
                return True
            # Space does not choose a reply.
            return True
        if key in (keys.RETURN, keys.KP_ENTER, keys.SPACE):
            result = dialogue.advance()
            dialogue.auto_paused = True
            if result in ("closed", "married_home"):
                self._after_dialogue_closed(result)
            return True
        return True

    def _key_marriage_dialogue(self, key, keys):
        dialogue = self.dialogue
        facts = dialogue.snapshot().get("marriage") or {}
        ready = bool(facts.get("ready"))
        if key in (keys.ESCAPE, keys.B) or (key == keys.N2 and ready) or key == keys.KP_2:
            self._cancel_marriage()
            return True
        if not ready and key in (keys.N1, keys.KP_1, keys.RETURN, keys.KP_ENTER, keys.ESCAPE, keys.B):
            self._cancel_marriage()
            return True
        if ready and key in (keys.Y, keys.N1, keys.KP_1):
            self._confirm_marriage()
            return True
        if key in (keys.UP, keys.W, keys.DOWN, keys.S):
            dialogue.move_reply(1 if key in (keys.DOWN, keys.S) else -1)
            return True
        if key in (keys.RETURN, keys.KP_ENTER):
            if dialogue.reply_index == 0 and ready:
                self._confirm_marriage()
            else:
                self._cancel_marriage()
            return True
        return True

    def _cancel_marriage(self):
        came_from = self.dialogue.marriage_from if self.dialogue else "settlement"
        if self.dialogue:
            self.dialogue.close()
        if came_from == "chooser":
            self.court_open = True
        elif came_from == "talk":
            self._ensure_dialogue().open_talk("spouse", first=False)
        self.screen = self.game.screen

    def _confirm_marriage(self):
        dialogue = self.dialogue
        index = dialogue.candidate_index
        if self.game.marry(index):
            audio.play_slice_sfx("marriage")
            self._after_action()
            if self.game.player and not self.game.player["alive"]:
                dialogue.close()
                return
            dialogue.open_accept()
            self.dialogue_guard_until = time.monotonic() + INPUT_GUARD_SECONDS
        else:
            # Requirements changed: stay on the confirmation scene.
            dialogue.open_marriage(index, came_from=dialogue.marriage_from)

    def _activate_reply(self, index):
        dialogue = self.dialogue
        result = dialogue.choose(index)
        self.dialogue_guard_until = time.monotonic() + INPUT_GUARD_SECONDS
        if result == "court":
            self._open_court_from_talk()
            return
        if result == "open_trade":
            npc = dialogue.npc
            dialogue.close()
            if npc == "smith":
                self.buy_open = True
                self.buy_index = 0
            else:
                self.settlement_index = 0
            return
        if result == "buy_food":
            dialogue.close()
            self._buy("food")
            text = pick_line(self.game, "tavern_keeper", "buy_food")
            self.bark = dialogue.show_bark("tavern_keeper", text)
            self.bark_until = time.monotonic() + self.bark["seconds"]
            return
        if result in ("closed", "married_home"):
            self._after_dialogue_closed(result)
            return
        if result == "rumour":
            self._autosave()

    def _open_court_from_talk(self):
        if self.dialogue:
            self.dialogue.close()
        self._open_court()

    def _close_dialogue(self):
        result = self.dialogue.close() if self.dialogue else "closed"
        self._after_dialogue_closed(result)

    def _after_dialogue_closed(self, result):
        if result == "married_home":
            self.game.leave_settlement()
            self.screen = "map"
        else:
            self.screen = self.game.screen if self.game else self.screen
        # A queued birth may follow a first meeting.
        if (
            self.game
            and self.game.player
            and self.game.player["alive"]
            and self.game.screen == "settlement"
            and self.game.pending_birth
        ):
            self._ensure_dialogue().open_birth()
            self.dialogue_guard_until = time.monotonic() + INPUT_GUARD_SECONDS
        self._autosave()

    def _click_dialogue(self, event):
        """Mouse click on a reply, or continue a linear page."""
        cell = mouse_cell(event)
        if cell is None or self.dialogue is None:
            return
        x, y = cell
        dialogue = self.dialogue
        if dialogue.history_open:
            dialogue.history_open = False
            return
        if dialogue.kind == "marriage":
            if dialogue.on_reply_page() and 43 <= y <= 50:
                index = (y - 43) // 2
                self._key_marriage_dialogue(
                    tcod.event.KeySym.N1 if index == 0 else tcod.event.KeySym.N2,
                    tcod.event.KeySym,
                )
            return
        if dialogue.on_reply_page() and 43 <= y <= 50:
            index = (y - 43) // 2
            dialogue.reply_index = index
            self._activate_reply(index)
            return
        if not dialogue.on_reply_page():
            result = dialogue.advance()
            if result in ("closed", "married_home"):
                self._after_dialogue_closed(result)

    def tick_dialogue(self, now=None):
        """Advance Auto reading and expire a bark. Called from the event loop."""
        now = time.monotonic() if now is None else now
        if self.bark and now >= self.bark_until:
            self.bark = None
        dialogue = self.dialogue
        if not dialogue or not dialogue.active or not dialogue.auto or dialogue.auto_paused:
            return
        if dialogue.history_open or dialogue.on_reply_page():
            return
        if dialogue.page_index >= len(dialogue.pages) - 1 and not dialogue.replies:
            return
        wait = 3.0
        text = " ".join(dialogue.current_page())
        from charter_and_cinders.slice.dialogue import reading_seconds
        wait = reading_seconds(text, 3, 8)
        started = getattr(self, "_auto_page_started", now)
        if now - started >= wait:
            result = dialogue.advance()
            self._auto_page_started = now
            if result in ("closed", "married_home"):
                self._after_dialogue_closed(result)

    def _open_court(self):
        game = self.game
        if game.player["married"]:
            game.add_log("You are already married.")
            self._after_action()
            return
        candidates = game.court_candidates_ready()
        # Choosing a candidate only opens the confirmation scene.
        if len(candidates) <= 1:
            self._open_marriage_confirm(0)
            return
        self.court_open = True
        self.court_index = 0

    def _key_court(self, key, keys):
        game = self.game
        candidates = game.court_candidates_ready()
        if key == keys.ESCAPE:
            self.court_open = False
            return True
        if key == keys.UP:
            self.court_index = (self.court_index - 1) % max(1, len(candidates))
            return True
        if key == keys.DOWN:
            self.court_index = (self.court_index + 1) % max(1, len(candidates))
            return True
        number_keys = {
            keys.N1: 0, keys.N2: 1, keys.N3: 2, keys.N4: 3,
            keys.KP_1: 0, keys.KP_2: 1, keys.KP_3: 2,
        }
        if key in number_keys and number_keys[key] < len(candidates):
            self.court_index = number_keys[key]
            self.court_open = False
            self._open_marriage_confirm(self.court_index, came_from="chooser")
            return True
        if key in (keys.RETURN, keys.KP_ENTER):
            self.court_open = False
            self._open_marriage_confirm(self.court_index, came_from="chooser")
            return True
        return True

    def _key_buy(self, key, keys):
        items = ("food", "tool", "weapon", "bandage")
        if key == keys.ESCAPE:
            self.buy_open = False
            return True
        if key == keys.UP:
            self.buy_index = (self.buy_index - 1) % len(items)
            return True
        if key == keys.DOWN:
            self.buy_index = (self.buy_index + 1) % len(items)
            return True
        shortcuts = {keys.D: 0, keys.T: 1, keys.W: 2, keys.B: 3, keys.N1: 0, keys.N2: 1, keys.N3: 2, keys.N4: 3}
        if key in shortcuts:
            self.buy_index = shortcuts[key]
            self._buy(items[self.buy_index])
            return True
        if key in (keys.RETURN, keys.KP_ENTER):
            self._buy(items[self.buy_index])
            return True
        return True

    def _key_confirm_quit(self, key, keys):
        if key in (keys.Y, keys.RETURN, keys.KP_ENTER):
            self.confirm_quit = False
            self._autosave()
            return False
        self.confirm_quit = False
        self.message = "Still playing. Autosave kept."
        return True

    def _sell(self):
        earned = self.game.sell_all()
        if earned:
            audio.play_slice_sfx("sell")
            text = pick_line(self.game, "reeve", "sell")
            dialogue = self._ensure_dialogue()
            self.bark = dialogue.show_bark("reeve", text)
            self.bark_until = time.monotonic() + self.bark["seconds"]
        self._after_action()

    def _buy(self, item):
        if self.game.buy(item):
            audio.play_slice_sfx("buy")
            npc = "tavern_keeper" if item == "food" else "smith"
            key = "buy_food" if item == "food" else "buy"
            text = pick_line(self.game, npc, key)
            dialogue = self._ensure_dialogue()
            self.bark = dialogue.show_bark(npc, text)
            self.bark_until = time.monotonic() + self.bark["seconds"]
        self._after_action()

    def _marry(self, candidate_index):
        if self.game.marry(candidate_index):
            audio.play_slice_sfx("marriage")
        self._after_action()

    def _after_action(self):
        game = self.game
        self._play_combat_hits()
        self._play_birth_stings()
        if game.player and game.player["alive"]:
            game.maybe_show_hints()
        if game.log:
            self.message = game.log[-1]
        self.screen = game.screen
        if game.player and not game.player["alive"]:
            if self.dialogue:
                self.dialogue.close()
            self.bark = None
            audio.play_slice_sfx("death")
            audio.play_music("title")
        elif game.screen == "settlement" and self._visit_dialogue_pending:
            self._on_settlement_opened()
        self._autosave()

    def _play_birth_stings(self):
        """Play the birth sting at about 80% volume for each new child."""
        game = self.game
        if game is None:
            return
        births = int(getattr(game, "births_this_action", 0) or 0)
        game.births_this_action = 0
        for _ in range(births):
            audio.play_slice_sfx("birth", volume=audio.BIRTH_STING_VOLUME)

    def _play_combat_hits(self):
        """Play a hit sound for every damaging blow since the last action."""
        game = self.game
        if game is None:
            return
        hits = int(getattr(game, "combat_hits", 0) or 0)
        game.combat_hits = 0
        for _ in range(hits):
            audio.play_slice_hit()

    def maybe_finish_succession_music(self):
        """After a few seconds on the map, leave the title theme for ambience."""
        if self.title_hold_until is None:
            return
        if time.monotonic() >= self.title_hold_until:
            self._finish_succession_music()

    def _finish_succession_music(self):
        if self.title_hold_until is None:
            return
        self.title_hold_until = None
        audio.play_music("amb_local", fade_ms=0)

    def _autosave(self):
        if self.game is not None:
            save_game(self.game.to_dict())

    # -- drawing ------------------------------------------------------------

    def _draw_start(self, console):
        """Screen 1: house name and chosen home, in the shared 96 x 54 frame."""
        self._draw_world_home(console)
        self._draw_frame(console, "New house", "Choose a home")
        console.print(1, 0, clip("[3 WORLD]  Choose a home", 56), fg=HEADING, bg=STATUS_BG)
        panel = [
            "START A HOUSE",
            "────────────────────────────────────",
            "HOUSE NAME",
            f"[{self.house_name}_]",
            "Type a name or choose a suggestion.",
            "F5 Next suggested surname",
            "────────────────────────────────────",
            "HOME",
            f"{_tier_glyph(self.settlement.tier)} {self.settlement.name} - {self.settlement.tier_name}",
            f"Tile {self.settlement.x}, {self.settlement.y}",
            "+ Can start here",
            "",
            "FOUNDER",
            "Human | Age 16",
            "",
            f"Coin {slice_config()['player']['start_coin']} | Start age 16",
            "────────────────────────────────────",
            "> Start house",
            "  Back",
            "────────────────────────────────────",
            "One autosave slot.",
            "Death is permanent for each",
            "character. Your house continues",
            "through an heir.",
        ]
        if self.save_data:
            panel.append("C Continue saved house")
        self._print_panel(console, panel)
        self._print_log(console, [self.message, "Select a hamlet or village to start."])
        self._print_legend(console, "START", [
            "∙ Hamlet   o Village   (available)",
            "O Town     ☼ City      Ω Capital",
            "Town, city, capital: unavailable",
            "> Selected settlement",
        ])
        console.print(1, FOOTER_ROW, clip(
            "Type name  F5 Surname  Enter Start house  C Continue  Esc Back",
            WINDOW_COLUMNS - 2,
        ), fg=TEXT, bg=STATUS_BG)

    def tiles_on(self):
        """Tiles when the player asked for them and the sheet loaded."""
        return bool(self.use_tiles) and tiles_ready()

    def toggle_tiles(self):
        """Switch the local map between pixel tiles and text glyphs."""
        self.use_tiles = not self.use_tiles
        set_tiles_chosen(self.use_tiles)
        if self.use_tiles and not tiles_ready():
            self.message = "The tile sheet is missing, so the map stays in text."
        elif self.use_tiles:
            self.message = "Pixel tiles on. Press T for text."
        else:
            self.message = "Text glyphs on. Press T for tiles."
        if self.game is not None:
            self.game.add_log(self.message)

    def _blank_tile_cell(self, console, sx, sy):
        console.ch[sy, sx] = ord(" ")
        console.fg[sy, sx] = TILE_MAP_BG
        console.bg[sy, sx] = TILE_MAP_BG

    def _draw_map(self, console):
        game = self.game
        local = game.local_map
        cam_x, cam_y = _camera(game.player["x"], game.player["y"], local["width"], local["height"])
        cfg = slice_config()
        tiles = self.tiles_on()
        seed = getattr(game, "house_seed", self.seed) or self.seed
        building_cells = set()
        if tiles:
            building = building_tile_name(self.settlement)
            if has_tile(building):
                left, top = building_origin(local["home_x"], local["home_y"], building)
                info_b = tile_info(building) or {"w": 3, "h": 3}
                for dy in range(int(info_b.get("h", 1))):
                    for dx in range(int(info_b.get("w", 1))):
                        building_cells.add((left + dx, top + dy))
        for row in range(MAP_HEIGHT):
            for col in range(MAP_WIDTH):
                x = cam_x + col
                y = cam_y + row
                sx = MAP_LEFT + col
                sy = MAP_TOP + row
                if not (0 <= x < local["width"] and 0 <= y < local["height"]):
                    continue
                terrain = local["terrain"][y][x]
                colour = terrain_colour(terrain)
                bg = tuple(c * 42 // 100 for c in colour)
                fg = tuple(min(255, c * 55 // 100 + 110) for c in colour)
                glyph = terrain_glyph(terrain)
                if local["river"][y][x]:
                    glyph = "~"
                    fg = (170, 220, 255)
                    bg = (28, 70, 130)
                node = local["resources"][y][x]
                hide_glyph = False
                resource_tiled = (
                    node is not None and tiles and has_tile(f"resource.{node['kind']}")
                )
                if tiles:
                    ground = local_ground_name(local, x, y, seed)
                    hide_glyph = has_tile(ground) or (x, y) in building_cells
                    if resource_tiled:
                        hide_glyph = True
                    elif node is not None:
                        # The ground tile is there, but this resource has no sprite.
                        hide_glyph = False
                if node is not None and not resource_tiled:
                    info = cfg["resources"][node["kind"]]
                    glyph = info["glyph"]
                    fg = tuple(info["colour"])
                    if info.get("background"):
                        bg = tuple(info["background"])
                if x == local["home_x"] and y == local["home_y"] and not (
                    tiles and has_tile(building_tile_name(self.settlement))
                ):
                    glyph = cfg["settlement_glyph"]
                    fg = tuple(cfg["settlement_colour"])
                    bg = tuple(cfg["settlement_background"])
                    # The ground tile is there, but the cottage sprite is missing.
                    hide_glyph = False
                if hide_glyph:
                    self._blank_tile_cell(console, sx, sy)
                    continue
                console.ch[sy, sx] = ord(glyph)
                console.fg[sy, sx] = fg
                console.bg[sy, sx] = bg
        for enemy in local["enemies"]:
            if enemy["hp"] <= 0:
                continue
            sx = MAP_LEFT + enemy["x"] - cam_x
            sy = MAP_TOP + enemy["y"] - cam_y
            if MAP_LEFT <= sx < MAP_LEFT + MAP_WIDTH and MAP_TOP <= sy < MAP_TOP + MAP_HEIGHT:
                if tiles and has_tile(f"enemy.{enemy['kind']}"):
                    self._blank_tile_cell(console, sx, sy)
                    continue
                info = cfg["enemies"][enemy["kind"]]
                console.ch[sy, sx] = ord(info["glyph"])
                console.fg[sy, sx] = tuple(info["colour"])
                if info.get("background"):
                    console.bg[sy, sx] = tuple(info["background"])
        px = MAP_LEFT + game.player["x"] - cam_x
        py = MAP_TOP + game.player["y"] - cam_y
        if MAP_LEFT <= px < MAP_LEFT + MAP_WIDTH and MAP_TOP <= py < MAP_TOP + MAP_HEIGHT:
            if tiles and has_tile("player"):
                self._blank_tile_cell(console, px, py)
            else:
                console.ch[py, px] = ord(cfg["player_glyph"])
                console.fg[py, px] = tuple(cfg["player_colour"])
        place = f"Near {self.settlement.name}"
        if self.game.at_home():
            place = f"Home - {self.settlement.name}"
        if self.game.screen == "settlement":
            place = f"{self.settlement.name} - Visiting"
        self._draw_frame(console, f"House {self.game.house_name}", place)
        if self.game.screen == "settlement":
            self._draw_settlement_panel(console)
        elif self.game.screen == "obituary":
            self._draw_obituary_panel(console)
        else:
            self._draw_panel(console)
        self._print_log(console, self.game.log)
        self._print_local_legend(console)
        hints = "Arrows/WASD/numpad Move  G Gather  F Flee  H Family  T Tiles  Esc Quit"
        if self.game.screen == "settlement":
            hints = "↑/↓ Choose  Enter Open  S Sell  N Talk  C Marry  Esc Leave"
            if self.buy_open:
                hints = "1-4 Buy item  Enter Buy  Esc Back"
        if self.game.screen == "obituary" and self.game.line_ended:
            hints = "Enter Start house  F5 Surname  H Family  Esc Back"
        console.print(1, FOOTER_ROW, clip(hints, WINDOW_COLUMNS - 2), fg=TEXT, bg=STATUS_BG)

    def _draw_frame(self, console, right, middle):
        console.draw_rect(0, 0, WINDOW_COLUMNS, 1, ord(" "), bg=STATUS_BG)
        console.print(1, 0, clip(f"[1 LOCAL]  {middle}", 56), fg=HEADING, bg=STATUS_BG)
        console.print(60, 0, clip(right, 35), fg=TEXT, bg=STATUS_BG)
        console.draw_rect(0, 47, WINDOW_COLUMNS, 1, ord("─"), fg=(70, 70, 88), bg=PANEL_BG)
        console.ch[47, 58] = ord("┼")
        console.draw_rect(0, LOG_TOP, WINDOW_COLUMNS, LOG_ROWS, ord(" "), bg=PANEL_BG)
        console.draw_rect(0, FOOTER_ROW, WINDOW_COLUMNS, 1, ord(" "), bg=STATUS_BG)
        console.draw_rect(58, 1, 1, MAP_HEIGHT, ord("│"), fg=(70, 70, 88), bg=PANEL_BG)

    def _draw_panel(self, console):
        p = self.game.player
        cfg = slice_config()
        console.draw_rect(PANEL_LEFT, 1, PANEL_WIDTH, MAP_HEIGHT, ord(" "), bg=PANEL_BG)
        tabs = "[Overview]  C Details  I Inventory"
        if self.panel_mode == "details":
            tabs = " Overview  [C Details]  I Inventory"
        elif self.panel_mode == "inventory":
            tabs = " Overview   C Details  [I Inventory]"
        lines = [
            tabs,
            f"{p['name']} {self.game.house_name}",
            f"House {self.game.house_name} | Generation {self.game.generation}",
            "────────────────────────────────────",
            f"HP     {_bar(p['hp'], p['max_hp'])} {p['hp']}/{p['max_hp']}",
            f"Hunger {_bar(self.game.hunger_meter(), 20, 20)} {self.game.hunger_meter()}/20",
            f"Age {p['age']:<12} Coin {p['coin']}",
            f"Reputation {p['reputation']}",
            "────────────────────────────────────",
            f"INVENTORY          Weight {self.game.carried_weight()}/{self.game.weight_limit()}",
        ]
        kinds = list(cfg["resources"].items())
        lines.append(
            f"{kinds[0][1]['glyph']} {kinds[0][1]['name']} {p['inventory'][kinds[0][0]]:<4} "
            f"{kinds[1][1]['glyph']} {kinds[1][1]['name']} {p['inventory'][kinds[1][0]]}"
        )
        lines.append(
            f"{kinds[2][1]['glyph']} {kinds[2][1]['name']} {p['inventory'][kinds[2][0]]:<4} "
            f"{kinds[3][1]['glyph']} {kinds[3][1]['name']} {p['inventory'][kinds[3][0]]}"
        )
        lines.append(f"{kinds[4][1]['glyph']} {kinds[4][1]['name']} {p['inventory'][kinds[4][0]]:<4} Food {p['food']}")
        tool = "Iron axe" if p["has_tool"] else "Old axe"
        weapon = "Short sword" if p["has_weapon"] else "Knife"
        lines.append(f"Tool: {tool}     Bandage {p['bandages']}")
        lines.append(f"Weapon: {weapon}")
        lines.append("────────────────────────────────────")
        if self.panel_mode == "details":
            trait = trait_by_name(p["trait"]) if p["trait"] else None
            lines.extend([
                "CHARACTER DETAILS",
                "Human | Peasant",
                f"Trait: {p['trait'] or 'None'}",
            ])
            if trait:
                lines.append(clip(trait["flavour"], PANEL_WIDTH))
                lines.append(clip(trait["effect"], PANEL_WIDTH))
            lines.append(f"Gathering {p['gathering']} | Fighting {p['fighting']}")
            lines.append("Marriage: Court/Marry at home")
            if self.game.is_starving():
                lines.append("Starving")
        else:
            lines.append(f"Gathering {p['gathering']}       Fighting {p['fighting']}")
            lines.append(f"Trait: {p['trait'] or 'None'}")
            if self.game.is_starving():
                lines.append("Starving")
            lines.append(f"Spouse: {p['spouse'] or 'None'}")
            heir = p["child_name"] if p["has_child"] else "None yet"
            lines.append(f"! Heir: {heir}" if not p["has_child"] else f"Heir: {heir}")
            lines.append("────────────────────────────────────")
            lines.append("GOAL")
            lines.append("Gather goods, then sell them in")
            lines.append(f"{self.settlement.name}.")
            lines.append("Marry and raise a child for an heir.")
            lines.append("────────────────────────────────────")
            lines.append("NEARBY")
            lines.extend(self._nearby_lines())
            lines.append("────────────────────────────────────")
            lines.append("ACTIONS")
            lines.append("> Move: walk or bump to fight")
            lines.append("  G Gather    E Eat    B Bandage")
            lines.append("  F Flee    H Family    I Inventory")
        self._print_panel(console, lines)

    def _nearby_lines(self):
        game = self.game
        p = game.player
        lines = []
        node = game.local_map["resources"][p["y"]][p["x"]]
        if node:
            name = slice_config()["resources"][node["kind"]]["name"]
            glyph = slice_config()["resources"][node["kind"]]["glyph"]
            lines.append(f"{glyph} {name}           under player")
        if game.at_home():
            lines.append(f"{slice_config()['settlement_glyph']} {self.settlement.name}        here (home)")
        nearest = None
        best = 99
        for enemy in game.local_map["enemies"]:
            if enemy["hp"] <= 0:
                continue
            dist = max(abs(enemy["x"] - p["x"]), abs(enemy["y"] - p["y"]))
            if dist < best:
                best = dist
                nearest = enemy
        if nearest is not None and best <= game.sight_radius():
            info = slice_config()["enemies"][nearest["kind"]]
            lines.append(f"{info['glyph']} {info['name']:<16} {best} away")
        elif not lines:
            lines.append("No enemies nearby.")
        return lines[:6]

    def _draw_settlement_panel(self, console):
        p = self.game.player
        s = self.settlement
        console.draw_rect(PANEL_LEFT, 1, PANEL_WIDTH, MAP_HEIGHT, ord(" "), bg=PANEL_BG)
        choices = [
            ("> Sell" if self.settlement_index == 0 else "  Sell", "   Sell gathered resources"),
            ("> Buy" if self.settlement_index == 1 else "  Buy", "   Food, tool, weapon, bandage"),
            ("> Rest" if self.settlement_index == 2 else "  Rest", "   Restore HP; passes 1 day"),
            ("> Court/Marry" if self.settlement_index == 3 else "  Court/Marry", "   Needs coin and reputation"),
            ("> Talk" if self.settlement_index == 4 else "  Talk", "   Speak with village folk"),
            ("> Leave settlement" if self.settlement_index == 5 else "  Leave settlement", "   Return to the local map"),
        ]
        marry = "+ Ready to marry" if (
            not p["married"]
            and p["coin"] >= slice_config()["marriage"]["coin_cost"]
            and p["reputation"] >= self.game.marriage_reputation_needed()
        ) else "x Not ready to marry"
        lines = [
            "[Visit]  Settlement  Tile",
            f"{slice_config()['settlement_glyph']} {s.name}",
            f"{s.tier_name}",
            f"Population: {int(s.population)}",
            f"Buildings: {', '.join(s.buildings) if s.buildings else 'none'}",
            f"Happiness: {int(s.happiness)}/100",
            "────────────────────────────────────",
            f"Coin {p['coin']:<12} Reputation {p['reputation']}",
            f"HP {p['hp']}/{p['max_hp']:<10} Hunger {self.game.hunger_meter()}/20",
        ]
        if self.game.is_starving():
            lines.append("Starving")
        lines.extend([
            f"Weight {self.game.carried_weight()}/{self.game.weight_limit()}",
            "────────────────────────────────────",
        ])
        for title, detail in choices:
            lines.append(title)
            lines.append(clip(detail, PANEL_WIDTH))
        lines.append(f"   {marry}")
        lines.append("────────────────────────────────────")
        lines.append("FAMILY")
        lines.append(f"Spouse: {p['spouse'] or 'None'}")
        lines.append("! Heir: None yet" if not p["has_child"] else f"Heir: {p['child_name']}")
        lines.append("────────────────────────────────────")
        lines.append("GOAL")
        lines.append("Sell your goods and buy food.")
        lines.append("D food  T tool  W weapon  B bandage")
        self._print_panel(console, lines)
        # Visiting notice over the map, as in the wireframe.
        left, top, width, height = 10, 15, 38, 6
        console.draw_frame(left, top, width, height, fg=HEADING, bg=(16, 14, 12))
        console.print(left + 2, top + 1, clip(f"You are visiting {s.name}.", width - 4), fg=TEXT, bg=(16, 14, 12))
        console.print(left + 2, top + 2, "Choose from the menu on the right.", fg=TEXT, bg=(16, 14, 12))
        console.print(left + 2, top + 3, "Esc or Leave: back to the local map.", fg=MUTED, bg=(16, 14, 12))
        if self.court_open:
            self._draw_court(console)
        if self.talk_open:
            self._draw_talk(console)
        if self.buy_open:
            self._draw_buy(console)

    def _draw_court(self, console):
        candidates = self.game.court_candidates_ready()
        left, top, width, height = 8, 10, 42, 12
        console.draw_frame(left, top, width, height, fg=HEADING, bg=(16, 14, 12))
        console.print(left + 2, top + 1, "COURT / MARRY", fg=HEADING, bg=(16, 14, 12))
        console.print(left + 2, top + 2, "Choose a candidate:", fg=TEXT, bg=(16, 14, 12))
        for i, person in enumerate(candidates[:3]):
            mark = ">" if i == self.court_index else " "
            line = f"{mark} {i + 1}  {person['name']}  {person['trait']}"
            console.print(left + 2, top + 4 + i, clip(line, width - 4), fg=TEXT, bg=(16, 14, 12))
        console.print(left + 2, top + 8, "1-3 or Enter to choose. Esc cancels.", fg=MUTED, bg=(16, 14, 12))

    def _draw_talk(self, console):
        choices = self._talk_choices()
        names = {
            "reeve": "Reeve",
            "tavern_keeper": "Tavern keeper",
            "smith": "Smith",
            "spouse": self.game.player.get("spouse") or "Spouse",
        }
        left, top, width, height = 8, 10, 42, 12
        console.draw_frame(left, top, width, height, fg=HEADING, bg=(16, 14, 12))
        console.print(left + 2, top + 1, "TALK", fg=HEADING, bg=(16, 14, 12))
        console.print(left + 2, top + 2, "Choose someone to speak with:", fg=TEXT, bg=(16, 14, 12))
        for i, npc in enumerate(choices):
            mark = ">" if i == self.talk_index else " "
            line = f"{mark} {i + 1}  {names.get(npc, npc)}"
            console.print(left + 2, top + 4 + i, clip(line, width - 4), fg=TEXT, bg=(16, 14, 12))
        console.print(left + 2, top + 9, "1-4 or Enter to talk. Esc back.", fg=MUTED, bg=(16, 14, 12))

    def _draw_buy(self, console):
        game = self.game
        prices = (
            ("Food", game.buy_price(slice_config()["economy"]["food_price"])),
            ("Better tool", game.buy_price(slice_config()["economy"]["tool_price"])),
            ("Weapon", game.buy_price(slice_config()["economy"]["weapon_price"])),
            ("Bandage", game.buy_price(slice_config()["economy"]["bandage_price"])),
        )
        left, top, width, height = 8, 10, 42, 12
        console.draw_frame(left, top, width, height, fg=HEADING, bg=(16, 14, 12))
        console.print(left + 2, top + 1, "BUY", fg=HEADING, bg=(16, 14, 12))
        console.print(left + 2, top + 2, "Choose an item:", fg=TEXT, bg=(16, 14, 12))
        for i, (name, price) in enumerate(prices):
            mark = ">" if i == self.buy_index else " "
            line = f"{mark} {i + 1}  {name}  {price} coin"
            console.print(left + 2, top + 4 + i, clip(line, width - 4), fg=TEXT, bg=(16, 14, 12))
        console.print(left + 2, top + 9, "1-4 or Enter to buy. Esc cancels.", fg=MUTED, bg=(16, 14, 12))

    def _draw_confirm_quit(self, console):
        left, top, width, height = 18, 20, 44, 6
        console.draw_frame(left, top, width, height, fg=HEADING, bg=(16, 14, 12))
        console.print(left + 2, top + 1, "Quit to the title?", fg=HEADING, bg=(16, 14, 12))
        console.print(left + 2, top + 2, "The autosave is kept.", fg=TEXT, bg=(16, 14, 12))
        console.print(left + 2, top + 3, "Y quit    N stay", fg=MUTED, bg=(16, 14, 12))

    def _draw_obituary(self, console):
        self._draw_obituary_panel(console)

    def _draw_obituary_panel(self, console):
        obit = self.game.obituary or {}
        left, top, width, height = 4, 3, 50, 28
        console.draw_frame(left, top, width, height, fg=HEADING, bg=(16, 14, 12))
        title = "YOUR LINE HAS ENDED" if self.game.line_ended else "OBITUARY"
        console.print(left + 2, top + 1, title, fg=HEADING, bg=(16, 14, 12))
        console.print(left + 2, top + 3, clip(f"{obit.get('name', '')} {self.game.house_name}", width - 4), fg=TEXT, bg=(16, 14, 12))
        console.print(left + 2, top + 4, f"House {self.game.house_name} | Generation {obit.get('generation', 1)}", fg=TEXT, bg=(16, 14, 12))
        console.print(left + 2, top + 6, f"Age at death: {obit.get('age', 0)}", fg=TEXT, bg=(16, 14, 12))
        console.print(left + 2, top + 7, clip(f"Cause: {obit.get('cause', '')}", width - 4), fg=TEXT, bg=(16, 14, 12))
        _print_wrapped(console, left + 2, top + 9, obit.get("text", ""), width - 4, bg=(16, 14, 12))
        console.print(left + 2, top + 16, "DEEDS", fg=HEADING, bg=(16, 14, 12))
        console.print(left + 2, top + 17, f"Resources gathered: {self.game.gathered_count}", fg=TEXT, bg=(16, 14, 12))
        console.print(left + 2, top + 18, f"Enemies defeated: {self.game.kills}", fg=TEXT, bg=(16, 14, 12))
        console.print(left + 2, top + 19, clip(f"Noted: {obit.get('deed', '')}", width - 4), fg=TEXT, bg=(16, 14, 12))
        console.print(left + 2, top + 21, f"Coin left: {obit.get('coin', 0)}", fg=TEXT, bg=(16, 14, 12))
        console.print(left + 2, top + 22, f"House Legacy: {self.game.legacy}", fg=TEXT, bg=(16, 14, 12))
        console.print(left + 2, top + 24, "H View family tree", fg=MUTED, bg=(16, 14, 12))

        console.draw_rect(PANEL_LEFT, 1, PANEL_WIDTH, MAP_HEIGHT, ord(" "), bg=PANEL_BG)
        if self.game.line_ended:
            lines = [
                "YOUR LINE HAS ENDED",
                "────────────────────────────────────",
                f"House {self.game.house_name} has no heir.",
                "This run is over.",
                "────────────────────────────────────",
                f"GENERATIONS: {len(self.game.family)}",
            ]
            for person in self.game.family[-6:]:
                lines.append(f"{person['generation']} {person['name']} {self.game.house_name}")
            lines.extend([
                f"Final Legacy: {self.game.legacy}",
                "────────────────────────────────────",
                "> Start a new house",
                "  View family tree",
            ])
        else:
            heir = self.game.pending_heir or {}
            items = heir.get("items") or {}
            gear = inherited_item_text(items)
            lines = [
                "SUCCESSION",
                "────────────────────────────────────",
                "YOUR HEIR",
                f"{heir.get('name', '')} {self.game.house_name}",
                f"Child of {obit.get('name', '')} | Age 16",
                f"Human | Generation {heir.get('generation', 2)}",
                "────────────────────────────────────",
                "INHERITANCE",
                f"Coin: {heir.get('coin', 0)} (50% of {obit.get('coin', 0)})",
                "All items, carried and stored:",
                *(_wrap_panel(gear)),
                f"Reputation: {heir.get('reputation', 0)} (50%)",
                "Skills reset to base.",
                f"+1 {heir.get('taught_skill', 'gathering')} from a parent",
                f"Trait: {heir.get('trait', '')}",
                "────────────────────────────────────",
                "CONTINUES AT HOME",
                f"{slice_config()['settlement_glyph']} {self.settlement.name}",
                "────────────────────────────────────",
                f"> Continue as {heir.get('name', '')}",
                "  View family tree",
                "",
                "Death is permanent.",
                "Your house has been autosaved.",
            ]
        self._print_panel(console, lines)

    def _draw_family(self, console):
        console.clear()
        self._draw_frame(console, f"HOUSE {self.game.house_name}", "FAMILY TREE")
        console.draw_rect(0, 1, 58, MAP_HEIGHT, ord(" "), bg=(12, 10, 8))
        console.print(2, 2, f"FAMILY TREE - House {self.game.house_name}", fg=HEADING)
        console.print(2, 3, "Ancestors at the top; latest heir at the bottom.", fg=MUTED)
        people = family_tree_people(self.game)
        if people:
            self.family_index = min(self.family_index, len(people) - 1)
        lines = family_tree_lines(people, self.game.house_name, self.family_index)
        row = 5
        max_row = 41
        start = _family_scroll_start(lines, self.family_index, max_row - row)
        visible = lines[start:]
        hidden_below = 0
        for line in visible:
            if row >= max_row:
                hidden_below += 1
                continue
            console.print(2, row, clip(line, 54), fg=TEXT)
            row += 1
        hidden_above = start
        if hidden_above or hidden_below:
            more = hidden_above + hidden_below
            console.print(2, min(row, max_row), f"+{more} more", fg=MUTED)
        heir_line = "Heir: None yet"
        if self.game.player and self.game.player["has_child"]:
            heir_line = f"Heir: {self.game.player['child_name']}"
        console.print(2, 42, heir_line, fg=TEXT)
        console.print(2, 45, "↑/↓ Select    H / Esc Back", fg=MUTED)

        selected = people[self.family_index] if people else None
        lines = [
            f"HOUSE {self.game.house_name}",
            f"Home: {slice_config()['settlement_glyph']} {self.settlement.name}",
            f"Generation {self.game.generation}",
            f"Legacy {self.game.legacy}",
            "────────────────────────────────────",
            "SELECTED PERSON",
        ]
        if selected:
            lines.append(f"{selected['name']} {self.game.house_name}")
            state = "Alive" if selected.get("alive") else "† Dead"
            lines.append(f"Generation {selected['generation']} | {state}")
            lines.append("Human")
            if selected.get("cause"):
                lines.append(clip(f"Cause: {selected['cause']}", PANEL_WIDTH))
            lines.append("────────────────────────────────────")
            lines.append(f"Trait: {selected.get('trait') or 'None'}")
            lines.append("────────────────────────────────────")
            lines.append("SPOUSE")
            lines.append(selected.get("spouse") or "None")
        lines.append("────────────────────────────────────")
        lines.append("> Back to previous screen")
        lines.append("Esc Back")
        self._print_panel(console, lines)
        self._print_log(console, self.game.log)
        self._print_local_legend(console)
        console.print(1, FOOTER_ROW, "↑/↓ Choose person  H / Esc Back  M Mute", fg=TEXT, bg=STATUS_BG)

    def _print_panel(self, console, lines):
        console.draw_rect(PANEL_LEFT, 1, PANEL_WIDTH, MAP_HEIGHT, ord(" "), bg=PANEL_BG)
        for i, line in enumerate(lines[:MAP_HEIGHT]):
            colour = HEADING if i == 0 or str(line).startswith(">") else TEXT
            console.print(PANEL_LEFT, 1 + i, clip(str(line), PANEL_WIDTH), fg=colour, bg=PANEL_BG)

    def _print_log(self, console, entries):
        console.print(1, LOG_TOP, "MESSAGE LOG", fg=HEADING, bg=PANEL_BG)
        shown = list(entries)[-4:]
        for i, line in enumerate(shown):
            colour = (255, 180, 120) if str(line).startswith("!") else TEXT
            console.print(1, LOG_TOP + 1 + i, clip(str(line), 56), fg=colour, bg=PANEL_BG)

    def _print_legend(self, console, title, lines):
        console.print(PANEL_LEFT, LOG_TOP, clip(f"LEGEND: {title}", PANEL_WIDTH), fg=HEADING, bg=PANEL_BG)
        for i, line in enumerate(lines[:4]):
            console.print(PANEL_LEFT, LOG_TOP + 1 + i, clip(line, PANEL_WIDTH), fg=TEXT, bg=PANEL_BG)

    def _print_local_legend(self, console):
        cfg = slice_config()
        self._print_legend(console, "LOCAL", [
            f"{cfg['resources']['wood']['glyph']} Wood  {cfg['resources']['stone']['glyph']} Stone  {cfg['resources']['herbs']['glyph']} Herbs  {cfg['resources']['ore']['glyph']} Ore",
            f"{cfg['resources']['meat_hide']['glyph']} Meat/Hide  @ You  {cfg['settlement_glyph']} {self.settlement.name}",
            "w Wolf  h Bandit  B Blighted Boar",
            "T Woods . Grass n Hills ~ River",
        ])

    def _draw_world_home(self, console):
        """Draw a world-map window around the chosen home."""
        world = self.world
        cx, cy = self.settlement.x, self.settlement.y
        cam_x = max(0, min(cx - MAP_WIDTH // 2, max(0, world.width - MAP_WIDTH)))
        cam_y = max(0, min(cy - MAP_HEIGHT // 2, max(0, world.height - MAP_HEIGHT)))
        from charter_and_cinders.world import TERRAIN_TYPES
        for row in range(MAP_HEIGHT):
            for col in range(MAP_WIDTH):
                x = cam_x + col
                y = cam_y + row
                if not (0 <= x < world.width and 0 <= y < world.height):
                    continue
                terrain = TERRAIN_TYPES[int(world.terrain[y, x])]
                colour = tuple(terrain["colour"])
                bg = tuple(c * 42 // 100 for c in colour)
                fg = tuple(min(255, c * 55 // 100 + 110) for c in colour)
                glyph = terrain["symbol"]
                if world.river[y, x]:
                    glyph = "~"
                    fg = (170, 220, 255)
                console.ch[MAP_TOP + row, MAP_LEFT + col] = ord(glyph)
                console.fg[MAP_TOP + row, MAP_LEFT + col] = fg
                console.bg[MAP_TOP + row, MAP_LEFT + col] = bg
        sx = MAP_LEFT + cx - cam_x
        sy = MAP_TOP + cy - cam_y
        if MAP_LEFT <= sx < MAP_LEFT + MAP_WIDTH and MAP_TOP <= sy < MAP_TOP + MAP_HEIGHT:
            console.ch[sy, sx] = ord(_tier_glyph(self.settlement.tier))
            console.fg[sy, sx] = (225, 205, 160)
            if sx > MAP_LEFT:
                console.ch[sy, sx - 1] = ord(">")
                console.fg[sy, sx - 1] = HEADING

    def _draw_help(self, console):
        lines = [
            "SLICE HELP  [F1]",
            "",
            "Arrows / WASD / numpad      move",
            "G                           gather",
            "Bump an enemy               attack",
            "Enter                       settlement menu",
            "I                           inventory",
            "F                           flee",
            "H                           family tree",
            "E                           eat food",
            "T                           tiles or text map",
            "Esc                         back",
            "",
            "In the village: S sell, D food, T tool,",
            "W weapon, B bandage, R rest, C marry,",
            "N talk. Dialogue: Enter continue, 1-4 reply,",
            "L history, A auto, X skip seen, Esc leave.",
            "",
            "F1 or Esc closes this help.",
        ]
        left, top, width = 20, 10, 52
        console.draw_frame(left, top, width, len(lines) + 2, fg=HEADING, bg=(10, 10, 16))
        for i, line in enumerate(lines):
            colour = HEADING if i == 0 else TEXT
            console.print(left + 2, top + 1 + i, clip(line, width - 4), fg=colour, bg=(10, 10, 16))


    def present(self, context, console, tileset):
        """Show text, or text plus pixel tiles on the local map."""
        if self.dialogue_open():
            present_dialogue(context, console, self.dialogue.snapshot())
            return
        if self.game is None or self.screen == "start" or not self.tiles_on():
            present_console(context, console)
            return
        if self.game.screen == "family":
            present_console(context, console)
            return
        game = self.game
        local = game.local_map
        cam_x, cam_y = _camera(game.player["x"], game.player["y"], local["width"], local["height"])

        def paint(pixels):
            paint_local_tiles(
                pixels, game, cam_x, cam_y, MAP_LEFT, MAP_TOP, MAP_WIDTH, MAP_HEIGHT
            )

        pixels = compose_map_tiles(console, tileset, paint)
        present_pixels(context, pixels)

    def render_pixels(self, console, tileset):
        """RGBA picture of the current screen, used by the screenshot tools."""
        if self.dialogue_open():
            return tileset.render(console)
        if self.game is None or self.screen == "start" or not self.tiles_on():
            return tileset.render(console)
        if self.game.screen == "family":
            return tileset.render(console)
        game = self.game
        local = game.local_map
        cam_x, cam_y = _camera(game.player["x"], game.player["y"], local["width"], local["height"])

        def paint(pixels):
            paint_local_tiles(
                pixels, game, cam_x, cam_y, MAP_LEFT, MAP_TOP, MAP_WIDTH, MAP_HEIGHT
            )

        return compose_map_tiles(console, tileset, paint)


def run_slice(seed=42, settlement=None, world=None, settlements=None,
              max_frames=None, keys_for_test=None, text_for_test=None):
    """Open the slice window. Test arguments stop the loop early."""
    if os.environ.get("CHARTER_SLICE_SMOKE") == "1":
        return _run_slice_smoke(seed)
    viewer = SliceViewer(seed=seed, settlement=settlement, world=world, settlements=settlements)
    tileset = load_tileset()
    window_w, window_h = starting_window_size()
    audio.init_audio()
    # If the world viewer left the title theme playing, keep it. Otherwise
    # start it so name entry is not silent.
    if audio.current_track() != "title":
        audio.play_music("title")
    keys = tcod.event.KeySym
    flags = tcod.sdl.video.WindowFlags.RESIZABLE
    with tcod.context.new(width=window_w, height=window_h, tileset=tileset,
                          title="Charter & Cinders — Play a life",
                          sdl_window_flags=flags) as context:
        console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
        frames = 0
        running = True
        while running:
            viewer.draw(console)
            # Dialogue is a full scene. Otherwise tiles or text, from the T/K toggle.
            viewer.present(context, console, tileset)
            frames += 1
            if max_frames is not None and frames >= max_frames:
                break
            if keys_for_test is not None:
                if keys_for_test:
                    events = [tcod.event.KeyDown(
                        scancode=tcod.event.Scancode.UNKNOWN,
                        sym=keys_for_test.pop(0),
                        mod=tcod.event.Modifier(0),
                    )]
                else:
                    events = []
                    if max_frames is None:
                        break
            else:
                events = tcod.event.wait(0.05)
            viewer.maybe_finish_succession_music()
            viewer.tick_dialogue()
            for event in events:
                event = context.convert_event(event)
                if isinstance(event, tcod.event.Quit):
                    running = False
                    break
                if isinstance(event, tcod.event.TextInput):
                    viewer.handle_text(event.text)
                    continue
                if isinstance(event, tcod.event.MouseButtonDown) and viewer.dialogue_open():
                    viewer._click_dialogue(event)
                    continue
                if isinstance(event, tcod.event.MouseButtonDown) and viewer.bark:
                    viewer.bark = None
                    continue
                if not isinstance(event, tcod.event.KeyDown):
                    continue
                if viewer.dialogue_open():
                    running = viewer._key_dialogue(event.sym, keys, repeat=bool(getattr(event, "repeat", False))) and running
                    continue
                running = viewer.handle_key(event.sym, keys) and running
            if text_for_test:
                viewer.handle_text(text_for_test)
                text_for_test = None
    audio.play_music("title")
    return viewer


def _run_slice_smoke(seed=42):
    """Headless frozen-build check: tile frame, text frame, then a dialogue scene."""
    from charter_and_cinders.slice.dialogue_art import (
        find_dialogue_asset,
        load_backdrop,
        load_portrait,
    )
    from charter_and_cinders.tiles import tiles_ready

    if not tiles_ready():
        raise SystemExit("Slice smoke failed: the tile sheet did not load.")
    viewer = SliceViewer(seed=seed)
    viewer.house_name = viewer.house_name or "Smoke"
    viewer.start_new()
    viewer.use_tiles = True
    if not viewer.tiles_on():
        raise SystemExit("Slice smoke failed: tile mode did not start.")
    tileset = load_tileset()
    window_w, window_h = starting_window_size()
    flags = tcod.sdl.video.WindowFlags.RESIZABLE
    with tcod.context.new(width=window_w, height=window_h, tileset=tileset,
                          title="Charter & Cinders — slice smoke",
                          sdl_window_flags=flags):
        console = tcod.console.Console(WINDOW_COLUMNS, WINDOW_ROWS)
        viewer.draw(console)
        tile_frame = viewer.render_pixels(console, tileset)
        if tile_frame is None:
            raise SystemExit("Slice smoke failed: tile-mode frame was empty.")
        viewer.toggle_tiles()
        if viewer.tiles_on():
            raise SystemExit("Slice smoke failed: T did not switch to text.")
        viewer.draw(console)
        text_frame = viewer.render_pixels(console, tileset)
        if text_frame is None:
            raise SystemExit("Slice smoke failed: text-mode frame was empty.")
        if not viewer.game.open_settlement():
            raise SystemExit("Slice smoke failed: could not enter the settlement.")
        viewer.screen = "settlement"
        viewer._start_talk("reeve")
        if not viewer.dialogue_open():
            raise SystemExit("Slice smoke failed: N talk did not open a dialogue scene.")
        if find_dialogue_asset("portraits", "reeve") is None:
            raise SystemExit("Slice smoke failed: the reeve portrait is missing.")
        if find_dialogue_asset("backdrops", "town_square") is None:
            raise SystemExit("Slice smoke failed: the town square backdrop is missing.")
        load_portrait("reeve")
        load_backdrop("reeve")
        viewer.draw(console)
        dialogue_frame = viewer.render_pixels(console, tileset)
        if dialogue_frame is None:
            raise SystemExit("Slice smoke failed: dialogue frame was empty.")
    print("Slice smoke: tile frame, text frame and dialogue scene OK")
    return viewer


def _direction_for_key(key, keys):
    """Map movement keys. Vi keys are unused: H is Family and L is unused."""
    mapping = {
        keys.UP: "n", keys.DOWN: "s", keys.LEFT: "w", keys.RIGHT: "e",
        keys.W: "n", keys.S: "s", keys.A: "w", keys.D: "e",
        keys.KP_8: "n", keys.KP_2: "s", keys.KP_4: "w", keys.KP_6: "e",
    }
    return mapping.get(key)


def _camera(px, py, map_w, map_h):
    cam_x = px - MAP_WIDTH // 2
    cam_y = py - MAP_HEIGHT // 2
    cam_x = max(0, min(cam_x, max(0, map_w - MAP_WIDTH)))
    cam_y = max(0, min(cam_y, max(0, map_h - MAP_HEIGHT)))
    return cam_x, cam_y


def _settlement_from_save(settlements, data):
    info = data.get("settlement", {})
    for settlement in settlements:
        if settlement.id == info.get("id"):
            return settlement
    return settlement_at(settlements, info.get("x", -1), info.get("y", -1))


def family_tree_lines(people, house_name, selected_index):
    """Draw ancestors in a line, then siblings indented under their parent."""
    lines = []
    adults = [person for person in people if not person.get("child")]
    children = [person for person in people if person.get("child")]
    for i, person in enumerate(adults):
        index = people.index(person)
        mark = ">" if index == selected_index else " "
        if person.get("alive"):
            lines.append(f"{mark} {person['generation']}  @ {person['name']} {house_name}  [You]")
            lines.append(f"     Age {person['age']} | {person.get('trait') or 'None'} | Alive")
        else:
            lines.append(f"{mark} {person['generation']}  † {person['name']} {house_name}")
            lines.append(
                f"     Age {person.get('born_age', 16)}-{person['age']} | "
                f"{person.get('trait') or 'None'} | {person.get('cause', '')}"
            )
        lines.append(f"     Spouse: {person.get('spouse') or 'None'}")
        if i < len(adults) - 1:
            lines.append("     |")
            lines.append("     v")
    if children:
        lines.append("     |")
        for i, person in enumerate(children):
            index = people.index(person)
            mark = ">" if index == selected_index else " "
            branch = "└─" if i == len(children) - 1 else "├─"
            lines.append(f"     {branch} {mark} {person['name']} {house_name}  Child")
    return lines


def _family_scroll_start(lines, selected_index, window):
    """Keep the selected person's first line inside the visible window."""
    if len(lines) <= window:
        return 0
    # Adults take several lines; children are one line each. Start near the top
    # unless the selection would fall below the window.
    selected_line = 0
    seen = -1
    for i, line in enumerate(lines):
        if line.startswith(">"):
            seen += 1
            selected_line = i
            break
        if "├─ >" in line or "└─ >" in line:
            selected_line = i
            break
    start = 0
    if selected_line >= window:
        start = selected_line - window + 1
    return max(0, min(start, max(0, len(lines) - window)))


def family_tree_people(game):
    """Ancestors, the living player, then living children under that parent."""
    people = list(game.family)
    if game.player and game.player["alive"]:
        people.append({
            "name": game.player["name"],
            "generation": game.generation,
            "age": game.player["age"],
            "born_age": game.player["born_age"],
            "trait": game.player["trait"],
            "spouse": game.player["spouse"],
            "cause": None,
            "alive": True,
        })
    for child in game.children:
        if not child.get("alive", True):
            continue
        people.append({
            "name": child["name"],
            "generation": game.generation + 1,
            "age": 0,
            "born_age": 0,
            "trait": None,
            "spouse": None,
            "cause": None,
            "alive": True,
            "child": True,
        })
    return people


def _print_wrapped(console, x, y, text, width, bg=None):
    words = str(text).split()
    line = ""
    row = y
    for word in words:
        trial = word if not line else line + " " + word
        if len(trial) > width:
            if bg is None:
                console.print(x, row, line, fg=TEXT)
            else:
                console.print(x, row, line, fg=TEXT, bg=bg)
            row += 1
            line = word
        else:
            line = trial
    if line:
        if bg is None:
            console.print(x, row, line, fg=TEXT)
        else:
            console.print(x, row, line, fg=TEXT, bg=bg)


def inherited_item_text(items):
    """Name every inherited stack, with counts, for the succession panel."""
    items = items or {}
    inventory = items.get("inventory") or {}
    parts = []
    for kind, info in slice_config()["resources"].items():
        count = int(inventory.get(kind, 0))
        if count:
            parts.append(f"{count} {info['name'].lower()}")
    food = int(items.get("food", 0))
    if food:
        parts.append(f"{food} food")
    bandages = int(items.get("bandages", 0))
    if bandages == 1:
        parts.append("bandage")
    elif bandages > 1:
        parts.append(f"{bandages} bandages")
    if items.get("has_tool"):
        parts.append("tool")
    if items.get("has_weapon"):
        parts.append("weapon")
    return ", ".join(parts) if parts else "none"


def _wrap_panel(text):
    """Split a long panel line so the 36-cell column does not clip it."""
    words = str(text).split()
    lines = []
    current = ""
    for word in words:
        trial = word if not current else current + " " + word
        if len(trial) > PANEL_WIDTH:
            if current:
                lines.append(current)
            current = word
        else:
            current = trial
    if current:
        lines.append(current)
    return lines or ["none"]


def slice_story_surnames():
    return list(slice_story().get("surnames", []))


def game_meter(game):
    return game.hunger_meter()


def _bar(value, maximum, width=10):
    maximum = max(1, int(maximum))
    filled = max(0, min(width, int(round(width * float(value) / maximum))))
    return "[" + "#" * filled + "-" * (width - filled) + "]"


def _tier_glyph(tier):
    return {"hamlet": "∙", "village": "o", "town": "O", "city": "☼", "capital": "Ω"}.get(tier, "o")


# Imported by the world viewer when the player chooses Play a life.
__all__ = ["SliceViewer", "run_slice"]
