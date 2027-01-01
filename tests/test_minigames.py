"""Headless checks for the minigame rules and a dummy-driver draw pass.

Run with:  SDL_VIDEODRIVER=dummy pytest tests/test_minigames.py
"""

import os
import subprocess
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("SDL_RENDER_DRIVER", "software")

from charter_and_cinders.minigames.caravan_logic import (
    KIND_BANDIT,
    KIND_CRATE,
    Actor,
    CaravanGame,
    rects_overlap,
    speed_at,
    wagon_box,
)
from charter_and_cinders.minigames.dice_logic import (
    DiceGame,
    can_keep,
    innkeeper_choice,
    is_farkle,
    score_dice,
    score_kept,
)
from charter_and_cinders.minigames.forge_logic import (
    QUALITY_CRUDE,
    QUALITY_FINE,
    QUALITY_MASTERWORK,
    heat_step,
    overall_quality,
    quality_from_score,
    round_rules,
    score_heat,
    score_quench,
    score_strike,
    score_strikes,
)

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_forge_quality_bands():
    assert quality_from_score(20) == QUALITY_CRUDE
    assert quality_from_score(50) == QUALITY_FINE
    assert quality_from_score(80) == QUALITY_MASTERWORK
    quality, average = overall_quality([90, 80, 85])
    assert quality == QUALITY_MASTERWORK
    assert average == 85


def test_forge_heat_strike_and_quench_scores():
    assert score_heat(2.4, 2.4, False) == 100
    assert score_heat(1.2, 2.4, False) == 50
    assert score_heat(2.4, 2.4, True) == 65
    assert score_strike(0.0, 0.16) == 100
    assert score_strike(0.16, 0.16) == 0
    assert score_strike(0.20, 0.16) == 0
    assert score_strikes([0.0, 0.16], 0.16) == 50
    band = (0.34, 0.50)
    assert score_quench(0.42, band) >= 90
    assert score_quench(0.10, band) < 50
    rules = round_rules(0)
    hotter = round_rules(2)
    assert hotter["strike_window"] < rules["strike_window"]
    temp, over = heat_step(0.2, True, 0.5, rules)
    assert temp > 0.2
    assert over is False
    temp, over = heat_step(0.95, True, 1.0, rules)
    assert temp == 1.0
    assert over is True


def test_caravan_collision_crates_and_speed():
    assert rects_overlap((0, 0, 10, 10), (5, 5, 10, 10))
    assert not rects_overlap((0, 0, 10, 10), (10, 0, 10, 10))
    assert speed_at(0) < speed_at(20)
    game = CaravanGame(seed=1)
    game.actors = []
    wagon = wagon_box(game.wagon_x)
    prize = Actor(KIND_CRATE, 1, y=wagon[1])
    prize.x = wagon[0]
    game.actors = [prize]
    game.update(0.0)
    assert game.crates == 1
    assert game.coins >= 12

    game = CaravanGame(seed=2)
    hazard = Actor(KIND_BANDIT, 1, y=wagon_box(game.wagon_x)[1])
    hazard.x = wagon_box(game.wagon_x)[0]
    game.actors = [hazard]
    lives = game.lives
    game.update(0.0)
    assert game.lives == lives - 1
    game.invulnerable = 0
    game.lives = 1
    hazard = Actor(KIND_BANDIT, 1, y=wagon_box(game.wagon_x)[1])
    hazard.x = wagon_box(game.wagon_x)[0]
    game.actors = [hazard]
    game.update(0.0)
    assert game.alive is False


def test_dice_scoring_farkle_and_innkeeper():
    points, used = score_dice([1, 2, 3, 4, 6])
    assert points == 100
    assert used[0] is True
    points, _used = score_dice([5, 5, 2, 3, 4])
    assert points == 100
    points, _used = score_dice([2, 2, 2, 3, 4])
    assert points == 200
    points, _used = score_dice([1, 1, 1, 1, 1])
    assert points == 3000
    assert is_farkle([2, 3, 4, 6, 6])
    assert not is_farkle([2, 3, 4, 5, 6])
    assert can_keep([1, 2, 3, 4, 6], [0])
    assert not can_keep([1, 2, 3, 4, 6], [1])
    assert score_kept([1, 5, 2, 3, 4], [0, 1]) == 150
    assert innkeeper_choice(300, 2, 100, 100) == "bank"
    assert innkeeper_choice(100, 3, 0, 400) == "roll"
    assert innkeeper_choice(50, 3, 960, 100) == "bank"

    game = DiceGame(seed=7)
    game.start_turn()
    game.dice = [1, 2, 3, 4, 6]
    game.phase = "rolled"
    game.toggle_keep(0)
    assert game.chosen_indices() == [0]
    game.bank()
    assert game.player_total == 100
    assert game.phase == "over" or game.turn == "player"


def test_minigames_draw_headless():
    """Each screen can open, draw a frame and shut down with a dummy driver."""
    import pygame

    from charter_and_cinders.minigames.caravan import CaravanScreen
    from charter_and_cinders.minigames.common import prepare_pygame
    from charter_and_cinders.minigames.forge import ForgeGame
    from charter_and_cinders.minigames.launcher import GAMES
    from charter_and_cinders.minigames.tavern_dice import TavernDiceScreen

    prepare_pygame()
    screen = pygame.display.set_mode((420, 760))
    forge = ForgeGame()
    forge.draw(screen)
    forge.start_match()
    forge.update(0.05)
    forge.draw(screen)
    caravan = CaravanScreen()
    caravan.draw(screen)
    caravan.start_run()
    caravan.update(0.05, screen.get_size())
    caravan.draw(screen)
    dice = TavernDiceScreen()
    dice.draw(screen)
    dice.start_match()
    dice.game.roll()
    dice.draw(screen)
    pygame.display.flip()
    assert len(GAMES) == 3
    pygame.quit()


def test_pointer_press_is_consumed_once():
    """A tap must not fire twice when mouse-up arrives in the same frame."""
    import pygame

    from charter_and_cinders.minigames.common import Pointer, prepare_pygame

    prepare_pygame()
    pygame.display.set_mode((320, 240))
    pointer = Pointer()
    pointer.begin_frame()
    down = pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"button": 1, "pos": (40, 50)})
    up = pygame.event.Event(pygame.MOUSEBUTTONUP, {"button": 1, "pos": (40, 50)})
    pointer.handle(down, (320, 240))
    pointer.handle(up, (320, 240))
    assert pointer.consume_press() is True
    assert pointer.consume_press() is False
    pygame.quit()


def test_minigames_do_not_import_numpy_or_tcod():
    """The minigames must stay playable before the world tools have loaded."""
    code = (
        "import sys\n"
        "import charter_and_cinders.minigames.launcher as launcher\n"
        "assert 'numpy' not in sys.modules\n"
        "assert 'tcod' not in sys.modules\n"
        "assert launcher.GAMES\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_minigames_cli_help():
    result = subprocess.run(
        [sys.executable, os.path.join(HERE, "main.py"), "--help"],
        cwd=HERE, capture_output=True, text=True,
    )
    assert result.returncode == 0
    assert "--minigames" in result.stdout
