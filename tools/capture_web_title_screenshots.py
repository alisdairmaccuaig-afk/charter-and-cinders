"""Save the browser title screen in portrait and landscape.

Uses the dummy SDL driver, so it works without a real window.
"""

import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("SDL_RENDER_DRIVER", "software")

import pygame

from charter_and_cinders.web_viewer import WebGame

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots" / "web"


def save_title(width, height, name):
    game = WebGame(seed=42)
    game.open_window()
    game.screen = pygame.display.set_mode((width, height), pygame.RESIZABLE)
    game._refresh_metrics()
    game.phase = "title"
    game.draw()
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    pygame.image.save(game.screen, str(path))
    print(f"Saved {path}")
    labels = [button["label"] for button in game.title_button_list]
    if "Minigames" not in labels:
        raise SystemExit(f"Minigames button missing on {name}: {labels}")
    return path


def main():
    pygame.init()
    save_title(390, 844, "title_minigames_portrait.png")
    save_title(844, 390, "title_minigames_landscape.png")
    pygame.quit()


if __name__ == "__main__":
    main()
