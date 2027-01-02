"""Slice rules: movement, gathering, combat, trade, ageing and heirs.

Nothing in this module draws a window. The tcod viewer and the headless
bot both call the same methods, so a test can play a whole house.
"""

import random

from charter_and_cinders.slice.data import slice_config, slice_story, trait_rules
from charter_and_cinders.slice.mapgen import generate_local_map, is_passable
from charter_and_cinders.world import TERRAIN_TYPES

# Four walking directions: arrows, WASD and the numpad all end up here.
DIRECTIONS = {
    "n": (0, -1),
    "s": (0, 1),
    "w": (-1, 0),
    "e": (1, 0),
}


def new_game(world, settlement, house_name, seed=None, rng=None):
    """Start a new house on this settlement's local map."""
    if seed is None:
        seed = world.seed
    if rng is None:
        rng = random.Random(seed)
    game = SliceGame(world, settlement, house_name, rng)
    game.house_seed = seed
    game.houses_started = 1
    game.start_first_life()
    return game


def next_house_seed(seed, houses_started):
    """Seed for the next house: previous seed plus how many houses have begun.

    `--slice --seed N` still uses N for the first house. Later houses must
    differ, so house 2 uses N+1, house 3 uses N+2, and so on.
    """
    return int(seed) + int(houses_started)


def valid_settlements(settlements):
    """Hamlets and villages, the only places a slice life may start."""
    tiers = set(slice_config()["playable_tiers"])
    return [s for s in settlements if s.tier in tiers]


def pick_settlement(settlements, chosen=None, rng=None, seed=None):
    """Use `chosen` when it is a hamlet or village, otherwise pick from the seed."""
    options = valid_settlements(settlements)
    if not options:
        raise ValueError("This world has no hamlet or village to play in.")
    if chosen is not None and chosen.tier in slice_config()["playable_tiers"]:
        return chosen
    if rng is None:
        rng = random.Random(seed) if seed is not None else random.Random()
    return rng.choice(options)


def half_up_percent(amount, percent):
    """Take a percentage and round halves up. 1 coin at 50% becomes 1."""
    return (int(amount) * int(percent) + 50) // 100


