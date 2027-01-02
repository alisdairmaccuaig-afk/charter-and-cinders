"""Slice rules: movement, gathering, combat, trade, ageing and heirs.

Nothing in this module draws a window. The tcod viewer and the headless
bot both call the same methods, so a test can play a whole house.
"""

import random

from charter_and_cinders.slice.data import slice_config, slice_story, trait_rules
from charter_and_cinders.slice.mapgen import generate_local_map, is_passable
from charter_and_cinders.world import TERRAIN_TYPES

# Eight walking directions: arrows, numpad and vi keys all end up here.
DIRECTIONS = {
    "n": (0, -1),
    "s": (0, 1),
    "w": (-1, 0),
    "e": (1, 0),
    "nw": (-1, -1),
    "ne": (1, -1),
    "sw": (-1, 1),
    "se": (1, 1),
}


def new_game(world, settlement, house_name, seed=None, rng=None):
    """Start a new house on this settlement's local map."""
    if rng is None:
        rng = random.Random(seed if seed is not None else world.seed)
    game = SliceGame(world, settlement, house_name, rng)
    game.start_first_life()
    return game


def valid_settlements(settlements):
    """Hamlets and villages, the only places a slice life may start."""
    tiers = set(slice_config()["playable_tiers"])
    return [s for s in settlements if s.tier in tiers]


