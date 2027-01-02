"""A simple headless player used to check that a house can last.

The bot gathers, sells, eats, rests and marries when it can. It is not
meant to play well, only to show that the loop can reach several
generations without crashing.
"""

from collections import deque

from charter_and_cinders.slice.data import slice_config
from charter_and_cinders.slice.mapgen import is_passable


def play_house(game, generations=None, max_actions=None):
    """Play until the line ends or `generations` lives have finished.

    Returns a report dict with one entry per life.
    """
    cfg = slice_config()
    targets = cfg["balance_targets"]
    generations = generations or targets["bot_max_generations"]
    max_actions = max_actions or targets["bot_max_actions_per_life"]
    lives = []
    while len(lives) < generations and not game.line_ended:
        lives.append(_play_one_life(game, max_actions))
        if game.line_ended:
            break
        if game.pending_heir is not None:
            game.start_heir()
        else:
            break
    heirs = sum(1 for life in lives if life["had_heir"])
    return {
        "lives": lives,
        "generations": game.generation if not game.line_ended else len(game.family),
        "family_size": len(game.family),
        "legacy": game.legacy,
        "line_ended": game.line_ended,
        "heirs": heirs,
        "heir_percent": (100 * heirs // max(1, len(lives))),
    }


def _play_one_life(game, max_actions):
    start_actions = game.actions
    steps = 0
    while game.player["alive"] and steps < max_actions:
        steps += 1
        _bot_act(game)
    seconds = game.actions * slice_config()["seconds_per_action"]
    return {
        "name": game.player["name"],
        "generation": game.generation,
        "turns": game.actions,
        "minutes": round(seconds / 60, 2),
        "age": game.player["age"],
        "cause": game.player["cause"] if not game.player["alive"] else "still alive",
        "married": game.player["married"],
        "had_heir": bool(game.player["married"] and game.player["has_child"]),
        "coin": game.player["coin"],
        "actions_this_life": game.actions,
        "start_actions": start_actions,
    }


def _bot_act(game):
    player = game.player
    cfg = slice_config()
    hungry = player["hunger"] < cfg["hunger"]["food_restore"] + 12
    hurt = player["hp"] <= (player["max_hp"] * 4) // 5

    if game.screen == "settlement":
        _bot_in_settlement(game, hungry, hurt)
        return
    if game.screen == "family":
        game.close_family()
        return
    if game.screen != "map":
        return

    if game.at_home():
        game.open_settlement()
        return

    if hungry and player["food"] > 0:
        game.eat()
        return
    if hurt and player["bandages"] > 0:
        game.use_bandage()
        return

    food_price = game.buy_price(slice_config()["economy"]["food_price"])
    can_shop = player["coin"] >= food_price or _has_goods(game)
    # Turn back while there is still time to walk home and eat.
    need_home = (
        _food_hours_left(game) <= _hours_to_home(game) + 10
        or hurt
        or _pack_full(game)
        or _ready_to_marry(game)
        or (player["food"] == 0 and can_shop)
        or (not player["married"] and player["reputation"] < game.marriage_reputation_needed() and _has_goods(game) and _pack_full(game))
    )

    enemy = _nearest_enemy(game)
    if enemy is not None:
        dist = max(abs(enemy["x"] - player["x"]), abs(enemy["y"] - player["y"]))
        if dist <= 1:
            # Flee rather than gambling a life on a close fight.
            game.flee()
            return
        # A nearby boar must not trap a hungry bot outside the village.
        going_home = need_home or player["food"] == 0 or player["hunger"] < 16
        if not going_home:
            # Step aside only when hurt and an enemy is close, so gathering can continue.
            if dist <= 2 and player["hp"] <= player["max_hp"] // 2:
                _step_away(game, enemy)
                return
            if enemy["kind"] == "blighted_boar" and dist <= 3:
                _step_away(game, enemy)
                return

    if need_home:
        _step_toward_tile(game, game.local_map["home_x"], game.local_map["home_y"], hurry=True)
        return

    node = _nearest_reachable_resource(game)
    if node is not None:
        tx, ty = node
        if player["x"] == tx and player["y"] == ty:
            if _pack_full(game) or not game.gather():
                # A full pack, or nothing left here: go home rather than stall.
                _step_toward_tile(game, game.local_map["home_x"], game.local_map["home_y"], hurry=True)
        else:
            _step_toward_tile(game, tx, ty)
        return

    # Nothing left to gather: go home and rest.
    _step_toward_tile(game, game.local_map["home_x"], game.local_map["home_y"])


def _bot_in_settlement(game, hungry, hurt):
    player = game.player
    if _has_goods(game):
        game.sell_all()
        return
    if player["hunger"] < slice_config()["hunger"]["food_restore"] and player["food"] > 0:
        game.eat()
        return
    while player["food"] < 6 and game.buy("food"):
        return
    if player["food"] <= 0 or player["hunger"] < slice_config()["hunger"]["food_restore"]:
        if game.buy("food"):
            return
    # Rest eats a ration first. Do not rest to heal while starving with no food.
    day_drain = slice_config()["time"]["hours_per_day"] * slice_config()["hunger"]["drain_per_hour"]
    if hurt and player["food"] > 0 and player["hunger"] + slice_config()["hunger"]["food_restore"] > day_drain:
        game.rest()
        return
    food_reserve = game.buy_price(slice_config()["economy"]["food_price"]) * 4
    if player["food"] < 2 and player["coin"] >= game.buy_price(slice_config()["economy"]["food_price"]):
        if game.buy("food"):
            return
    if not player["has_weapon"] and player["coin"] >= game.buy_price(slice_config()["economy"]["weapon_price"]) + food_reserve:
        if game.buy("weapon"):
            return
    if not player["has_tool"] and player["coin"] >= game.buy_price(slice_config()["economy"]["tool_price"]) + 8:
        if game.buy("tool"):
            return
    if _ready_to_marry(game):
        game.court_candidates_ready()
        if game.marry(0):
            return
    if player["married"] and not player["has_child"]:
        if player["food"] <= 0:
            if game.buy("food"):
                return
            game.leave_settlement()
            _step_off_home(game)
            return
        if player["hunger"] < slice_config()["hunger"]["food_restore"]:
            game.eat()
            return
        if player["hunger"] < slice_config()["time"]["hours_per_day"] * slice_config()["hunger"]["drain_per_hour"]:
            game.leave_settlement()
            return
        if player["coin"] < game.buy_price(slice_config()["economy"]["food_price"]) and player["food"] < 2:
            game.leave_settlement()
            _step_off_home(game)
            return
        game.rest()
        return
    if player["food"] < 6 and game.buy("food"):
        return
    # A fed parent can rest: the day passes, and rest eats one ration.
    just_rested = bool(game.log) and "rest" in game.log[-1]
    if (
        player["has_child"]
        and player["age"] >= 36
        and player["food"] >= 2
        and player["hunger"] >= 32
        and player["hp"] == player["max_hp"]
        and not just_rested
    ):
        game.rest()
        return
    game.leave_settlement()
    # Step off the home tile so the next gather trip can start.
    _step_off_home(game)


def _ready_to_marry(game):
    player = game.player
    if player["married"]:
        return False
    cost = slice_config()["marriage"]["coin_cost"]
    food_reserve = game.buy_price(slice_config()["economy"]["food_price"]) * 4
    return player["coin"] >= cost + food_reserve and player["reputation"] >= game.marriage_reputation_needed()


def _has_goods(game):
    return any(count > 0 for count in game.player["inventory"].values())


def _pack_full(game):
    """True when the pack cannot take another typical load."""
    weights = slice_config()["economy"]["weights"]
    room = game.weight_limit() - game.carried_weight()
    return room < min(weights[kind] for kind in slice_config()["resources"]) or room < 3


def _hours_to_home(game):
    return max(
        abs(game.player["x"] - game.local_map["home_x"]),
        abs(game.player["y"] - game.local_map["home_y"]),
    )


def _food_hours_left(game):
    """Hunger left, plus meals in the pack, counted in hours."""
    restore = slice_config()["hunger"]["food_restore"]
    return game.player["hunger"] + game.player["food"] * restore


def _nearest_resource(game):
    return _nearest_reachable_resource(game, safe_only=False)


def _nearest_reachable_resource(game, safe_only=True):
    """Nearest resource the bot can reach and still walk home afterwards."""
    best = None
    best_dist = 10**9
    px, py = game.player["x"], game.player["y"]
    home_x = game.local_map["home_x"]
    home_y = game.local_map["home_y"]
    budget = _food_hours_left(game) - 10
    for y, row in enumerate(game.local_map["resources"]):
        for x, node in enumerate(row):
            if node is None:
                continue
            dist = abs(x - px) + abs(y - py)
            trip = dist + max(abs(x - home_x), abs(y - home_y))
            if safe_only and trip > budget:
                continue
            if dist < best_dist:
                best_dist = dist
                best = (x, y)
    return best


def _enemy_near(game, x, y):
    """True when a living enemy stands on or beside this tile."""
    for enemy in game.local_map["enemies"]:
        if enemy["hp"] <= 0:
            continue
        if max(abs(enemy["x"] - x), abs(enemy["y"] - y)) <= 1:
            return True
    return False


def _nearest_enemy(game):
    best = None
    best_dist = 10**9
    px, py = game.player["x"], game.player["y"]
    for enemy in game.local_map["enemies"]:
        if enemy["hp"] <= 0:
            continue
        dist = max(abs(enemy["x"] - px), abs(enemy["y"] - py))
        if dist < best_dist:
            best_dist = dist
            best = enemy
    if best is not None and best_dist <= 8:
        return best
    return None


def _step_off_home(game):
    """Walk one tile away from home after leaving the menu."""
    home = (game.local_map["home_x"], game.local_map["home_y"])
    for direction, (dx, dy) in (("s", (0, 1)), ("e", (1, 0)), ("w", (-1, 0)), ("n", (0, -1))):
        nx, ny = game.player["x"] + dx, game.player["y"] + dy
        if (nx, ny) != home and is_passable(game.local_map, nx, ny) and game.enemy_at(nx, ny) is None:
            game.step(direction)
            return
    game.wait()


def _step_toward_tile(game, tx, ty, hurry=False):
    avoid_home = (tx, ty) != (game.local_map["home_x"], game.local_map["home_y"])
    path = _bfs(game, tx, ty, avoid_home=avoid_home)
    if not path and hurry:
        # A blocked safe route must not leave the bot waiting until it starves.
        path = _bfs(game, tx, ty, avoid_home=avoid_home, avoid_enemies=False)
    if not path:
        game.wait()
        return
    nx, ny = path[0]
    home = (game.local_map["home_x"], game.local_map["home_y"])
    if avoid_home and (nx, ny) == home:
        game.wait()
        return
    dx = nx - game.player["x"]
    dy = ny - game.player["y"]
    game.step(_dir_name(dx, dy))


def _step_away(game, enemy):
    px, py = game.player["x"], game.player["y"]
    best = None
    best_dist = -1
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        nx, ny = px + dx, py + dy
        if not is_passable(game.local_map, nx, ny):
            continue
        if (nx, ny) == (game.local_map["home_x"], game.local_map["home_y"]):
            continue
        if game.enemy_at(nx, ny) is not None:
            continue
        dist = max(abs(enemy["x"] - nx), abs(enemy["y"] - ny))
        if dist > best_dist:
            best_dist = dist
            best = (dx, dy)
    if best is None:
        game.wait()
        return
    game.step(_dir_name(*best))


def _bfs(game, tx, ty, avoid_home=False, avoid_enemies=True):
    """Shortest walk from the player to (tx, ty)."""
    start = (game.player["x"], game.player["y"])
    goal = (tx, ty)
    home = (game.local_map["home_x"], game.local_map["home_y"])
    if start == goal:
        return []
    queue = deque([start])
    came = {start: None}
    while queue:
        x, y = queue.popleft()
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            nx, ny = x + dx, y + dy
            if (nx, ny) in came:
                continue
            if avoid_home and (nx, ny) == home and (nx, ny) != goal:
                continue
            if not is_passable(game.local_map, nx, ny):
                continue
            if avoid_enemies and (nx, ny) != goal and _enemy_near(game, nx, ny):
                continue
            came[(nx, ny)] = (x, y)
            if (nx, ny) == goal:
                path = [(nx, ny)]
                while came[path[-1]] != start:
                    path.append(came[path[-1]])
                path.reverse()
                return path
            queue.append((nx, ny))
    return []


def _dir_name(dx, dy):
    names = {
        (0, -1): "n",
        (0, 1): "s",
        (-1, 0): "w",
        (1, 0): "e",
    }
    if (dx, dy) in names:
        return names[(dx, dy)]
    if dx:
        return "e" if dx > 0 else "w"
    return "s" if dy > 0 else "n"