class SliceGame:
    """One house playing the first-slice loop."""

    def __init__(self, world, settlement, house_name, rng):
        self.world = world
        self.settlement = settlement
        self.house_name = house_name or settlement.name
        self.rng = rng
        self.cfg = slice_config()
        self.story = slice_story()
        self.local_map = generate_local_map(world, settlement, rng)
        self.generation = 1
        self.legacy = 0
        self.family = []
        self.stored_gear = []
        self.house_coin = 0
        self.player = None
        self.screen = "map"
        self.log = []
        self.hours = 0
        self.season = 0
        self.actions = 0
        self.line_ended = False
        self.obituary = None
        self.pending_heir = None
        self.seen_enemies = set()
        # After leaving home, stay on the tile with the menu closed until the
        # player walks off or presses Space / Enter.
        self.home_menu_armed = True
        self.gathered_count = 0
        self.kills = 0
        self.house_reputation = 0
        self.first_sales = []
        self.hints_shown = []
        self.starving_logged = False
        self.court_candidates = []
        self.children = []
        # Filled in by new_game / from_dict. Used when a line ends and a
        # fresh house needs a different seed from the one that just finished.
        self.house_seed = None
        self.houses_started = 1
        # Count of damaging hits since the viewer last played a hit sound.
        self.combat_hits = 0
        # Births since the viewer last played the birth sting.
        self.births_this_action = 0
        # Dialogue and house memory. Older saves omit these; from_dict fills defaults.
        self.parent_spouse = None
        self.met_npcs = []
        self.heir_greeting_done = False
        self.settlement_visited = False
        self.pending_birth = None
        self.rumour_day = None
        self.rumour_index = None
        self.heard_rumours = []
        self.dialogue_history = []
        self.seen_pages = []

    # -- lives --------------------------------------------------------------

    def start_first_life(self):
        """Create the founder, standing beside the settlement."""
        self.generation = 1
        self.legacy = 0
        self.family = []
        self.stored_gear = []
        self._begin_life(parent=None, inherited_trait=None, coin=self.cfg["player"]["start_coin"])

    def start_heir(self):
        """Continue as the child waiting on the succession screen."""
        if self.pending_heir is None:
            # A damaged save may omit pending_heir even though a child lives.
            child = self._eldest_living_child()
            if child is None:
                self.line_ended = True
                self.screen = "obituary"
                return
            self.pending_heir = self._rebuild_pending_heir(child)
        heir = self.pending_heir
        self.pending_heir = None
        # The greeter is the spouse of the character who just died.
        from charter_and_cinders.slice.dialogue import spouse_record_from_player

        self.parent_spouse = spouse_record_from_player(self.player)
        self.generation = heir["generation"]
        self.legacy += 1
        coin = heir["coin"]
        self._begin_life(
            parent=heir,
            inherited_trait=heir["trait"],
            coin=coin,
            name=heir["name"],
            gender=heir.get("gender"),
            reputation=heir.get("reputation", 0),
            items=heir.get("items"),
            taught_skill=heir.get("taught_skill"),
        )
        self.add_log(f"{heir['name']} takes up the house. Legacy {self.legacy}.")
        if heir.get("taught_skill"):
            self.add_log(f"Taught at their parent's side: +1 {heir['taught_skill']}.")

    def start_new_house(self, house_name=None):
        """After a line ends, found a fresh house with a new seed and map."""
        if house_name:
            self.house_name = house_name
        previous = self.house_seed if self.house_seed is not None else self.world.seed
        self.houses_started = int(self.houses_started or 1) + 1
        self.house_seed = next_house_seed(previous, 1)
        self.rng = random.Random(self.house_seed)
        self.line_ended = False
        self.obituary = None
        self.parent_spouse = None
        self.dialogue_history = []
        self.seen_pages = []
        self.heard_rumours = []
        self.rumour_day = None
        self.rumour_index = None
        self.local_map = generate_local_map(self.world, self.settlement, self.rng)
        self.start_first_life()

    def _begin_life(self, parent, inherited_trait, coin, name=None, gender=None,
                    reputation=None, items=None, taught_skill=None):
        cfg = self.cfg["player"]
        if gender is None:
            gender = "female" if self.rng.randrange(2) else "male"
        if name is None:
            name = self._pick_name(gender)
        trait = inherited_trait
        if trait is None:
            trait = self._random_trait()
        hp = self._max_hp(trait)
        gear = list(self.stored_gear)
        self.stored_gear = []
        weapon = cfg["start_weapon_damage"]
        tool = 0
        bandages = 0
        inventory = {key: 0 for key in self.cfg["resources"]}
        food = self.cfg["hunger"]["starting_food"]
        if items:
            inventory = {key: int(items.get("inventory", {}).get(key, 0)) for key in self.cfg["resources"]}
            food = int(items.get("food", 0))
            bandages = int(items.get("bandages", 0))
            if items.get("has_tool"):
                tool = self.cfg["economy"]["tool_gather_bonus"]
            if items.get("has_weapon"):
                weapon = self.cfg["economy"]["better_weapon_damage"]
        else:
            for item in gear:
                if item == "weapon":
                    weapon = self.cfg["economy"]["better_weapon_damage"]
                elif item == "tool":
                    tool = self.cfg["economy"]["tool_gather_bonus"]
                elif item == "bandage":
                    bandages += 1
        gathering = cfg["start_gathering"]
        fighting = cfg["start_fighting"]
        bonus = self.cfg["succession"]["taught_skill_bonus"]
        if taught_skill == "gathering":
            gathering += bonus
        elif taught_skill == "fighting":
            fighting += bonus
        self.player = {
            "name": name,
            "gender": gender,
            "age": self.cfg["succession"]["heir_start_age"] if parent is not None else cfg["start_age"],
            "born_age": self.cfg["succession"]["heir_start_age"] if parent is not None else cfg["start_age"],
            "hp": hp,
            "max_hp": hp,
            "hunger": cfg["start_hunger"],
            "coin": int(coin),
            "gathering": gathering,
            "fighting": fighting,
            "gathering_xp": 0,
            "fighting_xp": 0,
            "reputation": cfg["start_reputation"] if reputation is None else int(reputation),
            "trait": trait,
            "x": self.local_map["home_x"],
            "y": self.local_map["home_y"],
            "inventory": inventory,
            "food": food,
            "weapon_damage": weapon,
            "tool_bonus": tool,
            "bandages": bandages,
            "has_tool": tool > 0,
            "has_weapon": weapon >= self.cfg["economy"]["better_weapon_damage"],
            "married": False,
            "spouse": None,
            "spouse_gender": None,
            "spouse_trait": None,
            "child_due_season": None,
            "has_child": False,
            "child_name": None,
            "child_gender": None,
            "deeds": [],
            "sold": {key: 0 for key in self.cfg["resources"]},
            "alive": True,
            "cause": None,
            "parent": None if parent is None else parent.get("parent_name"),
        }
        self.hours = 0
        self.season = 0
        self.actions = 0
        self.screen = "map"
        self.home_menu_armed = False
        self.gathered_count = 0
        self.kills = 0
        self.starving_logged = False
        self.court_candidates = []
        self.children = []
        self.obituary = None
        self.line_ended = False
        self.seen_enemies = set()
        # First meetings belong to this life. House history and rumours stay.
        self.met_npcs = []
        self.heir_greeting_done = False
        self.settlement_visited = False
        self.pending_birth = None
        if parent is None:
            self.add_log(f"{name} of House {self.house_name} begins a life at {self.settlement.name}.")
        if trait:
            self.add_log(f"Trait: {trait}.")

    def _pick_name(self, gender):
        names = self.story["first_names"][gender]
        return self.rng.choice(names)

    def _living_sibling_names(self):
        """Names already used by living children of this parent."""
        names = set()
        for child in self.children:
            if child.get("alive", True) and child.get("name"):
                names.add(child["name"])
        return names

    def _pick_child_name(self, gender):
        """Pick a newborn name that no living sibling already has.

        Re-roll from the name list when the first pick is taken. If every
        name on the list is in use, add a suffix such as 'the Younger'.
        """
        used = self._living_sibling_names()
        names = self.story["first_names"][gender]
        for _ in range(len(names) * 2):
            name = self._pick_name(gender)
            if name not in used:
                return name
        return self._suffixed_child_name(gender, used)

    def _suffixed_child_name(self, gender, used):
        """When the name list is exhausted, keep the child unique with a suffix."""
        names = self.story["first_names"][gender]
        suffixes = ["the Younger"]
        for number in range(3, 12):
            suffixes.append(f"the Younger {number}")
        for suffix in suffixes:
            for base in names:
                candidate = f"{base} {suffix}"
                if candidate not in used:
                    return candidate
        # Extremely unlikely: keep counting so two living siblings never match.
        base = names[0]
        number = 12
        while True:
            candidate = f"{base} the Younger {number}"
            if candidate not in used:
                return candidate
            number += 1

    def _random_trait(self):
        names = [trait["name"] for trait in self.story["traits"]]
        return self.rng.choice(names)

    def _max_hp(self, trait):
        hp = self.cfg["player"]["start_hp"]
        percent = trait_rules(trait).get("max_hp_percent", 0) if trait else 0
        hp = hp + (hp * percent) // 100
        return max(1, hp)

    # -- queries ------------------------------------------------------------

    def add_log(self, text):
        self.log.append(str(text))
        self.log = self.log[-80:]

    def at_home(self):
        p = self.player
        return p["x"] == self.local_map["home_x"] and p["y"] == self.local_map["home_y"]

    def enemy_at(self, x, y):
        for enemy in self.local_map["enemies"]:
            if enemy["hp"] > 0 and enemy["x"] == x and enemy["y"] == y:
                return enemy
        return None

    def carried_weight(self):
        weights = self.cfg["economy"]["weights"]
        total = 0
        for kind, count in self.player["inventory"].items():
            total += weights[kind] * count
        total += self.player["food"] * self.cfg["hunger"]["food_weight"]
        total += self.player["bandages"] * self.cfg["economy"]["bandage_weight"]
        if self.player["has_tool"]:
            total += self.cfg["economy"]["tool_weight"]
        if self.player["has_weapon"]:
            total += self.cfg["economy"]["weapon_weight"]
        return total

    def weight_limit(self):
        limit = self.cfg["player"]["weight_limit"]
        percent = trait_rules(self.player["trait"]).get("carry_percent", 0)
        return limit + (limit * percent) // 100

    def sell_price(self, kind):
        price = self.cfg["economy"]["sell_prices"][kind]
        percent = trait_rules(self.player["trait"]).get("sell_percent", 0)
        price = price + (price * percent) // 100
        return max(1, price)

    def buy_price(self, base):
        price = base
        percent = trait_rules(self.player["trait"]).get("buy_percent", 0)
        price = price + (price * percent) // 100
        return max(1, price)

    def marriage_reputation_needed(self):
        needed = self.cfg["marriage"]["reputation_needed"]
        percent = trait_rules(self.player["trait"]).get("marriage_reputation_percent", 0)
        needed = needed + (needed * percent) // 100
        return max(0, needed)

    def hunger_drain_per_hour(self):
        drain = self.cfg["hunger"]["drain_per_hour"]
        percent = trait_rules(self.player["trait"]).get("hunger_drain_percent", 0)
        # Hardy uses a negative percent, so -25 means drain 25% slower.
        drain = drain + drain * percent / 100
        return drain

    def sight_radius(self):
        radius = self.cfg["player"]["sight_radius"]
        radius += trait_rules(self.player["trait"]).get("sight_bonus", 0)
        return radius

    def old_age_start(self):
        start = self.cfg["ageing"]["old_age_start"]
        if self.player["trait"] == "Long-lived":
            start += trait_rules("Long-lived").get("old_age_start_bonus", 0)
        return start

    def fight_damage(self):
        damage = self.player["weapon_damage"] + self.player["fighting"]
        damage += (self.player["fighting"] - self.cfg["player"]["start_fighting"]) * (
            self.cfg["skills"]["fight_bonus_per_level"] - 1
        )
        trait = self.player["trait"]
        if trait:
            damage += trait_rules(trait).get("fight_damage", 0)
        return damage

    def flee_chance(self):
        chance = self.cfg["player"]["flee_chance_percent"]
        if self.player["trait"] == "Reckless":
            chance += trait_rules("Reckless").get("flee_chance_delta", 0)
        return max(5, min(95, chance))

    def day(self):
        return self.hours // self.cfg["time"]["hours_per_day"]

    # -- time ---------------------------------------------------------------

    def pass_hours(self, hours):
        """Advance the clock, drain hunger, age by season, then check death."""
        if hours <= 0 or not self.player["alive"]:
            return
        self.hours += hours
        drain = self.hunger_drain_per_hour() * hours
        self.player["hunger"] = max(0, self.player["hunger"] - drain)
        if self.player["hunger"] <= self.cfg["hunger"]["starve_at"]:
            if not self.starving_logged:
                self.starving_logged = True
                self.add_log("! Starving. Eat food, or you will lose HP each turn.")
            # Hunger at 0 costs HP each turn, not an instant death.
            self.player["hp"] -= self.cfg["hunger"]["starve_damage_per_turn"]
            if self.player["hp"] <= 0:
                self._die("starvation")
                return
        else:
            self.starving_logged = False
        self._maybe_advance_season()

    def _maybe_advance_season(self):
        hours_per_season = self.cfg["time"]["hours_per_day"] * self.cfg["time"]["days_per_season"]
        new_season = self.hours // hours_per_season
        while self.season < new_season and self.player["alive"]:
            self.season += 1
            self.player["age"] += self.cfg["time"]["age_per_season"]
            self._maybe_birth()
            self._maybe_old_age()

    def _maybe_birth(self):
        """After marriage, each season may bring another child."""
        if not self.player["married"]:
            return
        chance = self.cfg["marriage"]["child_chance_per_season"]
        if self.rng.random() >= chance:
            return
        # The child may be either sex; pick freely so names stay varied.
        gender = "female" if self.rng.randrange(2) else "male"
        child = self._pick_child_name(gender)
        self.children.append({"name": child, "gender": gender, "alive": True})
        eldest = self._eldest_living_child()
        self.player["has_child"] = eldest is not None
        if eldest is not None:
            self.player["child_name"] = eldest["name"]
            self.player["child_gender"] = eldest.get("gender")
        self._note_deed(f"the birth of {child}")
        self.add_log(f"A child is born: {child}.")
        self.births_this_action += 1
        # Queue the spouse's line for the next safe moment in the village.
        self.pending_birth = {"name": child, "gender": gender}

    def _maybe_old_age(self):
        age = self.player["age"]
        start = self.old_age_start()
        if age < start:
            return
        ageing = self.cfg["ageing"]
        chance = ageing["old_age_base_chance_percent"]
        chance += (age - start) * ageing["old_age_chance_per_year_percent"]
        chance = min(ageing["old_age_max_chance_percent"], chance)
        if self.rng.randrange(100) < chance:
            self._die("old_age")

    def _note_deed(self, text):
        if text not in self.player["deeds"]:
            self.player["deeds"].append(text)

    # -- actions ------------------------------------------------------------

    def step(self, direction):
        """Walk or bump-attack. `direction` is n, s, e or w."""
        if not self._can_act():
            return
        if direction not in DIRECTIONS:
            return
        dx, dy = DIRECTIONS[direction]
        nx = self.player["x"] + dx
        ny = self.player["y"] + dy
        enemy = self.enemy_at(nx, ny)
        if enemy is not None:
            self.attack(enemy)
            return
        if not is_passable(self.local_map, nx, ny):
            self.add_log("You cannot walk there.")
            return
        self.player["x"] = nx
        self.player["y"] = ny
        if not self.at_home():
            self.home_menu_armed = True
        self.actions += 1
        self.pass_hours(self.cfg["time"]["move_hours"])
        if not self.player["alive"]:
            return
        self._after_player_act()
        if self.at_home() and self.home_menu_armed:
            self.screen = "settlement"
            self.home_menu_armed = False
            self.add_log(f"You enter {self.settlement.name}.")

    def gather(self):
        """Take resources from the tile underfoot."""
        if not self._can_act():
            return False
        x, y = self.player["x"], self.player["y"]
        node = self.local_map["resources"][y][x]
        if node is None or node["charges"] <= 0:
            self.add_log("There is nothing to gather here.")
            return False
        kind = node["kind"]
        gained = self.cfg["gathering"]["base_yield"]
        gained += self.player["tool_bonus"]
        gained += max(0, self.player["gathering"] - self.cfg["player"]["start_gathering"])
        percent = trait_rules(self.player["trait"]).get("gather_percent", 0)
        gained = gained + (gained * percent) // 100
        weight = self.cfg["economy"]["weights"][kind]
        while gained > 0 and self.carried_weight() + weight > self.weight_limit():
            gained -= 1
        if gained <= 0:
            self.add_log("You cannot carry any more.")
            return False
        self.player["inventory"][kind] += gained
        self.gathered_count += gained
        node["charges"] -= 1
        if node["charges"] <= 0:
            self.local_map["resources"][y][x] = None
        self._gain_gathering_xp()
        name = self.cfg["resources"][kind]["name"]
        self.add_log(f"You gather {gained} {name}.")
        self.actions += 1
        self.pass_hours(self.cfg["time"]["gather_hours"])
        if self.player["alive"]:
            self._after_player_act()
        return True

    def attack(self, enemy):
        """Bump combat: the player strikes, then the enemy answers if it lives."""
        stats = self.cfg["enemies"][enemy["kind"]]
        damage = self._roll_damage(self.fight_damage())
        enemy["hp"] -= damage
        self.combat_hits += 1
        self._gain_fighting_xp()
        self.add_log(f"You hit the {stats['name']} for {damage}.")
        self.actions += 1
        self.pass_hours(self.cfg["time"]["attack_hours"])
        if enemy["hp"] <= 0:
            self._defeat_enemy(enemy)
            if self.player["alive"]:
                self._after_player_act()
            return
        if self.player["alive"]:
            self._enemy_strikes(enemy)
        if self.player["alive"]:
            self._after_player_act()

    def flee(self):
        """Break away from adjacent enemies. F is the flee key.

        Success moves the player one tile away if a free tile exists.
        Failure lets an adjacent enemy strike. Reckless lowers the chance.
        """
        if not self._can_act():
            return False
        if self._adjacent_enemy() is None:
            self.add_log("No enemy is close enough to flee.")
            return False
        self.actions += 1
        self.pass_hours(self.cfg["time"]["flee_hours"])
        if not self.player["alive"]:
            return False
        if self.rng.randrange(100) < self.flee_chance():
            self._step_away_from_enemies()
            self.add_log("You break away.")
            # A successful flee breaks contact, so enemies do not strike this turn.
            if self.player["alive"]:
                self._notice_enemies()
            return True
        enemy = self._adjacent_enemy()
        self.add_log("You fail to flee.")
        if enemy is not None and self.player["alive"]:
            self._enemy_strikes(enemy)
        if self.player["alive"]:
            self._after_player_act()
        return False

    def wait(self):
        if not self._can_act():
            return
        self.actions += 1
        self.pass_hours(self.cfg["time"]["wait_hours"])
        if self.player["alive"]:
            self._after_player_act()

    def eat(self):
        """Eat one food from the pack."""
        if not self._can_act():
            return False
        if self.player["food"] <= 0:
            self.add_log("You have no food.")
            return False
        self.player["food"] -= 1
        restore = self.cfg["hunger"]["food_restore"]
        cap = self.cfg["player"]["max_hunger"]
        self.player["hunger"] = min(cap, self.player["hunger"] + restore)
        self.starving_logged = False
        self.add_log("You eat a meal.")
        self.actions += 1
        self.pass_hours(self.cfg["time"]["eat_hours"])
        if self.player["alive"]:
            self._after_player_act()
        return True

    def use_bandage(self):
        if not self._can_act():
            return False
        if self.player["bandages"] <= 0:
            self.add_log("You have no bandage.")
            return False
        self.player["bandages"] -= 1
        heal = self.cfg["economy"]["bandage_heal"]
        self.player["hp"] = min(self.player["max_hp"], self.player["hp"] + heal)
        self.add_log("You bind your wounds.")
        self.actions += 1
        self.pass_hours(self.cfg["time"]["wait_hours"])
        if self.player["alive"]:
            self._after_player_act()
        return True

    def open_settlement(self):
        if self.at_home() and self.player["alive"]:
            self.screen = "settlement"
            self.home_menu_armed = False
            return True
        self.add_log("You must stand in the settlement.")
        return False

    def leave_settlement(self):
        if self.screen == "settlement":
            self.screen = "map"
            self.home_menu_armed = False

    def sell_all(self):
        """Sell every gathered resource in the pack."""
        if self.screen != "settlement" or not self.player["alive"]:
            return 0
        earned = 0
        sold_any = False
        for kind in self.cfg["resources"]:
            count = self.player["inventory"][kind]
            if count <= 0:
                continue
            earned += count * self.sell_price(kind)
            self.player["sold"][kind] += count
            self.player["inventory"][kind] = 0
            sold_any = True
            if kind not in self.first_sales:
                self.first_sales.append(kind)
                self.player["reputation"] += self.cfg["economy"]["reputation_first_sale_bonus"]
            if self.player["sold"][kind] >= self.cfg["economy"]["sell_deed_count"]:
                name = self.cfg["resources"][kind]["name"].lower()
                self._note_deed(f"selling {self.cfg['economy']['sell_deed_count']} {name}")
        if not sold_any:
            self.add_log("You have nothing to sell.")
            return 0
        self.player["coin"] += earned
        self.player["reputation"] += self.cfg["economy"]["reputation_per_sale"]
        self.add_log(f"You sell goods for {earned} coin.")
        self.actions += 1
        self.pass_hours(self.cfg["time"]["trade_hours"])
        return earned

    def buy(self, item):
        """Buy food, a better tool, a weapon or a bandage."""
        if self.screen != "settlement" or not self.player["alive"]:
            return False
        economy = self.cfg["economy"]
        prices = {
            "food": economy["food_price"],
            "tool": economy["tool_price"],
            "weapon": economy["weapon_price"],
            "bandage": economy["bandage_price"],
        }
        if item not in prices:
            return False
        if item == "tool" and self.player["has_tool"]:
            self.add_log("You already have a better tool.")
            return False
        if item == "weapon" and self.player["has_weapon"]:
            self.add_log("You already have that weapon.")
            return False
        price = self.buy_price(prices[item])
        if self.player["coin"] < price:
            self.add_log("You cannot afford that.")
            return False
        extra = {
            "food": self.cfg["hunger"]["food_weight"],
            "tool": economy["tool_weight"],
            "weapon": economy["weapon_weight"],
            "bandage": economy["bandage_weight"],
        }[item]
        if self.carried_weight() + extra > self.weight_limit():
            self.add_log("You cannot carry that.")
            return False
        self.player["coin"] -= price
        if item == "food":
            self.player["food"] += 1
        elif item == "tool":
            self.player["has_tool"] = True
            self.player["tool_bonus"] = economy["tool_gather_bonus"]
        elif item == "weapon":
            self.player["has_weapon"] = True
            self.player["weapon_damage"] = economy["better_weapon_damage"]
        elif item == "bandage":
            self.player["bandages"] += 1
        self.add_log(f"You buy {item} for {price} coin.")
        self.actions += 1
        self.pass_hours(self.cfg["time"]["trade_hours"])
        return True

    def rest(self):
        """Sleep at home. Eat one ration first if the pack has one.

        Rest is never blocked. If hunger is still 0 afterwards, the night
        does not heal and the day's starvation damage still applies.
        """
        if self.screen != "settlement" or not self.player["alive"]:
            return False
        if self.player["food"] > 0:
            self.player["food"] -= 1
            restore = self.cfg["hunger"]["food_restore"]
            cap = self.cfg["player"]["max_hunger"]
            self.player["hunger"] = min(cap, self.player["hunger"] + restore)
            self.starving_logged = False
            self.add_log("You eat a ration, then rest.")
        if self.player["hunger"] <= self.cfg["hunger"]["starve_at"]:
            self.add_log("You are too hungry to recover.")
        else:
            self.player["hp"] = self.player["max_hp"]
            self.add_log("You rest until the next day.")
        self.actions += 1
        self.pass_hours(self.cfg["time"]["rest_hours"])
        return True

    def court_candidates_ready(self):
        """Build the village court list once, so the chooser stays stable."""
        if self.court_candidates:
            return self.court_candidates
        gender = "female" if self.player["gender"] == "male" else "male"
        count = self.cfg["marriage"]["candidate_count"]
        used = set()
        candidates = []
        for _ in range(count * 4):
            if len(candidates) >= count:
                break
            name = self._pick_name(gender)
            if name in used:
                continue
            used.add(name)
            candidates.append({
                "name": name,
                "gender": gender,
                "trait": self._random_trait(),
                "age": self.cfg["player"]["start_age"] + self.rng.randrange(6),
            })
        self.court_candidates = candidates
        return candidates

    def marry(self, candidate_index=0):
        """Court and marry one candidate, if coin and reputation are high enough."""
        if self.screen != "settlement" or not self.player["alive"]:
            return False
        if self.player["married"]:
            self.add_log("You are already married.")
            return False
        cost = self.cfg["marriage"]["coin_cost"]
        if self.player["coin"] < cost:
            self.add_log("Marriage needs more coin.")
            return False
        if self.player["reputation"] < self.marriage_reputation_needed():
            self.add_log("The village does not know you well enough yet.")
            return False
        candidates = self.court_candidates_ready()
        if not candidates:
            return False
        index = max(0, min(int(candidate_index), len(candidates) - 1))
        chosen = candidates[index]
        spouse = chosen["name"]
        self.player["coin"] -= cost
        self.player["married"] = True
        self.player["spouse"] = spouse
        self.player["spouse_gender"] = chosen.get("gender")
        self.player["spouse_trait"] = chosen["trait"]
        self._note_deed(f"marrying {spouse}")
        met = list(self.met_npcs or [])
        if "spouse" not in met:
            met.append("spouse")
        self.met_npcs = met
        self.add_log(f"You marry {spouse}.")
        self.actions += 1
        self.pass_hours(self.cfg["time"]["marry_hours"])
        return True

    def show_family(self):
        self.screen = "family"

    def close_family(self):
        if self.screen == "family":
            self.screen = "map" if self.player and self.player["alive"] else "obituary"

    # -- combat helpers -----------------------------------------------------

    def _roll_damage(self, base):
        roll = self.cfg["combat"]["damage_roll"]
        damage = base + self.rng.randint(-roll, roll)
        return max(self.cfg["combat"]["minimum_damage"], damage)

    def _enemy_strikes(self, enemy):
        stats = self.cfg["enemies"][enemy["kind"]]
        damage = self._roll_damage(stats["damage"])
        self.player["hp"] -= damage
        self.combat_hits += 1
        self.add_log(f"The {stats['name']} hits you for {damage}.")
        if self.player["hp"] <= 0:
            self._die(enemy["kind"])

    def _defeat_enemy(self, enemy):
        stats = self.cfg["enemies"][enemy["kind"]]
        enemy["hp"] = 0
        self.kills += 1
        drop = stats["coin_drop"]
        if drop:
            self.player["coin"] += drop
            self.add_log(f"The {stats['name']} falls, leaving {drop} coin.")
        else:
            self.add_log(f"The {stats['name']} falls.")
        if enemy["kind"] == "blighted_boar":
            self._note_deed("slaying a blighted boar")
            self.player["reputation"] += self.cfg["economy"]["reputation_boar_kill"]
            self.add_log("The village is safer. Reputation rises.")
        elif enemy["kind"] == "wolf":
            self._note_deed("slaying a wolf")
        elif enemy["kind"] == "bandit":
            self._note_deed("driving off a bandit")
            self.player["reputation"] += self.cfg["economy"]["reputation_bandit_kill"]
            self.add_log("The village is safer. Reputation rises.")

    def _adjacent_enemy(self):
        px, py = self.player["x"], self.player["y"]
        for enemy in self.local_map["enemies"]:
            if enemy["hp"] <= 0:
                continue
            if max(abs(enemy["x"] - px), abs(enemy["y"] - py)) == 1:
                return enemy
        return None

    def _moving_away(self, dx, dy):
        enemy = self._adjacent_enemy()
        if enemy is None:
            return False
        now = max(abs(enemy["x"] - self.player["x"]), abs(enemy["y"] - self.player["y"]))
        later = max(abs(enemy["x"] - (self.player["x"] + dx)), abs(enemy["y"] - (self.player["y"] + dy)))
        return later > now

    def _step_away_from_enemies(self):
        """Move one tile away from the nearest adjacent enemy, if possible."""
        enemy = self._adjacent_enemy()
        if enemy is None:
            return
        best = None
        best_dist = -1
        for dx, dy in DIRECTIONS.values():
            nx = self.player["x"] + dx
            ny = self.player["y"] + dy
            if not is_passable(self.local_map, nx, ny):
                continue
            if self.enemy_at(nx, ny) is not None:
                continue
            dist = max(abs(enemy["x"] - nx), abs(enemy["y"] - ny))
            if dist > best_dist:
                best_dist = dist
                best = (nx, ny)
        if best is not None:
            self.player["x"], self.player["y"] = best
            if not self.at_home():
                self.home_menu_armed = True

    def _after_player_act(self):
        self._move_enemies()
        self._notice_enemies()

    def _move_enemies(self):
        """Each living enemy wanders, or walks toward the player if close."""
        px, py = self.player["x"], self.player["y"]
        occupied = {(e["x"], e["y"]) for e in self.local_map["enemies"] if e["hp"] > 0}
        for enemy in self.local_map["enemies"]:
            if enemy["hp"] <= 0:
                continue
            stats = self.cfg["enemies"][enemy["kind"]]
            steps = stats["speed"]
            for _ in range(steps):
                dist = max(abs(enemy["x"] - px), abs(enemy["y"] - py))
                # Strike only if already beside the player. Closing in uses the step.
                if dist <= 1:
                    if not self.at_home():
                        self._enemy_strikes(enemy)
                        if not self.player["alive"]:
                            return
                    break
                occupied.discard((enemy["x"], enemy["y"]))
                nx, ny = enemy["x"], enemy["y"]
                if dist <= stats["aggro"]:
                    nx, ny = _step_toward(enemy["x"], enemy["y"], px, py)
                else:
                    dx, dy = self.rng.choice(list(DIRECTIONS.values()) + [(0, 0)])
                    nx, ny = enemy["x"] + dx, enemy["y"] + dy
                if (nx, ny) == (px, py):
                    occupied.add((enemy["x"], enemy["y"]))
                    break
                if is_passable(self.local_map, nx, ny) and (nx, ny) not in occupied:
                    home_dist = max(abs(nx - self.local_map["home_x"]), abs(ny - self.local_map["home_y"]))
                    safe = self.cfg["mapgen"]["settlement_clear_radius"]
                    if home_dist > safe:
                        enemy["x"], enemy["y"] = nx, ny
                occupied.add((enemy["x"], enemy["y"]))

    def _notice_enemies(self):
        radius = self.sight_radius()
        px, py = self.player["x"], self.player["y"]
        for enemy in self.local_map["enemies"]:
            if enemy["hp"] <= 0 or enemy["id"] in self.seen_enemies:
                continue
            if max(abs(enemy["x"] - px), abs(enemy["y"] - py)) <= radius:
                self.seen_enemies.add(enemy["id"])
                name = self.cfg["enemies"][enemy["kind"]]["name"]
                self.add_log(f"You spot a {name}.")

    def _gain_gathering_xp(self):
        self.player["gathering_xp"] += self.cfg["skills"]["gathering_xp_per_action"]
        self._maybe_level("gathering")

    def _gain_fighting_xp(self):
        self.player["fighting_xp"] += self.cfg["skills"]["fighting_xp_per_hit"]
        self._maybe_level("fighting")

    def _maybe_level(self, skill):
        xp_key = skill + "_xp"
        need = self.cfg["skills"]["xp_per_level"]
        cap = self.cfg["skills"]["max_level"]
        while self.player[xp_key] >= need and self.player[skill] < cap:
            self.player[xp_key] -= need
            self.player[skill] += 1
            self.add_log(f"{skill.capitalize()} rises to {self.player[skill]}.")

    def _can_act(self):
        return self.player is not None and self.player["alive"] and self.screen in (
            "map",
            "inventory",
            "settlement",
        )

    # -- death and succession ----------------------------------------------

    def _die(self, cause):
        if not self.player["alive"]:
            return
        self.player["alive"] = False
        self.player["hp"] = 0
        self.player["cause"] = cause
        self.house_coin = self.player["coin"]
        self.house_reputation = self.player["reputation"]
        # Keep the surviving spouse so the heir can find them on the first visit.
        if self.player.get("married") and self.player.get("spouse"):
            gender = self.player.get("spouse_gender")
            if gender not in ("male", "female"):
                gender = "female" if self.player.get("gender") == "male" else "male"
            self.parent_spouse = {
                "name": self.player["spouse"],
                "gender": gender,
                "alive": True,
            }
        else:
            self.parent_spouse = None
        items = self._carried_items()
        self._store_gear_from_player()
        heir_child = self._eldest_living_child()
        heir_ready = heir_child is not None
        deed = self._best_deed(cause)
        cause_text = self.story["causes"].get(cause, cause)
        heir_name = heir_child["name"] if heir_ready else ""
        templates = self.story["obituaries"]
        if heir_ready:
            template = templates[self.rng.randrange(len(templates) - 1)]
        else:
            template = templates[-1]
        text = template.format(
            name=self.player["name"],
            house=self.house_name,
            born_age=self.player["born_age"],
            age=self.player["age"],
            cause=cause_text,
            deed=self._obituary_deed(deed, template),
            coin=self.player["coin"],
            heir=heir_name or "nobody",
            generation=self.generation,
            legacy=self.legacy,
        )
        self.family.append({
            "name": self.player["name"],
            "generation": self.generation,
            "born_age": self.player["born_age"],
            "age": self.player["age"],
            "trait": self.player["trait"],
            "spouse": self.player["spouse"],
            "cause": cause_text,
            "deed": deed,
            "coin": self.player["coin"],
        })
        self.obituary = {
            "name": self.player["name"],
            "years": self.player["age"] - self.player["born_age"],
            "age": self.player["age"],
            "deeds": list(self.player["deeds"]),
            "deed": deed,
            "coin": self.player["coin"],
            "text": text,
            "cause": cause_text,
            "legacy": self.legacy,
            "generation": self.generation,
            "has_heir": heir_ready,
        }
        if heir_ready:
            inherit = half_up_percent(self.player["coin"], self.cfg["succession"]["inherit_coin_percent"])
            inherit_rep = half_up_percent(self.player["reputation"], self.cfg["succession"]["inherit_reputation_percent"])
            trait = self._inherit_trait()
            taught = self._highest_skill()
            self.pending_heir = {
                "name": heir_child["name"],
                "generation": self.generation + 1,
                "coin": inherit,
                "reputation": inherit_rep,
                "trait": trait,
                "parent_name": self.player["name"],
                "gender": heir_child.get("gender"),
                "items": items,
                "taught_skill": taught,
                "parent_gathering": self.player["gathering"],
                "parent_fighting": self.player["fighting"],
            }
            self.obituary["heir_coin"] = inherit
            self.obituary["heir_reputation"] = inherit_rep
            self.obituary["heir_items"] = items
            self.obituary["taught_skill"] = taught
            self.line_ended = False
        else:
            self.pending_heir = None
            self.line_ended = True
            self.obituary["text"] = text
        self.screen = "obituary"
        self.add_log(f"{self.player['name']} has died.")

    def _carried_items(self):
        """Everything the heir inherits: carried goods, food and gear."""
        return {
            "inventory": dict(self.player["inventory"]),
            "food": self.player["food"],
            "bandages": self.player["bandages"],
            "has_tool": self.player["has_tool"],
            "has_weapon": self.player["has_weapon"],
        }

    def _rebuild_pending_heir(self, child):
        """Fill a missing heir record from the eldest living child."""
        inherit = half_up_percent(self.house_coin or self.player.get("coin", 0),
                                  self.cfg["succession"]["inherit_coin_percent"])
        inherit_rep = half_up_percent(self.house_reputation or self.player.get("reputation", 0),
                                      self.cfg["succession"]["inherit_reputation_percent"])
        items = {
            "inventory": dict(self.player.get("inventory") or {}),
            "food": self.player.get("food", 0),
            "bandages": self.player.get("bandages", 0),
            "has_tool": self.player.get("has_tool", False),
            "has_weapon": self.player.get("has_weapon", False),
        }
        return {
            "name": child["name"],
            "generation": self.generation + 1,
            "coin": inherit,
            "reputation": inherit_rep,
            "trait": self.player.get("trait") or self._random_trait(),
            "parent_name": self.player.get("name"),
            "gender": child.get("gender"),
            "items": items,
            "taught_skill": self._highest_skill(),
            "parent_gathering": self.player.get("gathering", 1),
            "parent_fighting": self.player.get("fighting", 1),
        }

    def _eldest_living_child(self):
        for child in self.children:
            if child.get("alive", True):
                return child
        if self.player.get("has_child") and self.player.get("child_name"):
            return {
                "name": self.player["child_name"],
                "gender": self.player.get("child_gender"),
                "alive": True,
            }
        return None

    def _highest_skill(self):
        if self.player["fighting"] > self.player["gathering"]:
            return "fighting"
        return "gathering"

    def hunger_meter(self):
        """Map the internal 0-48 hunger scale onto a 20-segment meter."""
        segments = self.cfg["player"]["hunger_meter_segments"]
        maximum = max(1, self.cfg["player"]["max_hunger"])
        filled = int(round(segments * float(self.player["hunger"]) / maximum))
        return max(0, min(segments, filled))

    def is_starving(self):
        return self.player is not None and self.player["hunger"] <= self.cfg["hunger"]["starve_at"]

    def show_hint(self, key, text):
        """Show one first-life hint, once, without blocking play."""
        if self.generation != 1 or key in self.hints_shown:
            return
        self.hints_shown.append(key)
        self.add_log(text)

    def maybe_show_hints(self):
        """Show at most one first-life hint, at the moment it becomes useful."""
        if self.generation != 1 or self.player is None:
            return
        if "move" not in self.hints_shown:
            self.show_hint("move", "Hint: Move with arrows or WASD.")
            return
        if "gather" not in self.hints_shown and self._resource_in_sight():
            self.show_hint("gather", "Hint: Press G on a resource to gather.")
            return
        home_dist = max(
            abs(self.player["x"] - self.local_map["home_x"]),
            abs(self.player["y"] - self.local_map["home_y"]),
        )
        low_food = self.player["hunger"] < self.cfg["hunger"]["food_restore"]
        if "home" not in self.hints_shown and (low_food or home_dist <= 4):
            self.show_hint("home", "Hint: Go home to sell goods and buy food.")
            return
        if "hurt" not in self.hints_shown and self.player["hp"] <= self.player["max_hp"] // 2:
            self.show_hint("hurt", "Hint: Press F to flee. H opens Family.")

    def _resource_in_sight(self):
        radius = self.sight_radius()
        px, py = self.player["x"], self.player["y"]
        for y, row in enumerate(self.local_map["resources"]):
            for x, node in enumerate(row):
                if node is None:
                    continue
                if max(abs(x - px), abs(y - py)) <= radius:
                    return True
        return False

    def _store_gear_from_player(self):
        gear = []
        if self.player["has_tool"]:
            gear.append("tool")
        if self.player["has_weapon"]:
            gear.append("weapon")
        for _ in range(self.player["bandages"]):
            gear.append("bandage")
        self.stored_gear = gear

    def _obituary_deed(self, deed, template):
        """Keep the heir as the one remembering, and name who actually married.

        The stored deed is 'marrying Torquil'. In the memory line that would
        read as if the heir married Torquil, so rewrite it to
        'Sorcha married Torquil'.
        """
        if "remembers" in template and deed.startswith("marrying "):
            spouse = deed[len("marrying "):]
            return f"{self.player['name']} married {spouse}"
        return deed

    def _best_deed(self, cause=None):
        if self.player["deeds"]:
            # Prefer a named deed over the fallback list.
            for deed in self.player["deeds"]:
                if "blighted" in deed or "marrying" in deed or "selling" in deed:
                    return deed
            return self.player["deeds"][-1]
        # Fallback deeds must not sound like a different cause of death.
        blocked = {
            "wolf": ("wolf",),
            "bandit": ("bandit",),
            "blighted_boar": ("boar", "blight"),
            "starvation": ("wolf", "bandit", "boar"),
            "old_age": (),
        }.get(cause, ())
        safe = [
            deed for deed in self.story["deeds_fallback"]
            if not any(word in deed for word in blocked)
        ]
        return self.rng.choice(safe or self.story["deeds_fallback"])

    def _inherit_trait(self):
        """Pick one parent trait, or a fresh trait 20% of the time."""
        fresh = self.cfg["succession"]["fresh_trait_percent"]
        if self.rng.randrange(100) < fresh:
            return self._random_trait()
        parents = []
        if self.player["trait"]:
            parents.append(self.player["trait"])
        if self.player.get("spouse_trait"):
            parents.append(self.player["spouse_trait"])
        if not parents:
            return self._random_trait()
        return self.rng.choice(parents)

    # -- save ---------------------------------------------------------------

    def to_dict(self):
        """Turn the game into JSON-friendly data."""
        rng_state = self.rng.getstate()
        return {
            "house_name": self.house_name,
            "settlement": {
                "id": self.settlement.id,
                "name": self.settlement.name,
                "x": self.settlement.x,
                "y": self.settlement.y,
                "tier": self.settlement.tier,
            },
            "world_seed": self.world.seed,
            "rng_state": _rng_to_json(rng_state),
            "local_map": self.local_map,
            "generation": self.generation,
            "legacy": self.legacy,
            "family": self.family,
            "stored_gear": self.stored_gear,
            "house_coin": self.house_coin,
            "player": self.player,
            "screen": self.screen,
            "log": self.log,
            "hours": self.hours,
            "season": self.season,
            "actions": self.actions,
            "line_ended": self.line_ended,
            "obituary": self.obituary,
            "pending_heir": self.pending_heir,
            "seen_enemies": list(self.seen_enemies),
            "home_menu_armed": self.home_menu_armed,
            "gathered_count": self.gathered_count,
            "kills": self.kills,
            "house_reputation": self.house_reputation,
            "first_sales": self.first_sales,
            "hints_shown": self.hints_shown,
            "starving_logged": self.starving_logged,
            "court_candidates": self.court_candidates,
            "children": self.children,
            "house_seed": self.house_seed,
            "houses_started": self.houses_started,
            "parent_spouse": self.parent_spouse,
            "met_npcs": list(self.met_npcs or []),
            "heir_greeting_done": bool(self.heir_greeting_done),
            "settlement_visited": bool(self.settlement_visited),
            "pending_birth": self.pending_birth,
            "rumour_day": self.rumour_day,
            "rumour_index": self.rumour_index,
            "heard_rumours": list(self.heard_rumours or []),
            "dialogue_history": list(self.dialogue_history or []),
            "seen_pages": list(self.seen_pages or []),
        }

    @classmethod
    def from_dict(cls, data, world, settlement):
        """Rebuild a game from saved JSON."""
        rng = random.Random()
        rng.setstate(_rng_from_json(data["rng_state"]))
        game = cls.__new__(cls)
        game.world = world
        game.settlement = settlement
        game.house_name = data["house_name"]
        game.rng = rng
        game.cfg = slice_config()
        game.story = slice_story()
        game.local_map = data["local_map"]
        game.generation = data["generation"]
        game.legacy = data["legacy"]
        game.family = data["family"]
        game.stored_gear = data["stored_gear"]
        game.house_coin = data["house_coin"]
        game.player = data["player"]
        game.screen = data["screen"]
        game.log = data["log"]
        game.hours = data["hours"]
        game.season = data["season"]
        game.actions = data["actions"]
        game.line_ended = data["line_ended"]
        game.obituary = data["obituary"]
        game.pending_heir = data["pending_heir"]
        game.seen_enemies = set(data.get("seen_enemies", []))
        game.home_menu_armed = data.get("home_menu_armed", True)
        game.gathered_count = data.get("gathered_count", 0)
        game.kills = data.get("kills", 0)
        game.house_reputation = data.get("house_reputation", 0)
        game.first_sales = data.get("first_sales", [])
        game.hints_shown = data.get("hints_shown", [])
        game.starving_logged = data.get("starving_logged", False)
        game.court_candidates = data.get("court_candidates", [])
        game.children = data.get("children", [])
        game.house_seed = data.get("house_seed", world.seed)
        game.houses_started = data.get("houses_started", 1)
        game.combat_hits = 0
        game.births_this_action = 0
        game.parent_spouse = data.get("parent_spouse")
        game.met_npcs = list(data.get("met_npcs") or [])
        game.heir_greeting_done = bool(data.get("heir_greeting_done", False))
        game.settlement_visited = bool(data.get("settlement_visited", False))
        game.pending_birth = data.get("pending_birth")
        game.rumour_day = data.get("rumour_day")
        game.rumour_index = data.get("rumour_index")
        game.heard_rumours = list(data.get("heard_rumours") or [])
        game.dialogue_history = list(data.get("dialogue_history") or [])
        game.seen_pages = list(data.get("seen_pages") or [])
        if game.player is not None and "spouse_gender" not in game.player:
            game.player["spouse_gender"] = None
        from charter_and_cinders.slice.dialogue import restore_legacy_dialogue

        restore_legacy_dialogue(game)
        return game