def pick_settlement(settlements, chosen=None, rng=None):
    """Use `chosen` when it is a hamlet or village, otherwise pick at random."""
    options = valid_settlements(settlements)
    if not options:
        raise ValueError("This world has no hamlet or village to play in.")
    if chosen is not None and chosen.tier in slice_config()["playable_tiers"]:
        return chosen
    rng = rng or random.Random()
    return rng.choice(options)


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
            self.line_ended = True
            self.screen = "obituary"
            return
        heir = self.pending_heir
        self.pending_heir = None
        self.generation = heir["generation"]
        self.legacy += 1
        coin = heir["coin"]
        self._begin_life(
            parent=heir,
            inherited_trait=heir["trait"],
            coin=coin,
            name=heir["name"],
            gender=heir.get("gender"),
        )
        self.add_log(f"{heir['name']} takes up the house. Legacy {self.legacy}.")

    def start_new_house(self, house_name=None):
        """After a line ends, found a fresh house on the same map."""
        if house_name:
            self.house_name = house_name
        self.line_ended = False
        self.obituary = None
        self.local_map = generate_local_map(self.world, self.settlement, self.rng)
        self.start_first_life()

    def _begin_life(self, parent, inherited_trait, coin, name=None, gender=None):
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
        for item in gear:
            if item == "weapon":
                weapon = self.cfg["economy"]["better_weapon_damage"]
            elif item == "tool":
                tool = self.cfg["economy"]["tool_gather_bonus"]
            elif item == "bandage":
                bandages += 1
        self.player = {
            "name": name,
            "gender": gender,
            "age": cfg["start_age"],
            "born_age": cfg["start_age"],
            "hp": hp,
            "max_hp": hp,
            "hunger": cfg["start_hunger"],
            "coin": int(coin),
            "gathering": cfg["start_gathering"],
            "fighting": cfg["start_fighting"],
            "gathering_xp": 0,
            "fighting_xp": 0,
            "reputation": cfg["start_reputation"],
            "trait": trait,
            "x": self.local_map["home_x"],
            "y": self.local_map["home_y"],
            "inventory": {key: 0 for key in self.cfg["resources"]},
            "food": self.cfg["hunger"]["starting_food"],
            "weapon_damage": weapon,
            "tool_bonus": tool,
            "bandages": bandages,
            "has_tool": tool > 0,
            "has_weapon": weapon >= self.cfg["economy"]["better_weapon_damage"],
            "married": False,
            "spouse": None,
            "spouse_trait": None,
            "child_due_season": None,
            "has_child": False,
            "child_name": None,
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
        self.obituary = None
        self.line_ended = False
        self.seen_enemies = set()
        self.add_log(f"{name} of House {self.house_name} begins a life at {self.settlement.name}.")
        if trait:
            self.add_log(f"Trait: {trait}.")

    def _pick_name(self, gender):
        names = self.story["first_names"][gender]
        return self.rng.choice(names)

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
            self.player["hp"] -= self.cfg["hunger"]["starve_damage_per_hour"] * hours
            if self.player["hp"] <= 0:
                self._die("starvation")
                return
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
        due = self.player["child_due_season"]
        if due is None or self.player["has_child"] or self.season < due:
            return
        # The child may be either sex; pick freely so names stay varied.
        gender = "female" if self.rng.randrange(2) else "male"
        child = self._pick_name(gender)
        self.player["has_child"] = True
        self.player["child_name"] = child
        self.player["child_gender"] = gender
        self._note_deed(f"the birth of {child}")
        self.add_log(f"A child is born: {child}.")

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
        """Walk, bump-attack, or try to flee. `direction` is n/s/e/w or a diagonal."""
        if not self._can_act():
            return
        dx, dy = DIRECTIONS[direction]
        nx = self.player["x"] + dx
        ny = self.player["y"] + dy
        enemy = self.enemy_at(nx, ny)
        if enemy is not None:
            self.attack(enemy)
            return
        if self._adjacent_enemy() and self._moving_away(dx, dy):
            if not self._try_flee():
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
        """Sleep at home: restore HP and pass a day."""
        if self.screen != "settlement" or not self.player["alive"]:
            return False
        self.player["hp"] = self.player["max_hp"]
        self.player["reputation"] += self.cfg["economy"]["reputation_per_rest"]
        self.add_log("You rest until the next day.")
        self.actions += 1
        self.pass_hours(self.cfg["time"]["rest_hours"])
        return True

    def marry(self):
        """Court and marry, if coin and reputation are high enough."""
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
        gender = "female" if self.player["gender"] == "male" else "male"
        spouse = self._pick_name(gender)
        self.player["coin"] -= cost
        self.player["married"] = True
        self.player["spouse"] = spouse
        self.player["spouse_trait"] = self._random_trait()
        delay = self.cfg["marriage"]["child_delay_seasons"]
        self.player["child_due_season"] = self.season + delay
        self._note_deed(f"marrying {spouse}")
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
        elif enemy["kind"] == "wolf":
            self._note_deed("slaying a wolf")
        elif enemy["kind"] == "bandit":
            self._note_deed("driving off a bandit")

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

    def _try_flee(self):
        if self.rng.randrange(100) < self.flee_chance():
            self.add_log("You break away.")
            return True
        enemy = self._adjacent_enemy()
        self.add_log("You fail to flee.")
        self.actions += 1
        self.pass_hours(self.cfg["time"]["flee_hours"])
        if enemy is not None and self.player["alive"]:
            self._enemy_strikes(enemy)
        if self.player["alive"]:
            self._after_player_act()
        return False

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
        self._store_gear_from_player()
        heir_ready = self.player["married"] and self.player["has_child"]
        deed = self._best_deed()
        cause_text = self.story["causes"].get(cause, cause)
        heir_name = self.player["child_name"] if heir_ready else ""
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
            deed=deed,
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
            inherit = (self.player["coin"] * self.cfg["succession"]["inherit_coin_percent"]) // 100
            trait = self._inherit_trait()
            self.pending_heir = {
                "name": self.player["child_name"],
                "generation": self.generation + 1,
                "coin": inherit,
                "trait": trait,
                "parent_name": self.player["name"],
                "gender": self.player.get("child_gender"),
            }
            self.line_ended = False
        else:
            self.pending_heir = None
            self.line_ended = True
            self.obituary["text"] = text
        self.screen = "obituary"
        self.add_log(f"{self.player['name']} has died.")

    def _store_gear_from_player(self):
        gear = []
        if self.player["has_tool"]:
            gear.append("tool")
        if self.player["has_weapon"]:
            gear.append("weapon")
        for _ in range(self.player["bandages"]):
            gear.append("bandage")
        self.stored_gear = gear

    def _best_deed(self):
        if self.player["deeds"]:
            # Prefer a named deed over the fallback list.
            for deed in self.player["deeds"]:
                if "blighted" in deed or "marrying" in deed or "selling" in deed:
                    return deed
            return self.player["deeds"][-1]
        return self.rng.choice(self.story["deeds_fallback"])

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
    dx = 0 if tx == x else (1 if tx > x else -1)
    dy = 0 if ty == y else (1 if ty > y else -1)
    return x + dx, y + dy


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
