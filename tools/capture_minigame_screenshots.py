"""Save still pictures of the minigames for the README and the pull request.

Uses the dummy SDL driver, so it works without a real window.
"""

import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("SDL_RENDER_DRIVER", "software")

import pygame

from charter_and_cinders.minigames.caravan import CaravanScreen
from charter_and_cinders.minigames.caravan_logic import (
    KIND_BANDIT,
    KIND_CRATE,
    KIND_POTHOLE,
    KIND_WOLF,
    Actor,
)
from charter_and_cinders.minigames.common import (
    Pointer,
    draw_title_card,
    prepare_pygame,
    stack_buttons,
)
from charter_and_cinders.minigames.forge import ForgeGame
from charter_and_cinders.minigames.launcher import GAMES
from charter_and_cinders.minigames.tavern_dice import TavernDiceScreen

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots" / "minigames"


def save(surface, name):
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    pygame.image.save(surface, str(path))
    print(f"Saved {path}")
    return path


def main():
    prepare_pygame()
    landscape = pygame.display.set_mode((960, 640))
    portrait = pygame.Surface((420, 760))

    pointer = Pointer()
    labels = [name for name, _run in GAMES] + ["Quit"]
    buttons = stack_buttons(landscape.get_size(), labels, top_ratio=0.42)
    draw_title_card(
        landscape,
        "MINIGAMES",
        "Three small games from the road and the forge",
        buttons,
        pointer,
    )
    save(landscape, "launcher.png")

    forge = ForgeGame()
    forge.draw(landscape)
    save(landscape, "forge_title.png")
    forge.start_match()
    forge.heat = 0.54
    forge.in_band_time = 1.2
    forge.draw(landscape)
    save(landscape, "forge.png")
    forge.screen_name = "howto"
    forge.draw(portrait)
    save(portrait, "forge_howto_portrait.png")

    caravan = CaravanScreen()
    caravan.start_run()
    caravan.game.elapsed = 6.0
    caravan.game.coins = 48
    caravan.game.actors = [
        Actor(KIND_BANDIT, 0, y=0.18),
        Actor(KIND_CRATE, 2, y=0.34),
        Actor(KIND_POTHOLE, 1, y=0.50),
        Actor(KIND_WOLF, 2, y=0.64),
    ]
    caravan.game.wagon_x = 0.5
    caravan.draw(landscape)
    save(landscape, "caravan.png")
    caravan.draw(portrait)
    save(portrait, "caravan_portrait.png")

    dice = TavernDiceScreen()
    dice.start_match()
    dice.game.dice = [1, 5, 5, 2, 3]
    dice.game.kept_mask = [True, False, False, False, False]
    dice.game.phase = "rolled"
    dice.game.turn_score = 0
    dice.game.player_total = 240
    dice.game.inn_total = 180
    dice.game.flavour = "Your throw, traveller. Mind the ones — they smile, then bite."
    dice.draw(landscape)
    save(landscape, "tavern_dice.png")
    dice.screen_name = "result"
    dice.game.winner = "player"
    dice.game.player_total = 1040
    dice.game.inn_total = 870
    dice.game.flavour = "The room cheers. You drink free tonight."
    dice.draw(landscape)
    save(landscape, "tavern_dice_result.png")

    pygame.quit()


if __name__ == "__main__":
    main()