def simulate_fight(enemy_kind, seed, trait=None):
    """Fight one enemy to the death with a fresh character. True if the player wins."""
    cfg = slice_config()
    rng = random.Random(seed)
    hp = cfg["player"]["start_hp"]
    if trait:
        hp = hp + (hp * trait_rules(trait).get("max_hp_percent", 0)) // 100
        hp = max(1, hp)
    fighting = cfg["player"]["start_fighting"]
    weapon = cfg["player"]["start_weapon_damage"]
    damage_base = weapon + fighting
    if trait:
        damage_base += trait_rules(trait).get("fight_damage", 0)
    enemy = cfg["enemies"][enemy_kind]
    enemy_hp = enemy["hp"]
    roll = cfg["combat"]["damage_roll"]
    minimum = cfg["combat"]["minimum_damage"]
    while hp > 0 and enemy_hp > 0:
        enemy_hp -= max(minimum, damage_base + rng.randint(-roll, roll))
        if enemy_hp <= 0:
            return True
        hp -= max(minimum, enemy["damage"] + rng.randint(-roll, roll))
    return hp > 0


def _step_toward(x, y, tx, ty):
    """One 4-direction step toward the target."""
    if tx != x and (ty == y or abs(tx - x) >= abs(ty - y)):
        return x + (1 if tx > x else -1), y
    if ty != y:
        return x, y + (1 if ty > y else -1)
    return x, y


def _rng_to_json(state):
    version, internal, gauss = state
    return [version, list(internal), gauss]


def _rng_from_json(data):
    version, internal, gauss = data
    return (version, tuple(internal), gauss)


def terrain_colour(terrain_id):
    """Foreground colour for a local terrain tile, from terrain.json."""
    for terrain in TERRAIN_TYPES:
        if terrain["id"] == terrain_id:
            return tuple(terrain["colour"])
    return (180, 180, 180)


def terrain_glyph(terrain_id):
    for terrain in TERRAIN_TYPES:
        if terrain["id"] == terrain_id:
            return terrain["symbol"]
    return "?"
